#!/usr/bin/env python3
"""hunt - the audit-kit-native hunt orchestrator (replaces ~/hunt).

Chains the full OFFSEC_MODE loop over a target in one command:

    SCOPE → ROUTE → SELECT → SURFACE → BLINDSPOT → HYPOTHESES
      ↑                                                |
      |     [reiterate per hypothesis]                  |
      |                                                v
    REPORT ← ESCALATE ← REVIEW ← CONFIRM ← PoC ← REFUTE ← TRIAGE

Stages that need no external input run inline (scope, route, select, blindspot,
hypothesis pre-load). Stages that need sub-agents (recon/refute/poc) emit a
dispatch runbook the lead agent executes via the `subagent` tool — the runbook
is machine-readable so results can be recorded back.

Usage:
    python3 bin/hunt.py <target-dir> [--out engagements/<name>] [--intensity max]
    python3 bin/hunt.py --status <engagement>
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import abstraction  # noqa: E402
import blindspot_detector  # noqa: E402
import crossref  # noqa: E402
import fingerprint  # noqa: E402
import lead_agent  # noqa: E402
import opplan  # noqa: E402
import proofread  # noqa: E402
import reiterate  # noqa: E402
import route as router  # noqa: E402

HOME = Path.home()
AUDIT_KIT = HOME / "audit-kit"
KNOWLEDGE = AUDIT_KIT / "knowledge"
POC_DIR = Path("/tmp/opencode")

INTENSITY_ENGINES = {
    "standard": ["plan", "pashov", "differential"],
    "intense": ["plan", "pashov", "formal", "differential"],
    "max": ["plan", "pashov", "formal", "differential", "reiterate"],
}


def _load_knowledge() -> dict:
    """Pre-load the distilled knowledge base as hypothesis classes."""
    out = {}
    for name in ("defihacklabs", "audit-findings", "blindspot-patterns"):
        p = KNOWLEDGE / f"{name}.md"
        if p.is_file():
            text = p.read_text()
            # extract the pattern headings as hypothesis classes
            patterns = [ln.lstrip("# ").strip() for ln in text.splitlines()
                        if ln.startswith("## ")]
            out[name] = patterns
    return out


def _route(target: Path) -> dict:
    import contextlib, io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        router.main([str(target), "--json"])
    try:
        return json.loads(buf.getvalue())
    except json.JSONDecodeError:
        return {"raw": buf.getvalue()[:400]}


def stage_fingerprint(target: Path, out: Path) -> dict:
    """Pre-hunt deep study: value/data-flow fingerprint (where money enters/leaves)."""
    import contextlib, io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        fingerprint.main([str(target), "--engagement", str(out)])
    fp = out / "fingerprint.json"
    if fp.is_file():
        try:
            return json.loads(fp.read_text())
        except json.JSONDecodeError:
            pass
    return {}


def stage_scope(target: Path, out: Path) -> dict:
    scope = lead_agent._read_scope_docs(target)
    (out / "scope.json").write_text(json.dumps(scope, indent=2) + "\n")
    return scope


def stage_select(target: Path, out: Path) -> list:
    scope = lead_agent._read_scope_docs(target)
    picks = lead_agent._pick_value_targets(target, scope)
    (out / "targets.json").write_text(json.dumps({"selected": picks}, indent=2) + "\n")
    return picks


def stage_blindspot(target: Path, out: Path) -> dict:
    import contextlib, io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = blindspot_detector.main([str(target), "--out", str(out / "blindspots")])
    bs_path = out / "blindspots" / "blindspots.json"
    if bs_path.is_file():
        return json.loads(bs_path.read_text())
    return {"rc": rc}


def stage_hypotheses(out: Path) -> dict:
    knowledge = _load_knowledge()
    picks = json.loads((out / "targets.json").read_text()).get("selected", [])
    hypo = {
        "knowledge_classes": knowledge,
        "selected_targets": [p["file"] for p in picks[:12]],
        "rule": "Every knowledge class is a hypothesis to FALSIFY. Nothing is a "
                "finding without a PoC under /tmp/opencode.",
    }
    (out / "hypotheses.json").write_text(json.dumps(hypo, indent=2) + "\n")
    return hypo


def stage_runbook(out: Path, max_iterations: int) -> dict:
    import contextlib, io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        reiterate.main([str(out), "--max-iterations", str(max_iterations)])
    rb = out / "reiterate-runbook.json"
    if rb.is_file():
        return json.loads(rb.read_text())
    return {"dispatches": [], "note": buf.getvalue()[:300]}


def stage_crossref(out: Path, max_iterations: int) -> dict:
    """NO_SIGNAL harvest → cross-match → chain differential leads into the runbook."""
    import contextlib, io
    results = {}
    for action in ("harvest", "match", "chain"):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            crossref.main([action, str(out), "--max-iterations", str(max_iterations)]
                          if action == "chain" else [action, str(out)])
        results[action] = buf.getvalue().strip().splitlines()[-1] if buf.getvalue().strip() else ""
    # read back the chained leads
    rb = out / "reiterate-runbook.json"
    n_crossref = 0
    if rb.is_file():
        try:
            n_crossref = len(json.loads(rb.read_text()).get("crossref_leads", []))
        except (json.JSONDecodeError, KeyError):
            pass
    results["crossref_leads_chained"] = n_crossref
    return results


def stage_proofread(out: Path, max_new: int) -> dict:
    """Self-critique pass: attack prior conclusions to surface MORE hypotheses."""
    import contextlib, io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        proofread.main([str(out), "--max-new", str(max_new)])
    ph = out / "proofread-hypotheses.json"
    n = 0
    if ph.is_file():
        try:
            n = len(json.loads(ph.read_text()))
        except (json.JSONDecodeError, KeyError):
            pass
    return {"new_hypotheses": n}


def stage_opplan(target: Path, out: Path) -> dict:
    """Objective DAG: bounded objectives, ready-leaf dispatch, blocked is not
    coverage (Decepticon OPPLAN analogue). Idempotent: never rewrites an
    existing plan."""
    if (out / "opplan.json").is_file():
        try:
            plan = json.loads((out / "opplan.json").read_text())
            return {"objectives": len(plan.get("objectives", [])), "existing": True}
        except (json.JSONDecodeError, OSError):
            return {}
    import contextlib, io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        opplan.main(["init", str(out)])
    try:
        plan = json.loads((out / "opplan.json").read_text())
        return {"objectives": len(plan.get("objectives", []))}
    except (json.JSONDecodeError, OSError):
        return {}


def stage_abstraction(target: Path, out: Path) -> dict:
    """Abstract leads into bug classes; find every instance + co-occurrence heat."""
    import contextlib, io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        abstraction.main([str(target), "--engagement", str(out)])
    ab = out / "abstraction.json"
    if ab.is_file():
        try:
            d = json.loads(ab.read_text())
            return {"instance_counts": d.get("instance_counts", {}),
                    "cooccurrence_files": len(d.get("cooccurrence_escalation", []))}
        except (json.JSONDecodeError, KeyError):
            pass
    return {}


def run(target: Path, out: Path, intensity: str) -> int:
    out.mkdir(parents=True, exist_ok=True)
    POC_DIR.mkdir(parents=True, exist_ok=True)

    print(f"=== OFFSEC MODE hunt: {target.name} → {out} ===\n")

    # 0. FINGERPRINT (pre-hunt deep study: how value/data enters and leaves)
    fp = stage_fingerprint(target, out)
    if fp:
        vf = fp.get("value_flows", {})
        print(f"[fingerprint] sinks(in): {', '.join(vf.get('sinks', {}).keys()) or 'none'} | "
              f"sources(out): {', '.join(vf.get('sources', {}).keys()) or 'none'} | "
              f"{len(fp.get('unguarded_sources', []))} unguarded value-OUT fns | "
              f"{len(fp.get('exploit_paths', []))} exploit-path hypotheses")

    # 1. SCOPE
    scope = stage_scope(target, out)
    print(f"[scope] docs: {', '.join(scope['docs']) or 'none'} | "
          f"addresses: {json.dumps(scope['addresses'])}")

    # 2. ROUTE (stack detection)
    route_info = _route(target)
    print(f"[route] {route_info if isinstance(route_info, str) else 'stack routed'}")

    # 3. SELECT
    picks = stage_select(target, out)
    print(f"[select] {len(picks)} value targets; top: {picks[0]['file'] if picks else 'none'}")

    # 4. SURFACE is done by offsec-recon subagents (dispatched by lead agent);
    #    the runbook stage emits those dispatches.

    # 5. BLINDSPOT
    bs = stage_blindspot(target, out)
    summary = bs.get("summary", {})
    print(f"[blindspot] {summary.get('blindspots_with_code_shape', '?')}/"
          f"{summary.get('blindspots_checked', '?')} with code shape "
          f"({summary.get('total_grep_hits', '?')} hits)")

    # 6. HYPOTHESES (knowledge pre-load)
    hypo = stage_hypotheses(out)
    print(f"[hypotheses] {sum(len(v) for v in hypo['knowledge_classes'].values())} "
          f"knowledge classes pre-loaded as falsifiable hypotheses")

    # 6b. OPPLAN: objective DAG BEFORE the runbook so every dispatch carries
    # its objective id (stages prepare; the DAG executes)
    stage_opplan(target, out)

    # 7. Reiteration runbook (dispatches for recon/refute/poc, linked to objectives)
    runbook = stage_runbook(out, max_iterations=20)
    dispatches = runbook.get("dispatches", []) if isinstance(runbook, dict) else []
    print(f"[reiterate] {len(dispatches)} sub-agent dispatches generated")

    # 7b. Crossref: NO_SIGNAL harvest → cross-match → chain differential leads
    xr = stage_crossref(out, max_iterations=20)
    print(f"[crossref] {xr.get('crossref_leads_chained', 0)} differential leads chained "
          f"(guard exists elsewhere in target, absent here = the hypothesis)")

    # 7c. Proofread: self-critique pass that attacks prior conclusions to find MORE bugs
    pr = stage_proofread(out, max_new=25)
    print(f"[proofread] {pr.get('new_hypotheses', 0)} deepened hypotheses generated "
          f"(INVERT/REOPEN/ADJACENT/SIBLING/BOUNDARY/CROSSCUT on the analysis so far)")

    # 7d. Abstraction: abstract leads into bug classes; co-occurrence = escalation heat
    ab = stage_abstraction(target, out)
    if ab:
        top = sorted(ab.get("instance_counts", {}).items(), key=lambda kv: -kv[1])[:3]
        print(f"[abstraction] {ab.get('cooccurrence_files', 0)} files with 2+ co-occurring bug "
              f"classes; top classes: {', '.join(f'{c}({n})' for c, n in top)}")

    # 8. OPPLAN sync + status (init happened at 6b; crossref/proofread added
    #    dispatches since — cover their targets, then print the progress table)
    import contextlib as _ctx
    import io as _io
    with _ctx.redirect_stdout(_io.StringIO()):
        opplan.main(["sync", str(out)])
    op = stage_opplan(target, out)
    if op:
        import io as _io, contextlib as _ctx
        buf = _io.StringIO()
        with _ctx.redirect_stdout(buf):
            opplan.main(["status", str(out)])
        for line in buf.getvalue().splitlines()[:4]:
            print(f"[opplan] {line}")

    # 9. Engine plan per intensity
    engines = INTENSITY_ENGINES.get(intensity, INTENSITY_ENGINES["max"])
    print(f"[engines] {engines}")

    print(f"\n=== hunt staged. Next: execute dispatches in {out}/reiterate-runbook.json "
          f"via the subagent tool; drive objectives with "
          f"`audit.py opplan dispatch {out} --id <ID>` (ready leaves only); "
          f"record results in {out}/ledger.jsonl ===")
    print(f"PoC rule enforced: nothing is a finding until REPRODUCIBLE + non-author review.")
    return 0


def status(engagement: Path) -> int:
    for name in ("scope.json", "targets.json", "hypotheses.json",
                 "reiterate-runbook.json", "findings.json"):
        p = engagement / name
        print(f"  {name}: {'PRESENT' if p.is_file() else 'missing'}")
    ledger = engagement / "ledger.jsonl"
    if ledger.is_file():
        lines = ledger.read_text().splitlines()
        states = {}
        for ln in lines:
            try:
                e = json.loads(ln)
                states[e.get("state", "?")] = states.get(e.get("state", "?"), 0) + 1
            except json.JSONDecodeError:
                pass
        print(f"  ledger: {len(lines)} entries, states: {states}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="hunt", description=__doc__)
    ap.add_argument("target", nargs="?", help="target directory")
    ap.add_argument("--out", default=None, help="engagement dir")
    ap.add_argument("--intensity", default="max",
                    choices=["standard", "intense", "max"])
    ap.add_argument("--status", metavar="ENGAGEMENT", help="show engagement state")
    args = ap.parse_args(argv)

    if args.status:
        return status(Path(args.status).expanduser().resolve())
    if not args.target:
        ap.error("target required")
    target = Path(args.target).expanduser().resolve()
    if not target.is_dir():
        print(f"not a directory: {target}", file=sys.stderr)
        return 2
    out = Path(args.out).expanduser().resolve() if args.out else (
        Path.cwd() / "engagements" / target.name).resolve()
    return run(target, out, args.intensity)


if __name__ == "__main__":
    raise SystemExit(main())