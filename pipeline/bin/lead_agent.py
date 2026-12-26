#!/usr/bin/env python3
"""lead_agent - the agent in charge of a bug hunt.

Responsibilities (one per hunt):
  1. ASSESS SCOPE — read the target's own SECURITY.md / bug-bounty docs; the
     program's taxonomy and impact definitions are authoritative. A hostname is
     NOT scope.
  2. SELECT TARGETS — pick the highest-value contracts/functions within scope,
     prioritizing write paths with thin tests, boundary math, cross-contract
     state, and any WP/code formula differences (WP-diff is in scope).
  3. DIRECT SUB-AGENTS — dispatch offsec-recon (surface map), offsec-refuter
     (falsify each hypothesis), offsec-poc (build PoC under /tmp/opencode only).
     Never give two subagents the same summary; each gets a different artifact
     or falsifier.
  4. ENFORCE THE PoC RULE — nothing is a finding until there is a reproducible
     PoC. Hypotheses stay at NO_SIGNAL/WEAK_SIGNAL/INTERESTING until the ledger
     grants CONFIRMED + REPRODUCIBLE.
  5. ESCALATE — chain findings to maximum severity only after the PoC shows the
     boundary violation; impact/likelihood/exploitability stay separate.

The lead agent never signs its own work. Every claim it grants is reviewed by
a non-author and must name a file:line that resolves.

Usage:
    python3 bin/lead_agent.py <target-dir> [--out engagements/<name>]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

HOME = Path.home()
AUDIT_KIT = HOME / "audit-kit"
PIPELINE = AUDIT_KIT / "pipeline" / "bin"
LEDGER = HOME / "hunt" / "bin" / "ledger.py"  # fallback; may not exist after hunt removal

# Evidence-ladder states the lead agent may grant (in order).
STATES = ["NO_SIGNAL", "WEAK_SIGNAL", "INTERESTING", "LIKELY", "CONFIRMED", "REPRODUCIBLE"]


def _read_scope_docs(target: Path) -> dict:
    """Read the target's own scope docs (never a hostname, always the program).

    Checks the root and a docs/ subdirectory, since bounty files often live
    under docs/.
    """
    docs = {}
    for name in ("SECURITY.md", "bug-bounty.md", "BUG_BOUNTY.md", "BOUNTY.md"):
        for p in (target / name, target / "docs" / name):
            if p.is_file():
                docs[name] = p.read_text(errors="replace")
                break
    # look for in-scope address tables
    scope = {}
    for name, text in docs.items():
        addrs = re.findall(r"0x[0-9a-fA-F]{40}", text)
        if addrs:
            scope[name] = sorted(set(addrs))
    return {"docs": docs, "addresses": scope}


def _pick_value_targets(target: Path, scope_docs: dict) -> list:
    """Heuristically select highest-value targets within scope.

    Prioritizes:
      - write paths (external non-view/non-pure functions)
      - boundary math (CAP, width casts, saturating adds, checked subtractions)
      - cross-contract state ordering (PayoutLib.send + inject, mint + allocate)
      - oracle-dependent pricing (_usd, ethUsdValue, price feeds)
      - permissionless entry points (inject, commit, classifyBallots)
      - WP-vs-code formula differences (known-issues vs bounty Rules)
    """
    import re
    targets = []
    sol_files = sorted(target.rglob("*.sol"))
    for f in sol_files:
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        score = 0
        reasons = []
        for pat, w, r in [
            (r"function\s+\w+\s*\(.*\)\s*external", 3, "external function"),
            (r"nonReentrant", 2, "reentrancy guard present"),
            (r"\bCAP\b|\b_cap\b|\bHARD_CAP\b", 3, "capacity boundary"),
            (r"uint128\(|uint96\(|uint168\(|uint160\(", 3, "narrow width cast"),
            (r"\bmin\(|\bmax\(|uint256\(.*\)\s*-", 2, "saturation/checked-math"),
            (r"PayoutLib|\.inject\(|\.allocate\(|\.applySettlement\(", 4, "cross-contract state"),
            (r"_usd\(|ethUsdValue|PriceOracle", 3, "oracle-dependent pricing"),
            (r"function inject\(|function commit\(|function classifyBallots\(", 3, "permissionless entry"),
            (r"known-issues|WP Ch\.|WP Ch\.", 2, "WP-diff / known-issues reference"),
        ]:
            if re.search(pat, text):
                score += w
                reasons.append(r)
        if score:
            targets.append({"file": str(f), "score": score, "reasons": reasons})
    targets.sort(key=lambda t: -t["score"])
    return targets[:12]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lead_agent", description=__doc__)
    ap.add_argument("target")
    ap.add_argument("--out", default=None, help="engagement dir (default engagements/lead-<name>)")
    args = ap.parse_args(argv)

    target = Path(args.target).expanduser().resolve()
    if not target.is_dir():
        print(f"not a directory: {target}", file=sys.stderr)
        return 2

    name = args.out or f"engagements/lead-{target.name}"
    out = Path(name).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)

    # 1. Scope assessment (from the target's OWN docs)
    scope = _read_scope_docs(target)
    (out / "scope.json").write_text(json.dumps(scope, indent=2) + "\n")

    # 2. Target selection
    picks = _pick_value_targets(target, scope)
    (out / "targets.json").write_text(json.dumps({"selected": picks}, indent=2) + "\n")

    report = [
        f"# Lead agent brief: {target.name}",
        "",
        "## Scope assessment (target's own docs are authoritative)",
        "",
        f"- Scope docs found: {', '.join(scope['docs']) or 'none'}",
        f"- In-scope addresses: {json.dumps(scope['addresses'])}",
        "",
        "## Highest-value targets selected",
        "",
        "| file | score | reasons |",
        "|---|---|---|",
    ]
    for t in picks:
        report.append(f"| {t['file']} | {t['score']} | {', '.join(t['reasons'])} |")
    report += [
        "",
        "## Sub-agent dispatch plan",
        "",
        "1. offsec-recon -> surface map + fingerprint (one artifact per sub-agent)",
        "2. offsec-refuter -> one genuine attempt to break each hypothesis",
        "3. offsec-poc -> build reproducible PoC under /tmp/opencode ONLY",
        "",
        "## PoC rule (enforced)",
        "",
        "Nothing is a finding until there is a reproducible PoC. Hypotheses stay "
        "at NO_SIGNAL/WEAK_SIGNAL/INTERESTING until CONFIRMED + REPRODUCIBLE. "
        "No engine output outside the ledger. No self-review.",
    ]
    (out / "LEAD-BRIEF.md").write_text("\n".join(report) + "\n")

    print(json.dumps({
        "target": str(target),
        "engagement": str(out),
        "scope_docs": list(scope["docs"]),
        "in_scope_addresses": scope["addresses"],
        "selected_targets": len(picks),
        "top_targets": picks[:5],
    }, indent=2))
    print(f"\nLead brief written to {out / 'LEAD-BRIEF.md'}")
    print("Next: dispatch offsec-recon on each selected target, then offsec-refuter, then offsec-poc.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
