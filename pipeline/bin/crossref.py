#!/usr/bin/env python3
"""crossref - NO_SIGNAL harvest & cross-match engine.

A NO_SIGNAL section is not a dead end — it is a **differential oracle**.
Everything learned from it (the pattern, the guard mechanism, the invariant,
the boundary, the developer's intent) is harvested and matched against every
OTHER section of the target. The rule:

    pattern present in A (guarded, safe)  +  pattern present in B (unguarded)
    ----------------------------------------------------------------------
    => B is a lead; the delta between them is the hypothesis.

This is how high-value vulns are found by reference, not by luck: the safe
section proves the developer KNEW the pattern needed a guard, and the unsafe
section proves they forgot it there.

Modes:
  harvest <engagement>   extract learnings from NO_SIGNAL/REFUTED sections
                         and from guarded code shapes → harvest.jsonl
  match   <engagement>   match harvest learnings against ALL target files;
                         emit leads where the pattern appears WITHOUT its
                         guard, or the invariant is computed differently
  chain   <engagement>   feed matched leads back into the reiteration runbook
                         as first-class hypotheses (with the delta as the
                         falsifier)

Usage:
    python3 bin/crossref.py harvest engagements/x
    python3 bin/crossref.py match   engagements/x
    python3 bin/crossref.py chain   engagements/x [--max-iterations 20]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import opplan  # noqa: E402  (same dir; objective matching shared with the DAG)

HOME = Path.home()

SKIP_DIRS = {
    ".git", "node_modules", "target", "out", "cache", "lib", "vendor", "dist",
    "build", ".venv", "venv", "__pycache__", ".next", "artifacts", "broadcast",
    "coverage", ".idea", ".vscode",
}
EXTENSIONS = {".sol", ".rs", ".move", ".py", ".js", ".ts", ".go"}

# Each harvestable pattern: id, what the GUARD looks like (present = safe),
# what the UNGUARDED shape looks like (the lead), and the invariant it protects.
# harvest finds the guard; match finds the absence.
PATTERNS = [
    {
        "id": "XR-REENTRANCY",
        "guard": r"nonReentrant|@reentrancy|ReentrancyGuard|lock\b|_locked",
        "unguarded": r"function\s+\w+\s*\([^)]*\)[^{]*\{[^}]*(transfer|call|swap|mint|burn|withdraw)",
        "invariant": "state updated before external interaction (CEI)",
        "note": "guard present in A proves the dev knew; absence in B is the lead",
    },
    {
        "id": "XR-ACCESS",
        "guard": r"onlyOwner|onlyRole|onlyOperator|onlyAdmin|auth\b|_checkRole|msg\.sender\s*==",
        "unguarded": r"function\s+\w+\s*\([^)]*\)\s+(external|public)[^{]*\{[^}]*(transfer|mint|burn|update|set|slash)",
        "invariant": "privileged mutation is role-gated",
        "note": "same write path guarded in A, open in B",
    },
    {
        "id": "XR-SATURATION",
        "guard": r"min\(|max\(|uint128\(|uint96\(|uint160\(|uint168\(|SafeCast|\.toUint|saturating",
        "unguarded": r"\w+\s*\*\s*\w+\s*[/+\-]|=\s*\w+\s*\+\s*\w+\s*;",
        "invariant": "narrowed values are clamped before packing",
        "note": "clamp in A, raw math in B",
    },
    {
        "id": "XR-OVERWITHDRAW",
        "guard": r"require\(\s*\w+\s*<=\s*\w+|assert\(\s*\w+\s*<=\s*\w+|<=\s*balanceOf|<=\s*totalSupply|<=\s*reserved",
        "unguarded": r"transfer\(\s*[\w.]+\s*,\s*[\w.]+\s*\)|safeTransfer\(\s*[\w.]+\s*,\s*[\w.]+",
        "invariant": "outgoing amount is capped to available balance",
        "note": "cap in A, uncapped transfer in B",
    },
    {
        "id": "XR-ORACLE",
        "guard": r"block\.timestamp\s*-\s*\w+\s*[<>]=?|staleness|lastUpdate|deviation|heartbeat|answer\s*<=",
        "unguarded": r"latestRoundData|getReserves|slot0|getAmountOut|priceFeed|_usd\(|ethUsd",
        "invariant": "price reads are staleness/deviation guarded",
        "note": "guarded oracle in A, raw spot read in B",
    },
    {
        "id": "XR-TOKEN",
        "guard": r"SafeERC20|safeTransfer|safeTransferFrom|require\(\s*\w+\.transfer|IERC20Minimal",
        "unguarded": r"\.transfer\(|\.transferFrom\(",
        "invariant": "token transfers check the boolean / use SafeERC20",
        "note": "SafeERC20 in A, raw transfer in B",
    },
    {
        "id": "XR-CEI",
        "guard": r"=\s*[\w.]+\s*;\s*//\s*(effect|state)|_balanceOf\[\w+\]\s*=|_total\w*\s*\+=",
        "unguarded": r"\.transfer\(|\.call\{|\.send\(",
        "invariant": "checks-effects-interactions order",
        "note": "effects-before-interactions in A, reversed in B",
    },
    {
        "id": "XR-SLIPPAGE",
        "guard": r"minOut|amountOutMin|quote\s*<=|>=\s*quoted|minReturn|slippage",
        "unguarded": r"swap\(|burn\(|redeem\(|mint\(",
        "invariant": "quoted return is asserted on output",
        "note": "min-return enforced in A, not in B",
    },
    {
        "id": "XR-INIT",
        "guard": r"initializer|reinitializer|notInitializing|_initialized|alreadyinitialized",
        "unguarded": r"function\s+initialize\s*\(",
        "invariant": "initialization is one-shot",
        "note": "guarded initialize in A, re-initializable in B",
    },
    {
        "id": "XR-UPGRADE",
        "guard": r"_authorizeUpgrade|onlyOwner.*upgrade|UUPSUpgradeable| timelock",
        "unguarded": r"upgradeTo|upgradeToAndCall|delegatecall",
        "invariant": "upgrade path is authorized",
        "note": "authorized upgrade in A, open delegatecall in B",
    },
]

# Compile once
_COMPILED_GUARD = {p["id"]: re.compile(p["guard"], re.MULTILINE) for p in PATTERNS}
_COMPILED_UNGUARDED = {p["id"]: re.compile(p["unguarded"], re.MULTILINE) for p in PATTERNS}


def _iter_source_files(root: Path):
    for path in root.rglob("*"):
        if path.is_dir():
            continue
        if set(path.relative_to(root).parts) & SKIP_DIRS:
            continue
        if path.suffix not in EXTENSIONS:
            continue
        yield path


def _read(path: Path) -> str:
    try:
        return path.read_text(errors="replace")
    except OSError:
        return ""


def cmd_harvest(engagement: Path) -> int:
    """Extract learnings from NO_SIGNAL/REFUTED ledger claims + guarded code shapes."""
    ledger_path = engagement / "ledger.jsonl"
    claims = []
    if ledger_path.is_file():
        for ln in ledger_path.read_text().splitlines():
            try:
                claims.append(json.loads(ln))
            except json.JSONDecodeError:
                continue

    # Learnings from NO_SIGNAL / REFUTED claims: what was examined and found safe.
    nosignal_learnings = []
    for c in claims:
        if c.get("state") in ("NO_SIGNAL", "REFUTED"):
            nosignal_learnings.append({
                "id": c.get("id"),
                "state": c.get("state"),
                "title": c.get("title"),
                "refs": c.get("refs", []),
                "observation": c.get("observation", ""),
            })

    # Learnings from guarded code shapes: find every guard present in the target.
    target = _resolve_target(engagement)
    guarded = []
    if target and target.is_dir():
        for path in _iter_source_files(target):
            text = _read(path)
            for p in PATTERNS:
                if _COMPILED_GUARD[p["id"]].search(text):
                    guarded.append({
                        "pattern": p["id"],
                        "invariant": p["invariant"],
                        "file": str(path),
                        "note": p["note"],
                    })

    harvest = {
        "engagement": str(engagement),
        "target": str(target) if target else None,
        "nosignal_learnings": nosignal_learnings,
        "guarded_patterns": guarded,
        "summary": {
            "nosignal_claims": len(nosignal_learnings),
            "guarded_shapes": len(guarded),
            "patterns_with_guards": sorted({g["pattern"] for g in guarded}),
        },
    }
    out = engagement / "harvest.jsonl"
    out.write_text(json.dumps(harvest, indent=2) + "\n")
    print(f"harvested {len(nosignal_learnings)} NO_SIGNAL/REFUTED learnings + "
          f"{len(guarded)} guarded shapes → {out}")
    print(f"patterns with guards: {', '.join(harvest['summary']['patterns_with_guards']) or 'none'}")
    return 0


def _resolve_target(engagement: Path) -> Path | None:
    """Find the target dir from scope.json or the engagement's parent."""
    scope = engagement / "scope.json"
    if scope.is_file():
        try:
            data = json.loads(scope.read_text())
            # scope.json doesn't store the target path; infer from engagement name
        except json.JSONDecodeError:
            pass
    # Convention: engagement dir is engagements/<name>, target is ~/audit-kit/engagements/<name>/target
    # or the targets.json has absolute paths.
    targets = engagement / "targets.json"
    if targets.is_file():
        try:
            data = json.loads(targets.read_text())
            sel = data.get("selected", [])
            if sel:
                # derive the target root from the first file path
                f = Path(sel[0]["file"])
                # walk up to the repo root (where foundry.toml / package.json lives)
                for parent in f.parents:
                    if (parent / "foundry.toml").is_file() or (parent / "package.json").is_file() \
                       or (parent / "Cargo.toml").is_file() or (parent / "Move.toml").is_file():
                        return parent
                return f.parent
        except (json.JSONDecodeError, KeyError, IndexError):
            pass
    return None


def cmd_match(engagement: Path) -> int:
    """Match harvest learnings against all target files; emit leads where the
    pattern appears WITHOUT its guard."""
    harvest_path = engagement / "harvest.jsonl"
    if not harvest_path.is_file():
        print("no harvest.jsonl — run `crossref harvest` first", file=sys.stderr)
        return 2
    harvest = json.loads(harvest_path.read_text())
    target = _resolve_target(engagement)
    if not target or not target.is_dir():
        print("could not resolve target dir", file=sys.stderr)
        return 2

    guarded_by_pattern = {}
    for g in harvest.get("guarded_patterns", []):
        guarded_by_pattern.setdefault(g["pattern"], set()).add(g["file"])

    leads = []
    for path in _iter_source_files(target):
        text = _read(path)
        for p in PATTERNS:
            pid = p["id"]
            unguarded_hits = list(_COMPILED_UNGUARDED[pid].finditer(text))
            if not unguarded_hits:
                continue
            guarded_files = guarded_by_pattern.get(pid, set())
            # A lead: the unguarded shape is here, and the guard exists SOMEWHERE
            # in the target (proving the dev knew the pattern) but NOT in this file.
            if guarded_files and str(path) not in guarded_files:
                # Score the lead: how surgical is it?
                score = 0
                reasons = []
                # 1. Is the unguarded shape in an external/public write function?
                if re.search(r"function\s+\w+\s*\([^)]*\)\s+(external|public)", text):
                    score += 2
                    reasons.append("external/public fn present")
                # 2. Density: more unguarded hits = more surface
                score += min(len(unguarded_hits), 5)
                # 3. Is the guard in a SAME-DIR file (same contract family)?
                same_dir = any(Path(gf).parent == path.parent for gf in guarded_files)
                if same_dir:
                    score += 3
                    reasons.append("guard in same-dir file")
                # 4. Does this file have OTHER guards too (mixed = suspicious)?
                other_guards = sum(1 for pp in PATTERNS
                                   if _COMPILED_GUARD[pp["id"]].search(text)
                                   and pp["id"] != pid)
                if other_guards:
                    score += 1
                    reasons.append(f"{other_guards} other guards present (mixed)")
                # 5. Value-target bonus: is this file in the selected top-12?
                leads.append({
                    "pattern": pid,
                    "invariant": p["invariant"],
                    "file": str(path),
                    "score": score,
                    "reasons": reasons,
                    "unguarded_hits": len(unguarded_hits),
                    "guard_exists_in": sorted(guarded_files)[:5],
                    "note": p["note"],
                    "state": "INTERESTING",
                    "falsifier": f"Does {path} actually need this guard, or is the "
                                 f"unguarded shape unreachable / already safe by construction? "
                                 f"Read file:line before claiming.",
                })

    # Rank by score, keep the strongest. A few strong hypotheses beat 400 weak ones.
    leads.sort(key=lambda l: (-l["score"], l["file"]))
    top = leads[:30]

    out = engagement / "leads.json"
    out.write_text(json.dumps({
        "leads": top,
        "total_matched": len(leads),
        "summary": {
            "total_leads": len(top),
            "total_matched": len(leads),
            "by_pattern": {pid: sum(1 for l in top if l["pattern"] == pid) for pid in
                           sorted({l["pattern"] for l in top})},
            "top_scores": [l["score"] for l in top[:10]],
        },
    }, indent=2) + "\n")
    print(f"matched {len(leads)} raw leads, ranked → kept top {len(top)} → {out}")
    for pid, n in json.loads(out.read_text())["summary"]["by_pattern"].items():
        print(f"  {pid}: {n}")
    return 0


def cmd_chain(engagement: Path, max_iterations: int) -> int:
    """Feed matched leads into the reiteration runbook as first-class hypotheses."""
    leads_path = engagement / "leads.json"
    if not leads_path.is_file():
        print("no leads.json — run `crossref match` first", file=sys.stderr)
        return 2
    leads = json.loads(leads_path.read_text()).get("leads", [])

    runbook_path = engagement / "reiterate-runbook.json"
    runbook = {"dispatches": [], "rule": "Nothing is a finding until there is a "
               "reproducible PoC under /tmp/opencode.", "crossref_leads": []}
    if runbook_path.is_file():
        try:
            runbook = json.loads(runbook_path.read_text())
        except json.JSONDecodeError:
            pass
    runbook.setdefault("crossref_leads", [])
    runbook.setdefault("dispatches", [])

    plan = {}
    op_path = engagement / "opplan.json"
    if op_path.is_file():
        try:
            plan = json.loads(op_path.read_text())
        except json.JSONDecodeError:
            pass

    def _linked(target_file):
        return opplan.find_objective(plan, "file", target_file=target_file or "")

    iteration = len(runbook.get("dispatches", []))
    for lead in leads[:max_iterations]:
        iteration += 1
        prompt = (
            f"REFUTE crossref lead {lead['pattern']} in {lead['file']}.\n"
            f"Invariant: {lead['invariant']}\n"
            f"The guard for this pattern EXISTS in the target "
            f"({', '.join(lead['guard_exists_in'][:3])}) but is ABSENT here.\n"
            f"Falsifier: {lead['falsifier']}\n"
            "Make ONE genuine attempt to break this lead. Read the file:line before "
            "claiming anything. Return REFUTED (file:line why the unguarded shape is "
            "safe/unreachable), NO_SIGNAL, or INTERESTING (exact boundary-violating "
            "input + file:line). Do not rate severity."
        )
        runbook["dispatches"].append({
            "iteration": iteration,
            "agent": "offsec-refuter",
            "target": lead["file"],
            "crossref": lead["pattern"],
            "origin": "differential",
            "objective": _linked(lead["file"]),
            "prompt": prompt,
            "falsifier": lead["falsifier"],
            "source": "crossref-lead",
        })
        runbook["crossref_leads"].append({
            "pattern": lead["pattern"],
            "file": lead["file"],
            "invariant": lead["invariant"],
        })

    opplan.resplit(runbook)
    runbook_path.write_text(json.dumps(runbook, indent=2) + "\n")
    print(f"chained {min(len(leads), max_iterations)} crossref leads into the runbook "
          f"({len(runbook['dispatches'])} total dispatches, origin split "
          f"{runbook['origin_split']}) → {runbook_path}")
    print("Each lead is a differential hypothesis: the guard exists elsewhere in the "
          "target, so its absence here is the falsifiable delta.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="crossref", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("harvest", help="extract learnings from NO_SIGNAL sections + guarded shapes")
    p.add_argument("engagement")
    p.set_defaults(func=cmd_harvest)

    p = sub.add_parser("match", help="match harvest learnings against all targets; emit leads")
    p.add_argument("engagement")
    p.set_defaults(func=cmd_match)

    p = sub.add_parser("chain", help="feed matched leads into the reiteration runbook")
    p.add_argument("engagement")
    p.add_argument("--max-iterations", type=int, default=20)
    p.set_defaults(func=cmd_chain)

    args = ap.parse_args(argv)
    engagement = Path(args.engagement).expanduser().resolve()
    if not engagement.is_dir():
        print(f"not a directory: {engagement}", file=sys.stderr)
        return 2
    if args.cmd == "chain":
        return args.func(engagement, args.max_iterations)
    return args.func(engagement)


if __name__ == "__main__":
    raise SystemExit(main())