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


_SCOPE_DOC_NAMES = [
    "SECURITY.md", "security.md", "Security.md",
    "bug-bounty.md", "bugbounty.md", "BUG-BOUNTY.md", "bug_bounty.md",
    "BUG_BOUNTY.md", "BUGBOUNTY.md", "bounty.md", "BOUNTY.md", "Bounty.md",
    "SCOPE.md", "scope.md", "immunefi.md", "IMMUNEFI.md",
    "audit.md", "AUDIT.md", "audits.md", "CONTRIBUTING.md",
]
_SCOPE_DOC_DIRS = ["", "docs", "audit", "audits", "security", ".github", "bounty"]


def _read_scope_docs(target: Path) -> dict:
    """Read the target's own scope docs (never a hostname, always the program).

    Checks many filename conventions across common locations, scans the README
    for bounty-platform URLs, and flags when no in-repo scope doc exists so the
    hunter confirms scope on the bounty platform before active testing.
    """
    docs = {}
    for name in _SCOPE_DOC_NAMES:
        for d in _SCOPE_DOC_DIRS:
            p = (target / d / name) if d else (target / name)
            if p.is_file():
                key = f"{d}/{name}" if d else name
                docs[key] = p.read_text(errors="replace")
                break
    # scan README for bounty-platform URLs (Immunefi, Cantina, Sherlock, Hats, etc.)
    bounty_urls = []
    for readme_name in ("README.md", "readme.md", "README"):
        rp = target / readme_name
        if rp.is_file():
            rtext = rp.read_text(errors="replace")
            bounty_urls = re.findall(
                r"https?://[^\s)\]]*(?:immunefi\.com|cantina\.xyz|sherlock\.xyz|"
                r"hats\.finance|code4\.rena|audits\.2002dl\.com|bug bounty)[^\s)\]]*",
                rtext, re.I)
            bounty_urls = sorted(set(bounty_urls))
            break
    # in-scope address tables
    scope = {}
    for name, text in docs.items():
        addrs = re.findall(r"0x[0-9a-fA-F]{40}", text)
        if addrs:
            scope[name] = sorted(set(addrs))
    result = {"docs": docs, "addresses": scope, "bounty_urls": bounty_urls}
    if not docs and not bounty_urls:
        result["note"] = ("No in-repo scope doc found. Confirm the exact in-scope "
                          "contracts/addresses and rules on the bounty platform "
                          "(Immunefi/Cantina/Sherlock/etc.) before any active testing.")
    elif not docs and bounty_urls:
        result["note"] = ("Scope doc is not in the repo; a bounty-platform URL was "
                          "found in the README. Confirm in-scope addresses there.")
    return result


def _pick_value_targets(target: Path, scope_docs: dict) -> list:
    """Select highest-value targets: state-changing contracts, not views/interfaces.

    A bug needs state to corrupt. So a file only qualifies if it has at least one
    state-changing external/public function. Interfaces (declarations only), test /
    mock / harness files, and view-only getter contracts are skipped or penalized —
    they matched the old pattern scorer but hold no logic to audit.

    Among qualifying files, prioritizes:
      - state-changing external surface (count)
      - value-moving functions (transfer/mint/burn/withdraw/deposit/swap)
      - boundary math (CAP, width casts, saturating adds, checked subtractions)
      - cross-contract state ordering + oracle/share-price dependence
      - permissionless entry points
    """
    targets = []
    # directories that are never production audit surface
    SKIP_DIRS = {"deprecated", "_vendor", "vendor", "mocks", "mock", "test", "tests",
                 "harness", "script", "scripts", "foundry", "interfaces", "spec",
                 "lib", "node_modules", "broadcast"}
    sol_files = sorted(target.rglob("*.sol"))
    for f in sol_files:
        path_str = str(f)
        # skip non-production directories (deprecated, interfaces, mocks, tests, vendor, lib...)
        if any(part in SKIP_DIRS or part.startswith("test") or "mock" in part.lower()
               or "harness" in part.lower() or "spec" in part.lower() for part in f.parts):
            continue
        # skip test/harness files by name
        if re.search(r"\.t\.sol$|__Harness|\.spec\.sol$", f.name) or "harness" in f.name.lower():
            continue
        try:
            text = f.read_text(errors="replace")
        except OSError:
            continue
        # skip interface files: an `interface X` declaration, or I*.sol naming convention
        if re.search(r"^\s*interface\s+\w+", text, re.M):
            continue
        if f.name.startswith("I") and len(f.name) > 2 and f.name[1].isupper() and f.name.endswith(".sol"):
            # I-prefixed file: only keep if it has real implementations (function bodies)
            if not re.search(r"^\s*function\s+\w+[^;{]*\{", text, re.M):
                continue
        # classify external/public functions: state-changing vs view/pure
        sigs = re.findall(r"function\s+\w+\s*\([^)]*\)[^{;]*", text)
        state_changing = sum(1 for s in sigs
                             if re.search(r"\b(external|public)\b", s)
                             and not re.search(r"\b(view|pure)\b", s))
        view_pure = sum(1 for s in sigs if re.search(r"\b(view|pure)\b", s))
        # a file with no state-changing external function is not a hunt target
        if state_changing == 0:
            continue

        score = min(state_changing, 10)  # primary signal: state-changing surface
        reasons = [f"{state_changing} state-changing external fns"]
        for pat, w, r in [
            (r"\btransfer\(|\btransferFrom\(|\bmint\(|\bburn\(|\bwithdraw\(|"
             r"\bdeposit\(|\bswap\(|\bredeem\(|\bborrow\(|\brepay\(|\bclaim\(",
             3, "value-moving function"),
            (r"nonReentrant", 2, "reentrancy guard present"),
            (r"\bCAP\b|\b_cap\b|\bHARD_CAP\b|\bMAX_\w+", 3, "capacity boundary"),
            (r"uint128\(|uint96\(|uint168\(|uint160\(|uint104\(|int104\(", 3, "narrow width cast"),
            (r"\bmin\(|\bmax\(|uint256\(.*\)\s*-|ceilDiv|roundUp|roundDown", 2, "saturation/checked-math"),
            (r"PayoutLib|\.inject\(|\.allocate\(|\.applySettlement\(|onMintedShares|onBurnedShares",
             4, "cross-contract state"),
            (r"_usd\(|ethUsdValue|PriceOracle|getPooledEth|getSharesBy|shareRate|totalPooledEther|convertSnToBalance",
             3, "oracle/share-price dependent"),
            (r"function inject\(|function commit\(|function execute\w*\(|permissionless",
             3, "permissionless entry"),
            (r"known-issues|WP Ch\.", 2, "WP-diff / known-issues reference"),
            (r"mapping\(|\bstorage\b", 2, "holds storage state"),
        ]:
            if re.search(pat, text):
                score += w
                reasons.append(r)
        # penalize view-heavy getter contracts (mostly reads, little writes)
        if view_pure > state_changing * 3:
            score = max(1, int(score * 0.3))
            reasons.append(f"view-heavy ({view_pure} view vs {state_changing} write) — penalized")
        # penalize files under a views/ directory (read-mostly surface)
        if "views" in f.parts:
            score = max(1, int(score * 0.5))
            reasons.append("under views/ (penalized)")
        if score:
            targets.append({"file": path_str, "score": score, "reasons": reasons})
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
