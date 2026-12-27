#!/usr/bin/env python3
"""proofread - a self-critique loop that finds MORE bugs by attacking the
engine's own narrowing.

The first pass narrows: hypotheses get refuted, leads get triaged, blindspots
get recorded. That is exactly where a missed bug hides — in the assumption that
closed a claim. This loop proofreads those closures and deepens:

  INVERT      a claim was refuted "because Y". Generate: what if Y fails at the
              boundary, or Y is enforced only on one path?
  REOPEN      the refutation listed conditions that would reopen the lead. Turn
              each into a concrete hypothesis to test.
  SIBLING     a pattern/guard was absent in F but present in [G,H]. Do F's
              siblings (same dir, same role, same base) share the gap?
  ADJACENT    a claim is about F. What does F call, and what calls F? The bug
              often lives one hop out, in the interaction.
  BOUNDARY    bounded math ("amount <= X"). Probe the exact boundary and the
              cast/division that feeds it.
  CROSSCUT    a blindspot was NO_SIGNAL on this target. Does a sibling contract
              or a later pass expose it?

Each deepened hypothesis is written back with a `deepening_type` and a concrete
`falsifier`, then appended to the reiteration runbook so the hunt executes it.
Run repeatedly (the loop) — each pass attacks the previous pass's conclusions.

Usage:
    python3 bin/proofread.py <engagement-dir> [--depth N] [--max-new N]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import opplan  # noqa: E402  (same dir; objective matching shared with the DAG)


def _load(engagement: Path, name: str):
    p = engagement / name
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text())
    except json.JSONDecodeError:
        return None


def _load_jsonl(engagement: Path, name: str) -> list:
    p = engagement / name
    if not p.is_file():
        return []
    out = []
    for ln in p.read_text().splitlines():
        try:
            out.append(json.loads(ln))
        except json.JSONDecodeError:
            continue
    return out


def _sibling_files(engagement: Path, file_path: str, limit: int = 6) -> list:
    """Files in the same directory, or sharing a base/class name."""
    f = Path(file_path)
    if not f.is_file():
        return []
    sibs = [str(p) for p in f.parent.glob("*.sol") if p.name != f.name]
    return sibs[:limit]


def _extract_reopen_conditions(observation: str) -> list:
    """Pull 'reopen' style conditions out of a refutation observation."""
    conds = []
    if not observation:
        return conds
    # look for sentences with reopen/if/gain/bypass/compromise/fail/leak
    for sent in re.split(r"(?<=\.)\s+", observation):
        if re.search(r"\b(reopen|if |gains|bypass|compromis|fail|leak|not enforced|"
                     r"unbound|exceed|overflow|missing|absent)\b", sent, re.I):
            conds.append(sent.strip())
    return conds[:4]


def generate(engagement: Path, max_new: int) -> list:
    """Generate deepened hypotheses from the engagement's current analysis."""
    ledger = _load_jsonl(engagement, "ledger.jsonl")
    leads_doc = _load(engagement, "leads.json") or {}
    leads = leads_doc.get("leads", [])
    blindspots = (_load(engagement, "blindspots/blindspots.json") or {}).get("blindspots", [])
    targets = (_load(engagement, "targets.json") or {}).get("selected", [])

    new_hyp = []
    seen = set()

    def add(h):
        key = (h["deepening_type"], h.get("target_file"), h.get("source_id"))
        if key in seen:
            return
        seen.add(key)
        if len(new_hyp) < max_new:
            new_hyp.append(h)

    # --- INVERT + REOPEN + ADJACENT from investigated ledger claims ---
    for c in ledger:
        cid = c.get("id")
        state = c.get("state")
        obs = c.get("observation", "")
        refs = c.get("refs", [])
        tf = refs[0].split(":")[0] if refs else None
        if state in ("NO_SIGNAL", "REFUTED", "WEAK_SIGNAL"):
            # INVERT: attack the closure assumption
            add({
                "deepening_type": "INVERT", "source_id": cid, "target_file": tf,
                "state": "INTERESTING",
                "title": f"Invert closure of {cid}: test the assumption that made it safe",
                "falsifier": (f"{cid} was closed assuming a bound/guard/role holds. "
                              f"Find the path where that assumption FAILS: the boundary "
                              f"value, the override/bypass path, the unbound caller, or "
                              f"the sibling that lacks the guard. Quote file:line."),
            })
            # REOPEN: turn listed conditions into hypotheses
            for i, cond in enumerate(_extract_reopen_conditions(obs)):
                add({
                    "deepening_type": "REOPEN", "source_id": cid, "target_file": tf,
                    "state": "INTERESTING",
                    "title": f"Reopen condition for {cid}: {cond[:70]}",
                    "falsifier": f"Refutation of {cid} listed: \"{cond[:120]}\". "
                                 f"Test whether this condition is actually reachable. "
                                 f"Quote file:line for the reachability path.",
                })
            # ADJACENT: the interaction one hop out
            if tf:
                add({
                    "deepening_type": "ADJACENT", "source_id": cid, "target_file": tf,
                    "state": "INTERESTING",
                    "title": f"Adjacent surface of {cid}: what calls {Path(tf).name}, and what does it call?",
                    "falsifier": (f"{cid} was judged safe in isolation. The bug may live in the "
                                  f"interaction: trace the callers of {Path(tf).name} and the "
                                  f"contracts it calls. Is the safety assumption preserved across "
                                  f"the boundary? Quote file:line."),
                })

    # --- SIBLING from crossref leads (pattern absent in F, present in G/H) ---
    for l in leads:
        pat = l.get("pattern")
        tf = l.get("file")
        guard_in = l.get("guard_exists_in", [])
        for sib in _sibling_files(engagement, tf):
            add({
                "deepening_type": "SIBLING", "source_id": f"{pat}:{tf}", "target_file": sib,
                "state": "INTERESTING",
                "title": f"Sibling of {pat} lead: does {Path(sib).name} share the gap?",
                "falsifier": (f"The {pat} pattern was flagged in {Path(tf).name} (guard exists in "
                              f"{[Path(g).name for g in guard_in[:2]]}). Does sibling {Path(sib).name} "
                              f"have the same unguarded shape? Quote file:line."),
            })

    # --- BOUNDARY from blindspot hits ---
    for b in blindspots:
        if b.get("state") != "INTERESTING":
            continue
        hits = b.get("hits", {})
        # take the first file with hits
        for fpath, hl in list(hits.items())[:1]:
            add({
                "deepening_type": "BOUNDARY", "source_id": b["id"], "target_file": fpath,
                "state": "INTERESTING",
                "title": f"Boundary probe: {b['title']} in {Path(fpath).name}",
                "falsifier": (f"{b['id']} ({b['title']}) has code shape in {Path(fpath).name}. "
                              f"Probe the exact boundary: {b.get('question','')[:140]} "
                              f"Quote file:line for the boundary value and whether it is reachable."),
            })

    # --- CROSSCUT: targets selected but not yet deeply investigated ---
    investigated_files = {c.get("refs", [""])[0].split(":")[0] for c in ledger if c.get("refs")}
    for t in targets:
        tf = t.get("file")
        if tf and tf not in investigated_files:
            add({
                "deepening_type": "CROSSCUT", "source_id": tf, "target_file": tf,
                "state": "INTERESTING",
                "title": f"Un-investigated high-value target: {Path(tf).name}",
                "falsifier": (f"{Path(tf).name} was selected as high-value (score {t.get('score')}) "
                              f"but not yet investigated. Run the blindspot + hypothesis pass on it. "
                              f"Reasons it was selected: {', '.join(t.get('reasons', [])[:3])}."),
            })

    return new_hyp


def main(argv=None):
    ap = argparse.ArgumentParser(prog="proofread", description=__doc__)
    ap.add_argument("engagement")
    ap.add_argument("--depth", type=int, default=1, help="proofread passes to run")
    ap.add_argument("--max-new", type=int, default=25, help="cap new hypotheses per pass")
    ap.add_argument("--json", default=None, help="write deepened hypotheses here")
    args = ap.parse_args(argv)

    engagement = Path(args.engagement).expanduser().resolve()
    if not engagement.is_dir():
        print(f"not a directory: {engagement}", file=sys.stderr)
        return 2

    all_new = []
    for depth in range(1, args.depth + 1):
        new = generate(engagement, args.max_new)
        if not new:
            print(f"[proofread] pass {depth}: no new hypotheses (analysis exhausted or converged)")
            break
        by_type = defaultdict(int)
        for h in new:
            by_type[h["deepening_type"]] += 1
        print(f"[proofread] pass {depth}: {len(new)} new hypotheses — {dict(by_type)}")
        all_new.extend(new)

    out_json = Path(args.json) if args.json else engagement / "proofread-hypotheses.json"
    out_json.write_text(json.dumps(all_new, indent=2) + "\n")

    # append to the runbook so the hunt executes them
    rb_path = engagement / "reiterate-runbook.json"
    runbook = {"dispatches": [], "rule": "Nothing is a finding until there is a "
               "reproducible PoC under /tmp/opencode.", "proofread_hypotheses": []}
    if rb_path.is_file():
        try:
            runbook = json.loads(rb_path.read_text())
        except json.JSONDecodeError:
            pass
    runbook.setdefault("dispatches", [])
    runbook.setdefault("proofread_hypotheses", [])

    plan = {}
    op_path = engagement / "opplan.json"
    if op_path.is_file():
        try:
            plan = json.loads(op_path.read_text())
        except json.JSONDecodeError:
            pass

    iteration = len(runbook["dispatches"])
    for h in all_new:
        iteration += 1
        tf = h.get("target_file")
        runbook["dispatches"].append({
            "iteration": iteration, "agent": "offsec-refuter",
            "target": tf, "deepening": h["deepening_type"],
            "origin": "proofread",
            "objective": opplan.find_objective(plan, "file",
                                               target_file=tf or ""),
            "source": h.get("source_id"), "prompt": h["falsifier"],
            "falsifier": h["falsifier"], "source_kind": "proofread",
        })
        runbook["proofread_hypotheses"].append({
            "deepening_type": h["deepening_type"], "source_id": h.get("source_id"),
            "target_file": h.get("target_file"), "title": h["title"],
        })
    opplan.resplit(runbook)
    rb_path.write_text(json.dumps(runbook, indent=2) + "\n")

    print(f"\n[proofread] {len(all_new)} deepened hypotheses -> {out_json}")
    print(f"[proofread] runbook now has {len(runbook['dispatches'])} dispatches "
          f"({len(runbook['proofread_hypotheses'])} from proofread)")
    print("[proofread] each deepened hypothesis attacks a previous pass's conclusion — "
          "run the loop again after investigating these to deepen further.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())