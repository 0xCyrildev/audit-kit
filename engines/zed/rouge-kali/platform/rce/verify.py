#!/usr/bin/env python3
"""
Agentic Whiteboard Platform -- RCE / vulnerability verification oracle.

=============================================================================
 AUTHORIZED PENETRATION TESTING ONLY.
=============================================================================
This module turns a *suspected* finding on the engagement graph into a
*confirmed* or *unconfirmed* one by running an active confirmation tool against
the target. Active exploitation tools are only ever launched when ALL of the
following hold:

  1. authorized == True            (operator passed --authorized explicitly)
  2. the finding node scope == "in" (scope is a HARD boundary; never "out")
  3. an explicit, non-empty target string is supplied

If any condition fails, this oracle stays in DRY-RUN: it prints the exact
command it WOULD run and returns the finding's status UNCHANGED. Nothing is
executed by default. There is deliberately no way to "accidentally" fire an
exploit -- the three gates above are checked before any subprocess is created.

This is a verification oracle, not an exploit framework: it confirms whether a
known-class bug is real so a human operator can prioritise it. Use it only on
systems you are explicitly authorized to test.

Run with cwd = agentic-platform so `from core.graph import Graph` resolves.

    # dry-run (safe): just prints the command it would run
    python3 -m rce.verify --finding <finding-id>

    # real run (authorized testing only):
    python3 -m rce.verify --finding <id> --target "http://host/x?cmd=1" --authorized
"""

import argparse
import subprocess
import sys
from pathlib import Path

PLATFORM_ROOT = Path(__file__).resolve().parent.parent
if str(PLATFORM_ROOT) not in sys.path:
    sys.path.insert(0, str(PLATFORM_ROOT))

from core.graph import Graph  # noqa: E402


# ---------------------------------------------------------------------------
# Vulnerability class -> confirmation tool + command template.
# Templates render with {target}. The tool reports success/failure which we
# turn into a confirmed/unconfirmed status.
# ---------------------------------------------------------------------------
CONFIRMERS = {
    "command-injection": {"tool": "commix", "invocation": "commix --batch -u {target}",
                          # commix prints this when it lands a shell / command exec
                          "success_markers": ["is vulnerable", "command injection",
                                              "pseudo-terminal", "shell"]},
    "sqli":              {"tool": "sqlmap", "invocation": "sqlmap --batch -u {target}",
                          "success_markers": ["is vulnerable", "injectable",
                                              "parameter", "back-end dbms"]},
    "templated":         {"tool": "nuclei", "invocation": "nuclei -u {target}",
                          "success_markers": ["[", "matched", "critical", "high"]},
}


def classify(finding_node):
    """Map a finding node to a confirmation strategy key.

    Priority: explicit CWE -> label/type keywords -> templated/CVE fallback.
      CWE-78  (OS command injection) -> command-injection -> commix
      CWE-89  (SQL injection)        -> sqli             -> sqlmap
      a CVE / template id            -> templated        -> nuclei
    Returns a key into CONFIRMERS, or None if nothing matches.
    """
    props = finding_node.get("props") or {}
    cwe = str(props.get("cwe") or "").upper().replace("_", "-")
    label = (finding_node.get("label") or "").lower()
    blob = (label + " " + str(props.get("evidence") or "")).lower()

    if "CWE-78" in cwe or "command-injection" in blob or "command injection" in blob \
            or "os command" in blob:
        return "command-injection"
    if "CWE-89" in cwe or "sqli" in blob or "sql injection" in blob:
        return "sqli"
    # CVE references or anything else with a template id -> nuclei
    if "CVE-" in cwe or props.get("cve") or "cve-" in blob or props.get("template"):
        return "templated"
    return None


def _decide_status(returncode, output, markers):
    """Confirm on tool-reported success: process exited 0 AND an output marker
    is present. Conservative by design -- ambiguous results stay unconfirmed."""
    text = (output or "").lower()
    hit = any(m.lower() in text for m in markers)
    return "confirmed" if (returncode == 0 and hit) else "unconfirmed"


def confirm(finding_node, target, authorized=False):
    """Confirm (or merely plan the confirmation of) a finding.

    Parameters
    ----------
    finding_node : dict   the finding Node (must carry props.status etc.)
    target       : str    explicit target string (e.g. an injectable URL)
    authorized   : bool   operator's explicit authorization gate

    Returns a result dict describing what happened:
      {ran, tool, command, vuln_class, status, reason}
    In dry-run (the default) the finding's status is left UNCHANGED and `ran`
    is False. Only a fully-gated real run mutates props.status.
    """
    props = finding_node.setdefault("props", {})
    vuln_class = classify(finding_node)

    if vuln_class is None:
        return {"ran": False, "tool": None, "command": None, "vuln_class": None,
                "status": props.get("status"),
                "reason": "could not map this finding to a confirmation tool"}

    conf = CONFIRMERS[vuln_class]
    command = conf["invocation"].format(target=target or "<target>")

    # ---- The three safety gates. Any failure -> dry-run, status unchanged. ----
    scope = finding_node.get("scope")
    reasons = []
    if not authorized:
        reasons.append("not authorized (pass --authorized)")
    if scope != "in":
        reasons.append("finding scope is {!r}, must be 'in'".format(scope))
    if not target:
        reasons.append("no explicit --target string given")

    if reasons:
        # DRY-RUN: show exactly what we would do, change nothing.
        return {"ran": False, "tool": conf["tool"], "command": command,
                "vuln_class": vuln_class, "status": props.get("status"),
                "reason": "dry-run: " + "; ".join(reasons)}

    # ---- All gates passed: <KV:1> the confirmation tool for real. ----
    try:
        completed = subprocess.run(
            command.split(), capture_output=True, text=True, timeout=1800)
    except FileNotFoundError:
        return {"ran": False, "tool": conf["tool"], "command": command,
                "vuln_class": vuln_class, "status": props.get("status"),
                "reason": "tool '{}' not installed".format(conf["tool"])}
    except Exception as exc:   # noqa: BLE001
        return {"ran": False, "tool": conf["tool"], "command": command,
                "vuln_class": vuln_class, "status": props.get("status"),
                "reason": "launch failed: {}".format(exc)}

    output = (completed.stdout or "") + "\n" + (completed.stderr or "")
    status = _decide_status(completed.returncode, output, conf["success_markers"])
    props["status"] = status
    props["evidence"] = "{} rc={} ({} confirmation)".format(
        conf["tool"], completed.returncode, vuln_class)

    return {"ran": True, "tool": conf["tool"], "command": command,
            "vuln_class": vuln_class, "status": status,
            "reason": "confirmation tool reported status={}".format(status)}


# ---------------------------------------------------------------------------
# Helpers for the CLI
# ---------------------------------------------------------------------------
def _find_finding(graph, finding_id):
    for node in graph.to_dict().get("nodes", []):
        if node.get("id") == finding_id:
            return node
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="RCE/vuln verification oracle (authorized testing only).")
    ap.add_argument("--graph",
                    default=str(PLATFORM_ROOT / "examples" / "sample-graph.json"),
                    help="path to the engagement graph JSON")
    ap.add_argument("--finding", required=True, help="id of the finding node to confirm")
    ap.add_argument("--target", default="",
                    help="explicit target string (required for a real run)")
    ap.add_argument("--authorized", action="store_true",
                    help="authorize an active confirmation run -- authorized testing only")
    args = ap.parse_args(argv)

    graph = Graph.load(args.graph)
    finding = _find_finding(graph, args.finding)
    if finding is None:
        print(" [err] no node with id {!r} in {}".format(args.finding, args.graph))
        return 2
    if finding.get("type") != "finding":
        print(" [warn] node {!r} is type {!r}, not 'finding' -- continuing anyway.".format(
            args.finding, finding.get("type")))

    print("=" * 72)
    print(" RCE VERIFY  (AUTHORIZED TESTING ONLY)")
    print("=" * 72)
    print(" finding : {}  ({})".format(finding.get("id"), finding.get("label")))
    print(" scope   : {}".format(finding.get("scope")))
    print(" status  : {}".format((finding.get("props") or {}).get("status")))

    result = confirm(finding, args.target, authorized=args.authorized)

    print("")
    print(" vuln class : {}".format(result["vuln_class"]))
    print(" tool       : {}".format(result["tool"]))
    print(" command    : {}".format(result["command"]))
    if result["ran"]:
        print(" RESULT     : ran -> status now '{}'".format(result["status"]))
        # Persist the updated status back onto the graph.
        graph.upsert_node(finding)
        graph.save(args.graph)
        print(" saved      : graph updated at {}".format(args.graph))
    else:
        print(" RESULT     : DRY-RUN (nothing executed) -- {}".format(result["reason"]))
        print(" status left unchanged at '{}'.".format(result["status"]))
    print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
