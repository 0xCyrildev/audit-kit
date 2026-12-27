#!/usr/bin/env python3
"""reiterate - ruthless reiteration & escalation RUNBOOK generator for bug hunts.

The agent does NOT give up early. Each hypothesis runs through a fixed
iteration loop until it is either (a) CONFIRMED + REPRODUCIBLE with a PoC, or
(b) falsified by a genuine refutation attempt. Only (a) becomes a finding, and
only after a non-author review names a file:line that resolves.

This script does NOT call subagents itself (subagents are dispatched through
the OpenCode `subagent` tool). It GENERATES the dispatch runbook: one prompt
per sub-agent, each with a DIFFERENT artifact or falsifier — never the same
summary. You (the lead agent) execute the dispatches and record results in the
ledger.

Iteration loop (per hypothesis):
  1. Formulate hypothesis from a blindspot pattern or surface finding.
  2. offsec-recon gathers the artifact (surface map, code shape, state).
  3. offsec-refuter makes ONE genuine attempt to break the hypothesis.
  4. If refuted -> record NO_SIGNAL, move to next hypothesis (no giving up).
  5. If INTERESTING -> offsec-poc builds a reproducible PoC under /tmp/opencode.
  6. PoC passes -> ledger grant CONFIRMED -> non-author review (file:line).
  7. Escalation: chain findings to raise severity (reentrancy + access control
     = theft; oracle manipulation + no slippage = insolvency). Impact/
     likelihood/exploitability stay separate; severity follows the program's
     documented taxonomy.

Nothing is a finding until there is a PoC.

Usage:
    python3 bin/reiterate.py <engagement-dir> [--max-iterations 20]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import opplan  # noqa: E402  (same dir; objective matching shared with the DAG)

HOME = Path.home()
PIPELINE = HOME / "audit-kit" / "pipeline" / "bin"

TERMINAL = {"CONFIRMED", "REPRODUCIBLE", "REFUTED", "NO_SIGNAL"}


def _narrative_prompt(target_file, src, flows, attempt_no):
    """A hypothesis the SUBAGENT constructs from the target's own value flow.

    The anti-checklist dispatch: no blindspot id, no knowledge class, no
    pre-written question. The hypothesis must be derived from how value moves
    in THIS codebase — attacker, entry point, invariant, call sequence — and
    then broken by its own author before it counts for anything.
    """
    sinks = ", ".join(flows.get("sinks", {}).keys()) or "?"
    sources = ", ".join(flows.get("sources", {}).keys()) or "?"
    return (
        f"NARRATIVE hypothesis-construction for {target_file} "
        f"(iteration {attempt_no}; origin=valueflow, NOT a pattern).\n"
        "Pre-hunt fingerprint of this codebase:\n"
        f"  value IN (sinks): {sinks}\n"
        f"  value OUT (sources): {sources}\n"
        f"  candidate release point: {src.get('signature', src.get('kind', '?'))}\n"
        f"    at {src.get('file', '?')}:{src.get('line', '?')} "
        f"(signature-level guard: {src.get('modifiers') or 'none'})\n"
        "Build the strongest attack narrative YOURSELF:\n"
        "  1. attacker + exact entry function (file:line)\n"
        "  2. the invariant that must hold for the system to stay solvent/honest\n"
        "  3. the call sequence that breaks it, state delta at each step\n"
        "  4. the control or condition that would make your narrative impossible\n"
        "Then make ONE genuine attempt to break your own narrative. If it "
        "survives your best attack, state exactly what evidence would settle "
        "it. HARD RULE: do NOT reuse a blindspot id, a knowledge-base class, "
        "or a pattern question — the narrative must come from THIS target's "
        "value flow. Return machine facts only: REFUTED (file:line why it "
        "cannot hold) / NO_SIGNAL / INTERESTING (boundary-violating input + "
        "file:line). Record the result in the ledger."
    )


def _dispatch_prompt(agent, target_file, spot, engagement, attempt_no):
    """Build a sub-agent dispatch prompt. Each agent gets a different artifact."""
    if agent == "offsec-recon":
        return (
            f"RECON for hypothesis {spot['id']} ({spot['title']}) in {target_file}.\n"
            "Map the exact surface: read the function and every caller, list the "
            "storage slots it touches, all cross-contract calls it makes, and the "
            "tests that cover it (file:line for each). Return machine facts only: "
            "the code shape, the boundary math, the permission model, and the test "
            "coverage count. Do not rate severity. Do not conclude a bug exists.\n"
            f"Target file: {target_file}\n"
            f"Blindspot question: {spot['question']}\n"
            f"Code-shape hits: {json.dumps(spot.get('hits', {}))}"
        )
    if agent == "offsec-refuter":
        return (
            f"REFUTE hypothesis {spot['id']} ({spot['title']}) in {target_file}.\n"
            f"Boundary question: {spot['question']}\n"
            "Make ONE genuine attempt to break this hypothesis. Try the boundary "
            "value, the empty collection, the cross-contract ordering, and the "
            "oracle-down case. Read the source file:line before claiming anything. "
            "Return machine facts only: REFUTED (file:line why it cannot hold), "
            "NO_SIGNAL, or INTERESTING (exact boundary-violating input + file:line). "
            "Do not rate severity. Do not give up after one attempt."
        )
    if agent == "offsec-poc":
        return (
            f"BUILD PoC for {spot['id']} ({spot['title']}) in {target_file}.\n"
            "Write a Forge/Foundry PoC ONLY under /tmp/opencode (never inside the "
            "target tree). Run it, capture the revert/trace output, and return the "
            "PoC path + the exact boundary violation observed. No PoC = no finding. "
            "Return machine facts only."
        )
    return f"Investigate {spot['id']} in {target_file}."


def main(argv=None):
    ap = argparse.ArgumentParser(prog="reiterate", description=__doc__)
    ap.add_argument("engagement")
    ap.add_argument("--max-iterations", type=int, default=20)
    args = ap.parse_args(argv)

    engagement = Path(args.engagement).expanduser().resolve()
    if not engagement.is_dir():
        print(f"not a directory: {engagement}", file=sys.stderr)
        return 2

    targets_file = engagement / "targets.json"
    blindspots_file = engagement / "blindspots" / "blindspots.json"
    if not targets_file.is_file():
        print("no targets.json - run lead_agent first", file=sys.stderr)
        return 2

    targets = json.loads(targets_file.read_text()).get("selected", [])
    if not targets:
        print("no selected targets", file=sys.stderr)
        return 2

    # Load blindspot scan results (which hypotheses are INTERESTING).
    spots = []
    if blindspots_file.is_file():
        try:
            bs = json.loads(blindspots_file.read_text())
            spots = [b for b in bs.get("blindspots", [])
                     if b.get("state") == "INTERESTING"]
        except json.JSONDecodeError:
            pass

    # Load the pre-hunt value-flow fingerprint: the source of TARGET-DERIVED
    # hypotheses (narrative dispatches), as opposed to pattern-derived ones.
    flows, unguarded, fp_root = {}, [], None
    fp_file = engagement / "fingerprint.json"
    if fp_file.is_file():
        try:
            fp = json.loads(fp_file.read_text())
            flows = fp.get("value_flows", {})
            unguarded = fp.get("unguarded_sources", [])
            fp_root = fp.get("target")
        except json.JSONDecodeError:
            pass

    # Objective ids from the OPPLAN DAG, so every dispatch outcome records
    # against an objective (dispatches are linked, not parallel universes).
    plan = {}
    op_file = engagement / "opplan.json"
    if op_file.is_file():
        try:
            plan = json.loads(op_file.read_text())
        except json.JSONDecodeError:
            pass

    def _find_objective(kind: str, key: str, target_file: str = "") -> str | None:
        return opplan.find_objective(plan, kind, key, target_file)

    def _with_record_hint(prompt: str, oid: str | None) -> str:
        if not oid:
            return prompt
        return (prompt +
                f"\nLead records the outcome: `audit.py opplan record "
                f"{engagement} --id {oid} --result PASSED --outcome "
                f"<finding|no-finding|objective-met> --evidence <path>` or "
                f"`... --result BLOCKED --why <reason>` (blocked is not "
                f"coverage).")

    runbook = {
        "engagement": str(engagement),
        "max_iterations": args.max_iterations,
        "rule": "Nothing is a finding until there is a reproducible PoC under /tmp/opencode.",
        "anti_checklist": "Pattern dispatches are the coverage FLOOR, not the "
                          "hypothesis ceiling: the runbook carries one "
                          "valueflow narrative per three mechanical dispatches "
                          "(cap 10) — a hypothesis the subagent derives from "
                          "the target's own value map (origin=valueflow), "
                          "never one handed over from a pattern list. No "
                          "hypothesis may exist only because a grep matched.",
        "dispatches": [],
    }

    iteration = 0
    for t in targets:
        file_path = t["file"]
        # recon dispatch (each target gets its own surface map)
        iteration += 1
        map_oid = _find_objective("map", "", file_path)
        recon_prompt = _dispatch_prompt(
            "offsec-recon", file_path,
            {"id": "surface", "title": "surface map",
             "question": "", "hits": {}}, engagement, iteration)
        runbook["dispatches"].append({
            "iteration": iteration,
            "agent": "offsec-recon",
            "target": file_path,
            "origin": "surface",
            "objective": map_oid,
            "prompt": _with_record_hint(recon_prompt, map_oid),
            "artifact": f"{engagement}/recon/{Path(file_path).stem}.json",
        })
        # refute + poc for each INTERESTING blindspot (different falsifier each)
        for spot in spots[:6]:
            if iteration >= args.max_iterations:
                break
            pat_oid = _find_objective("pat", spot["id"])
            iteration += 1
            runbook["dispatches"].append({
                "iteration": iteration,
                "agent": "offsec-refuter",
                "target": file_path,
                "blindspot": spot["id"],
                "origin": "pattern",
                "objective": pat_oid,
                "prompt": _with_record_hint(
                    _dispatch_prompt("offsec-refuter", file_path, spot,
                                    engagement, iteration), pat_oid),
                "falsifier": spot["question"],
            })
            iteration += 1
            runbook["dispatches"].append({
                "iteration": iteration,
                "agent": "offsec-poc",
                "target": file_path,
                "blindspot": spot["id"],
                "origin": "pattern",
                "objective": pat_oid,
                "prompt": _with_record_hint(
                    _dispatch_prompt("offsec-poc", file_path, spot,
                                    engagement, iteration), pat_oid),
                "poc_dir": "/tmp/opencode",
            })

    # Anti-checklist floor: value-flow narrative dispatches. The hypothesis is
    # constructed by the subagent from the fingerprint's value map — attacker,
    # entry, invariant, sequence — never handed over from a pattern list.
    if unguarded and fp_root:
        total = len(runbook["dispatches"])
        # one narrative per three mechanical dispatches => >=25% final share
        # while the cap (10) binds; the cap bounds subagent cost on huge runbooks
        want = min(10, max(3, total // 3))
        for src in unguarded[:want]:
            iteration += 1
            target_file = str(Path(fp_root) / src.get("file", ""))
            att_oid = _find_objective(
                "att", f"{src.get('file')}:{src.get('line')}", target_file)
            runbook["dispatches"].append({
                "iteration": iteration,
                "agent": "offsec-refuter",
                "target": target_file,
                "origin": "valueflow",
                "objective": att_oid,
                "prompt": _with_record_hint(
                    _narrative_prompt(target_file, src, flows, iteration),
                    att_oid),
                "falsifier": "the control condition your own narrative names "
                             "as able to make it impossible",
            })

    # origin split: makes checklist degeneration visible (pattern share too
    # high = hypotheses exist only because a grep matched).
    split = {}
    for d in runbook["dispatches"]:
        o = d.get("origin", "unknown")
        split[o] = split.get(o, 0) + 1
    runbook["origin_split"] = split

    print(json.dumps(runbook, indent=2))
    runbook_path = engagement / "reiterate-runbook.json"
    runbook_path.write_text(json.dumps(runbook, indent=2) + "\n")
    print(f"\nRunbook written to {runbook_path}")
    print(f"Total dispatches: {len(runbook['dispatches'])} (iterations: {iteration})")
    print(f"Origin split: {split}")
    print("\nExecute each dispatch via the `subagent` tool. Record results in the "
          "ledger: add -> (non-author) review --by (file:line) -> gate/promote.")
    print("Nothing is a reported finding until REPRODUCIBLE + non-author review.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
