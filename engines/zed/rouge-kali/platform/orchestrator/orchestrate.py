#!/usr/bin/env python3
"""
Agentic Whiteboard Platform -- Orchestrator (operator loop).

This is the "grounded model layer" of the platform, implemented here as a
DETERMINISTIC, rule-based planner (no LLM calls) so that its behaviour is
auditable and reproducible. It reads the engagement graph (the whiteboard) plus
the tool registry and proposes the next pentest actions.

Design goals (see agentic-platform/CONTRACT.md s4):
  * DRY-RUN BY DEFAULT. Running with no flags only PRINTS a plan. It changes
    nothing on disk and launches no external process.
  * Scope is a hard boundary. Nodes with scope == "out" are never planned or
    acted upon -- we only ever iterate graph.in_scope().
  * Intrusive (safe == false) tools require an explicit --authorized flag.
  * Everything runs on the sample graph with NO external tools installed.

Run with cwd = agentic-platform so that `from core...` / `from tools...` resolve.

    python3 -m orchestrator.orchestrate                 # dry-run plan
    python3 -m orchestrator.orchestrate --graph g.json  # dry-run a specific graph
    python3 -m orchestrator.orchestrate --run --authorized   # execute first action
"""

import argparse
import datetime
import importlib
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Package imports. We depend on the sibling `core` and `tools` packages, which
# are resolved when this module is run with cwd == agentic-platform (i.e.
# `python3 -m orchestrator.orchestrate`). We add the platform root to sys.path
# defensively so `-m` from elsewhere still works.
# ---------------------------------------------------------------------------
PLATFORM_ROOT = Path(__file__).resolve().parent.parent
if str(PLATFORM_ROOT) not in sys.path:
    sys.path.insert(0, str(PLATFORM_ROOT))

from core.graph import Graph  # noqa: E402

DEFAULT_GRAPH = PLATFORM_ROOT / "examples" / "sample-graph.json"
DEFAULT_REGISTRY = PLATFORM_ROOT / "tools" / "registry.json"
STATE_ROOT = Path(os.path.expanduser("~")) / "rouge-kali-state"

# Fallback metadata for tools that may not be present in the registry yet.
# (The registry is authoritative when it has the tool; this only fills gaps so
# the planner degrades gracefully.)
FALLBACK_TOOLS = {
    "nmap":   {"invocation": "nmap -sV -oX {outfile} {target}", "safe": True,
               "parser": "nmap", "output_format": "xml"},
    "httpx":  {"invocation": "httpx -json -o {outfile} -u {target}", "safe": True,
               "parser": "httpx", "output_format": "jsonl"},
    "nuclei": {"invocation": "nuclei -u {target} -jsonl -o {outfile}", "safe": False,
               "parser": "nuclei", "output_format": "jsonl"},
    "ffuf":   {"invocation": "ffuf -u {target}/FUZZ -of json -o {outfile}", "safe": False,
               "parser": "ffuf", "output_format": "json"},
    "hydra":  {"invocation": "hydra -L {userlist} -P {passlist} {target}", "safe": False,
               "parser": None, "output_format": "txt"},
}


class _SafeDict(dict):
    """format_map helper: leave unknown {placeholders} untouched instead of
    raising KeyError, so registry templates with extra fields still render."""

    def __missing__(self, key):
        return "{" + key + "}"


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------
def load_registry(path):
    """Load tools/registry.json plus, if present, a sibling
    registry.generated.json (written by the Rust `toolsmith` from the tools
    actually installed on this box) -> {name: tool_entry}.

    The curated base registry is authoritative; generated entries only fill
    gaps for tools the base does not already describe. Missing files -> {}."""
    def _read(p):
        try:
            with open(p, "r", encoding="utf-8") as fh:
                return {t["name"]: t for t in json.load(fh).get("tools", [])}
        except FileNotFoundError:
            return {}
    base = _read(path)
    generated = _read(os.path.join(os.path.dirname(os.path.abspath(path)),
                                   "registry.generated.json"))
    merged = dict(generated)
    merged.update(base)  # base (curated) wins over generated
    return merged


def _tool_meta(registry, name):
    """Merge registry entry (authoritative) over the fallback defaults."""
    meta = dict(FALLBACK_TOOLS.get(name, {}))
    meta.update(registry.get(name, {}))
    meta.setdefault("safe", False)
    meta.setdefault("invocation", name + " {target}")
    return meta


# ---------------------------------------------------------------------------
# Graph helpers -- defensive against small differences in return shapes.
# ---------------------------------------------------------------------------
def _ident(node):
    """Identifier portion of an id formatted '<type>:<identifier>'."""
    nid = node.get("id", "")
    return nid.split(":", 1)[1] if ":" in nid else nid


def _neighbor_nodes(graph, node):
    """Return neighbour node dicts. graph.neighbors may yield dicts or ids;
    resolve ids against the graph's node table if needed."""
    out = []
    try:
        raw = graph.neighbors(node["id"])
    except Exception:
        return out
    index = {n["id"]: n for n in graph.to_dict().get("nodes", [])}
    for item in raw or []:
        if isinstance(item, dict):
            out.append(item)
        elif isinstance(item, str) and item in index:
            out.append(index[item])
    return out


def _is_http_service(node):
    """Heuristic: does this service speak http(s)? Check label + props."""
    label = (node.get("label") or "").lower()
    props = node.get("props") or {}
    blob = " ".join(str(v).lower() for v in props.values())
    text = label + " " + blob
    return "http" in text or "https" in text or props.get("port") in (80, 443, 8080, 8443)


def _service_target(graph, node):
    """Build a URL target for an http(s) service node."""
    props = node.get("props") or {}
    label = (node.get("label") or "").lower()
    scheme = "https" if ("https" in label or props.get("port") in (443, 8443)) else "http"
    # Find the host this service runs on, else parse from the id.
    host = None
    for nb in _neighbor_nodes(graph, node):
        if nb.get("type") == "host":
            host = (nb.get("props") or {}).get("ip") or _ident(nb)
            break
    if host is None:
        ident = _ident(node)           # e.g. "10.0.0.5:443"
        host = ident.split(":", 1)[0] if ":" in ident else ident
    port = props.get("port")
    if port and port not in (80, 443):
        return "{}://{}:{}".format(scheme, host, port)
    return "{}://{}".format(scheme, host)


def _endpoint_target(node):
    props = node.get("props") or {}
    return props.get("url") or node.get("label") or _ident(node)


def _host_target(node):
    props = node.get("props") or {}
    return props.get("ip") or _ident(node)


def _planned_outfile(target, tool, ext):
    """Where this tool's output WOULD be written (shown in the plan)."""
    safe_target = "".join(c if (c.isalnum() or c in ".-_") else "_" for c in str(target))
    return str(STATE_ROOT / safe_target / "{}.{}".format(tool, ext))


def _build_command(meta, target, outfile, extra=None):
    fields = {"target": target, "outfile": outfile, "url": target, "host": target}
    if extra:
        fields.update(extra)
    return meta["invocation"].format_map(_SafeDict(fields))


# ---------------------------------------------------------------------------
# The planner.
# ---------------------------------------------------------------------------
def _action(graph, registry, tool, node, target, reason):
    meta = _tool_meta(registry, tool)
    outfile = _planned_outfile(
        graph.to_dict().get("target", "target"), tool, meta.get("output_format", "txt"))
    return {
        "tool": tool,
        "target_node_id": node.get("id") if node else None,
        "target": target,
        "command": _build_command(meta, target, outfile),
        "reason": reason,
        "safe": bool(meta.get("safe", False)),
        "parser": meta.get("parser"),
        "output_format": meta.get("output_format", "txt"),
        "outfile": outfile,
    }


def plan_next(graph, registry):
    """Rule-based planner. Returns an ordered list of proposed actions:
        {tool, target_node_id, target, command, reason, safe, parser, ...}

    Rules (CONTRACT s4). We only ever look at in-scope nodes, so scope == "out"
    nodes can never produce an action.
    """
    actions = []
    in_scope = list(graph.in_scope())

    # Has any ffuf-style content discovery already been run anywhere?
    fuzz_done = any((n.get("source_tool") == "ffuf") for n in graph.to_dict().get("nodes", []))

    for node in in_scope:
        if node.get("scope") == "out":   # belt-and-braces; in_scope() already excludes these
            continue
        ntype = node.get("type")

        # -- host with no service/runs-on neighbour -> enumerate with nmap
        if ntype == "host":
            neighbours = _neighbor_nodes(graph, node)
            has_service = any(nb.get("type") == "service" for nb in neighbours)
            if not has_service:
                actions.append(_action(
                    graph, registry, "nmap", node, _host_target(node),
                    "Host has no discovered services yet -> port/service scan"))

        # -- http(s) service -> fingerprint (httpx) then scan (nuclei)
        elif ntype == "service":
            if _is_http_service(node):
                url = _service_target(graph, node)
                actions.append(_action(
                    graph, registry, "httpx", node, url,
                    "HTTP(S) service -> probe/fingerprint web surface"))
                actions.append(_action(
                    graph, registry, "nuclei", node, url,
                    "HTTP(S) service -> template-based vulnerability scan"))

        # -- endpoint surface present but no content fuzzing done -> ffuf
        elif ntype == "endpoint":
            if not fuzz_done:
                actions.append(_action(
                    graph, registry, "ffuf", node, _endpoint_target(node),
                    "Endpoint surface present but no content discovery run -> fuzz"))

        # -- credential discovered -> spray across in-scope hosts (hydra)
        elif ntype == "credential":
            hosts = [(_host_target(h)) for h in in_scope if h.get("type") == "host"]
            host_list = " ".join(hosts) if hosts else "<no in-scope hosts>"
            act = _action(
                graph, registry, "hydra", node, host_list,
                "Credential found -> spray across in-scope hosts: {}".format(
                    ", ".join(hosts) if hosts else "(none)"))
            actions.append(act)

    return actions


# ---------------------------------------------------------------------------
# Presentation
# ---------------------------------------------------------------------------
def print_plan(actions, graph):
    target = graph.to_dict().get("target", "?")
    print("=" * 72)
    print(" ORCHESTRATOR PLAN  (target: {})".format(target))
    print(" DRY-RUN: nothing below has been executed.")
    print("=" * 72)
    if not actions:
        print(" No actions proposed. The graph is fully enumerated under current rules.")
        return
    for i, a in enumerate(actions, 1):
        flag = "SAFE " if a["safe"] else "INTRUSIVE"
        print("")
        print(" [{}] {:<6} {}  (node: {})".format(i, a["tool"], flag, a["target_node_id"]))
        print("     why : {}".format(a["reason"]))
        print("     cmd : {}".format(a["command"]))
    print("")
    print("-" * 72)
    print(" To execute the first runnable action for real:")
    print("     python3 -m orchestrator.orchestrate --run --authorized")
    print(" (safe actions need only --run; intrusive actions require --authorized)")
    print("-" * 72)


# ---------------------------------------------------------------------------
# Execution (only under --run). All of this is a no-op in dry-run.
# ---------------------------------------------------------------------------
def _run_parser(parser_name, outfile):
    """Import tools.parsers.<parser_name> and call parse(outfile)."""
    mod = importlib.import_module("tools.parsers." + parser_name)
    return mod.parse(outfile)


def execute_first(actions, graph, graph_path, authorized):
    """Execute the first runnable action. Safe actions run with --run; intrusive
    (safe == false) actions are skipped unless --authorized is also given."""
    for a in actions:
        if not a["safe"] and not authorized:
            print(" [skip] intrusive action '{}' on {} needs --authorized".format(
                a["tool"], a["target_node_id"]))
            continue

        outfile = Path(a["outfile"])
        outfile.parent.mkdir(parents=True, exist_ok=True)
        print(" [run ] {}".format(a["command"]))
        try:
            argv = shlex.split(a["command"])
            completed = subprocess.run(
                argv, capture_output=True, text=True, timeout=600)
        except FileNotFoundError:
            print(" [err ] tool binary not installed: {}".format(a["tool"]))
            return False
        except Exception as exc:   # noqa: BLE001 - surface any launch failure cleanly
            print(" [err ] failed to launch: {}".format(exc))
            return False

        # Many tools write {outfile} themselves; if not, persist stdout.
        if not outfile.exists():
            try:
                outfile.write_text(completed.stdout or "")
            except Exception:
                pass
        print(" [ok  ] exit={} output={}".format(completed.returncode, outfile))

        parser_name = a.get("parser")
        if parser_name:
            try:
                parsed = _run_parser(parser_name, str(outfile))
                graph.merge(parsed)
                graph.save(graph_path)
                print(" [merge] parsed output via '{}' and saved graph.".format(parser_name))
            except Exception as exc:   # noqa: BLE001
                print(" [warn ] parser '{}' failed: {}".format(parser_name, exc))
        else:
            print(" [note ] no parser for '{}'; raw output kept, graph unchanged.".format(
                a["tool"]))
        return True

    print(" Nothing runnable (all proposed actions were intrusive and unauthorized).")
    return False


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Rule-based pentest orchestrator over the engagement graph.")
    ap.add_argument("--graph", default=str(DEFAULT_GRAPH),
                    help="path to the engagement graph JSON (default: sample graph)")
    ap.add_argument("--registry", default=str(DEFAULT_REGISTRY),
                    help="path to tools/registry.json")
    ap.add_argument("--run", action="store_true",
                    help="execute the first runnable action (default is dry-run)")
    ap.add_argument("--authorized", action="store_true",
                    help="permit intrusive (safe:false) actions to run -- authorized testing only")
    args = ap.parse_args(argv)

    graph = Graph.load(args.graph)
    registry = load_registry(args.registry)
    if not registry:
        print(" [warn] registry not found or empty at {} -- using fallback templates.".format(
            args.registry))

    actions = plan_next(graph, registry)
    print_plan(actions, graph)

    if args.run:
        print("")
        print("=" * 72)
        print(" EXECUTION  (authorized={})".format(args.authorized))
        print("=" * 72)
        execute_first(actions, graph, args.graph, args.authorized)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
