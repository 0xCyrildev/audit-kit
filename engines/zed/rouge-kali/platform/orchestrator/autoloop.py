#!/usr/bin/env python3
"""
Agentic Whiteboard Platform -- Autonomous Orchestration Loop.

The base orchestrator (orchestrator/orchestrate.py) is a one-shot: it PLANS and
can run a SINGLE action. This module turns that into a closed feedback loop:

    plan -> execute -> parse -> merge -> RE-PLAN ... until convergence

On every round it also pulls in the two "engine" layers automatically:

    * cveintel.enrich_graph  -- map live CVE intelligence onto new services
    * codegraph.analyze_path -- static taint/call-graph analysis of source

Design principles inherited from the base orchestrator (CONTRACT.md s4):
  * DRY-RUN BY DEFAULT. With no flags the CLI only prints the plan for the
    CURRENT graph; it changes nothing on disk and launches nothing.
  * Scope is a hard boundary -- plan_next() already filters to in-scope nodes.
  * Intrusive (safe == False) actions require --authorized.
  * Everything runs on the sample graph with NO external tools installed, via
    the SimulatedExecutor used by the tests and demo.

We REUSE orchestrate.plan_next() verbatim -- this module never re-implements the
planner, and never touches the engine module APIs.

    python3 -m orchestrator.autoloop                 # dry-run: print the plan
    python3 -m orchestrator.autoloop --run           # execute the loop for real
    python3 -m orchestrator.autoloop --run --authorized --src ../some/code
"""

import argparse
import importlib
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Make the platform root importable so `from core...`, `from orchestrator...`,
# `from cveintel...` and `from codegraph...` resolve when run as
# `python3 -m orchestrator.autoloop` from platform/ (and defensively elsewhere).
# ---------------------------------------------------------------------------
PLATFORM_ROOT = Path(__file__).resolve().parent.parent
if str(PLATFORM_ROOT) not in sys.path:
    sys.path.insert(0, str(PLATFORM_ROOT))

from core.graph import Graph  # noqa: E402
from orchestrator.orchestrate import (  # noqa: E402  -- REUSE, do not rewrite
    plan_next,
    load_registry,
    print_plan,
    DEFAULT_GRAPH,
    DEFAULT_REGISTRY,
)

# Synthetic "tool" names for the two engine layers. These are NOT real external
# binaries; the loop executes them by calling the engine functions directly.
TOOL_CVEINTEL = "cveintel"
TOOL_CODEGRAPH = "codegraph"

DEFAULT_STATE_DIR = Path(os.path.expanduser("~")) / "rouge-kali-state"


# ===========================================================================
# Executors
# ===========================================================================
class SimulatedExecutor(object):
    """Replay canned parser results keyed by tool name.

    ``canned`` maps a tool name -> {"nodes": [...], "edges": [...]}. This lets
    the loop run end-to-end with NO real tools and NO network, which is exactly
    what the unit tests and the offline demo use.
    """

    def __init__(self, canned=None):
        self.canned = dict(canned or {})

    def run(self, action):
        result = self.canned.get(action.get("tool"))
        if result is None:
            return {"nodes": [], "edges": []}
        # Return a shallow copy so callers can't mutate our canned fixtures.
        return {
            "nodes": list(result.get("nodes", [])),
            "edges": list(result.get("edges", [])),
        }


class RealExecutor(object):
    """Execute a planned action against a real tool binary, then parse it.

    Contract:
      * Intrusive (``action["safe"]`` is False) actions only run when
        ``authorized`` is True, else ``{"skipped": "needs --authorized"}``.
      * If the tool binary is not on PATH (shutil.which), return
        ``{"skipped": "tool missing"}`` -- the loop treats that as zero
        progress and moves on.
      * Otherwise run the action's command, writing output under ``state_dir``,
        call tools.parsers.<parser>.parse(outfile) and return its
        {"nodes", "edges"}. No parser -> empty result (raw output kept on disk).
    """

    def __init__(self, authorized=False, state_dir=None):
        self.authorized = bool(authorized)
        self.state_dir = Path(state_dir) if state_dir else DEFAULT_STATE_DIR

    @staticmethod
    def _run_parser(parser_name, outfile):
        mod = importlib.import_module("tools.parsers." + parser_name)
        return mod.parse(str(outfile))

    def run(self, action):
        if not action.get("safe", False) and not self.authorized:
            return {"skipped": "needs --authorized"}

        tool = action.get("tool")
        if shutil.which(tool) is None:
            return {"skipped": "tool missing"}

        # Place output under our state dir (not the planner's default root).
        orig_outfile = action.get("outfile") or ""
        ext = action.get("output_format", "txt")
        safe_target = "".join(
            c if (c.isalnum() or c in ".-_") else "_"
            for c in str(action.get("target", "target")))
        outfile = self.state_dir / safe_target / "{}.{}".format(tool, ext)
        outfile.parent.mkdir(parents=True, exist_ok=True)

        command = action.get("command", "")
        if orig_outfile and orig_outfile in command:
            command = command.replace(orig_outfile, str(outfile))

        try:
            completed = subprocess.run(
                shlex.split(command), capture_output=True, text=True, timeout=600)
        except FileNotFoundError:
            return {"skipped": "tool missing"}
        except Exception as exc:  # noqa: BLE001 -- surface a launch failure cleanly
            return {"error": str(exc), "nodes": [], "edges": []}

        # Many tools write {outfile} themselves; if not, persist stdout.
        if not outfile.exists():
            try:
                outfile.write_text(completed.stdout or "")
            except Exception:
                pass

        parser_name = action.get("parser")
        if not parser_name:
            return {"nodes": [], "edges": []}
        try:
            parsed = self._run_parser(parser_name, outfile)
        except Exception as exc:  # noqa: BLE001
            return {"error": "parser %s failed: %s" % (parser_name, exc),
                    "nodes": [], "edges": []}
        return {
            "nodes": list(parsed.get("nodes", [])),
            "edges": list(parsed.get("edges", [])),
        }


# ===========================================================================
# The loop
# ===========================================================================
def _counts(graph):
    return len(graph.nodes), len(graph.edges)


def _runnable(action, authorized):
    """An action is runnable iff it is safe, or intrusive and authorized."""
    return bool(action.get("safe", False)) or bool(authorized)


def _in_scope_service_ids(graph):
    return {n["id"] for n in graph.nodes_by_type("service")
            if n.get("scope") != "out"}


def run_loop(graph, registry, executor, *, max_rounds=12, authorized=False,
             src=None, api_key=None, enrich_cve=True, graph_path=None,
             stall_rounds=2):
    """Drive plan -> execute -> parse -> merge -> re-plan until convergence.

    Args:
        graph:       a core.graph.Graph (mutated in place).
        registry:    {name: entry} tool registry (see orchestrate.load_registry).
        executor:    object with .run(action) -> {"nodes","edges"} or
                     {"skipped": ...}. Use SimulatedExecutor for offline runs.
        max_rounds:  hard cap on rounds.
        authorized:  permit intrusive (safe == False) actions.
        src:         path to analyse with codegraph (None -> skip codegraph).
        api_key:     optional NVD API key for cveintel.
        enrich_cve:  run cveintel enrichment when True.
        graph_path:  when set, graph.save(graph_path) after every merge.
        stall_rounds: stop after this many consecutive zero-progress rounds.

    Returns a summary dict:
        {"rounds", "history": [...], "converged": bool,
         "final_counts": {"nodes", "edges"}}
    """
    history = []
    seen = set()                 # (tool, target_node_id) already executed
    enriched_services = set()     # service ids already cve-enriched this run
    codegraph_done = False

    converged = False
    stall = 0
    rounds = 0

    while rounds < max_rounds:
        rounds += 1

        # (a) planner actions: in-scope (plan_next guarantees this), not already
        #     executed, and runnable under the authorized rule.
        candidates = []
        for a in plan_next(graph, registry):
            key = (a.get("tool"), a.get("target_node_id"))
            if key in seen:
                continue
            if not _runnable(a, authorized):
                continue
            candidates.append(a)

        # (b) synthesize engine actions.
        if enrich_cve:
            pending = _in_scope_service_ids(graph) - enriched_services
            if pending:
                candidates.append({
                    "tool": TOOL_CVEINTEL,
                    "target_node_id": None,
                    "target": "%d in-scope service(s)" % len(pending),
                    "reason": "Map live CVE intelligence onto services not yet enriched",
                    "safe": True,
                    "engine": True,
                })
        if src and not codegraph_done:
            candidates.append({
                "tool": TOOL_CODEGRAPH,
                "target_node_id": None,
                "target": str(src),
                "reason": "Static call-graph / taint analysis of source tree",
                "safe": True,
                "engine": True,
            })

        # (c) pick the first runnable action; none -> converged.
        if not candidates:
            converged = True
            break
        action = candidates[0]

        before = _counts(graph)
        note = ""

        # (d) run it.
        tool = action.get("tool")
        if tool == TOOL_CVEINTEL:
            result = enrich_graph(graph, api_key=api_key)
            enriched_services = _in_scope_service_ids(graph)
            note = "engine: cveintel enrich"
        elif tool == TOOL_CODEGRAPH:
            result = analyze_path(src)
            codegraph_done = True
            note = "engine: codegraph analyze"
        else:
            result = executor.run(action)
            if "skipped" in result:
                note = "skipped: " + str(result["skipped"])
            elif "error" in result:
                note = "error: " + str(result["error"])

        graph.merge(result)
        if graph_path:
            graph.save(graph_path)

        # mark this (tool, target) done so we never re-run it (seen-set guard).
        seen.add((tool, action.get("target_node_id")))

        after = _counts(graph)
        added_nodes = after[0] - before[0]
        added_edges = after[1] - before[1]
        history.append({
            "round": rounds,
            "tool": tool,
            "target": action.get("target"),
            "added_nodes": added_nodes,
            "added_edges": added_edges,
            "note": note,
        })

        # (e) stall detection.
        if added_nodes == 0 and added_edges == 0:
            stall += 1
            if stall >= stall_rounds:
                # No progress for N rounds AND nothing new to try next round
                # would just repeat -- treat a persistent stall as convergence.
                converged = True
                break
        else:
            stall = 0

    final = _counts(graph)
    return {
        "rounds": rounds,
        "history": history,
        "converged": converged,
        "final_counts": {"nodes": final[0], "edges": final[1]},
    }


# Engine imports are done lazily-at-module-load so a missing optional dep in one
# engine doesn't stop the loop from importing. They are required for a real run.
try:
    from cveintel.enrich import enrich_graph  # noqa: E402
except Exception:  # pragma: no cover - engine import guard
    def enrich_graph(graph, api_key=None, min_cvss=0.0):  # type: ignore
        return {"nodes": [], "edges": []}

try:
    from codegraph.python_analyzer import analyze_path  # noqa: E402
except Exception:  # pragma: no cover - engine import guard
    def analyze_path(root):  # type: ignore
        return {"nodes": [], "edges": []}


# ===========================================================================
# CLI
# ===========================================================================
def _print_trace(summary, before_counts):
    print("")
    print("=" * 72)
    print(" AUTONOMOUS LOOP TRACE")
    print("=" * 72)
    if not summary["history"]:
        print(" (no rounds executed)")
    for h in summary["history"]:
        delta = "+{}n/+{}e".format(h["added_nodes"], h["added_edges"])
        line = " round {:>2}  {:<10} {:<8}  {}".format(
            h["round"], h["tool"], delta, h["target"] or "")
        print(line)
        if h["note"]:
            print("           -> {}".format(h["note"]))


def _print_summary(summary, before_counts):
    nb, eb = before_counts
    na = summary["final_counts"]["nodes"]
    ea = summary["final_counts"]["edges"]
    findings = summary.get("findings", 0)
    print("")
    print("-" * 72)
    print(" rounds     : {}".format(summary["rounds"]))
    print(" converged  : {}".format(summary["converged"]))
    print(" nodes      : {} -> {}".format(nb, na))
    print(" edges      : {} -> {}".format(eb, ea))
    print(" findings   : {}".format(findings))
    print("-" * 72)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Autonomous plan->execute->re-plan loop over the engagement graph.")
    ap.add_argument("--graph", default=str(DEFAULT_GRAPH),
                    help="path to the engagement graph JSON (default: sample graph)")
    ap.add_argument("--registry", default=str(DEFAULT_REGISTRY),
                    help="path to tools/registry.json")
    ap.add_argument("--run", action="store_true",
                    help="execute the loop with a RealExecutor (default is a dry-run plan)")
    ap.add_argument("--authorized", action="store_true",
                    help="permit intrusive (safe:false) actions -- authorized testing only")
    ap.add_argument("--src", default=None,
                    help="source tree to pull into the loop via codegraph.analyze_path")
    ap.add_argument("--max-rounds", type=int, default=12,
                    help="hard cap on loop rounds (default 12)")
    ap.add_argument("--no-cve", action="store_true",
                    help="disable automatic cveintel enrichment")
    ap.add_argument("--state-dir", default=str(DEFAULT_STATE_DIR),
                    help="where RealExecutor writes tool output")
    args = ap.parse_args(argv)

    graph = Graph.load(args.graph)
    registry = load_registry(args.registry)
    if not registry:
        print(" [warn] registry empty at {} -- using fallback templates.".format(
            args.registry))

    if not args.run:
        # DRY-RUN: just print the plan for the CURRENT graph. Nothing executes,
        # nothing is written, the loop does not run.
        actions = plan_next(graph, registry)
        print_plan(actions, graph)
        print("")
        print(" NOTE: this is a single-step plan preview. Add --run to execute the")
        print("       autonomous loop (plan -> execute -> re-plan until convergence).")
        print("       Safe actions need only --run; intrusive need --authorized.")
        return 0

    before_counts = _counts(graph)
    executor = RealExecutor(authorized=args.authorized, state_dir=args.state_dir)
    print("=" * 72)
    print(" AUTONOMOUS LOOP  (authorized={}, cve={}, src={})".format(
        args.authorized, not args.no_cve, args.src or "-"))
    print(" graph: {}".format(args.graph))
    print("=" * 72)
    summary = run_loop(
        graph, registry, executor,
        max_rounds=args.max_rounds,
        authorized=args.authorized,
        src=args.src,
        enrich_cve=not args.no_cve,
        graph_path=args.graph,
    )
    summary["findings"] = len(graph.nodes_by_type("finding"))
    _print_trace(summary, before_counts)
    _print_summary(summary, before_counts)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
