#!/usr/bin/env python3
"""fingerprint - deep codebase study + value/data-flow fingerprinting BEFORE a hunt.

Before hypotheses, understand the SYSTEM: how money and data enter it, how they
can leave, what accounting tracks them, and what guards the exits. The best
exploit is almost always a path where value leaves without a matching entry, or
where the accounting that should balance it is fed by a parameter instead of a
measured delta, or where a guard is missing on a source.

This produces, per target:
  1. STACK FINGERPRINT   language, framework, architecture (proxy/upgradeable,
                         token standard, DeFi protocol type, oracle dependence)
  2. VALUE FLOWS         sinks (value IN: deposit/mint/transferFrom-in/payable/
                         receive/fund/stake), sources (value OUT: withdraw/burn/
                         claim/redeem/transfer-out/call{value}), and the
                         accounting state that tracks them
  3. GUARD MAP           which sources are access-controlled / checked / bounded
  4. EXPLOIT PATHS       candidate paths where a source is reachable without a
                         matching sink or check, or accounting is parameter-fed

These become pre-hunt hypotheses: the fingerprint tells the hunter WHERE the
value is and WHERE it can leak, so the blindspot/crossref/proofread passes have
a map to work from.

Usage:
    python3 bin/fingerprint.py <target-dir> [--engagement <dir>] [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

SKIP_DIRS = {"deprecated", "_vendor", "vendor", "mocks", "mock", "test", "tests",
             "harness", "script", "scripts", "foundry", "interfaces", "spec",
             "lib", "node_modules", "broadcast"}
EXTENSIONS = {".sol", ".rs", ".move"}

# --- value sinks: where money/tokens ENTER ---
SINK_PATTERNS = [
    (r"function\s+\w*[Dd]eposit\w*\s*\(", "deposit"),
    (r"function\s+\w*[Mm]int\w*\s*\(", "mint"),
    (r"function\s+\w*[Ff]und\w*\s*\(", "fund"),
    (r"function\s+\w*[Ss take]+\w*\s*\(", "stake"),
    (r"function\s+receive\s*\(\s*\)\s*(external\s*)?(payable)?", "receive()"),
    (r"function\s+\w*[Pp]ayable\s*\(", "payable-fn"),
    (r"\)\s*external\s+payable", "external-payable"),
    (r"transferFrom\s*\(", "transferFrom-in"),
    (r"function\s+\w*[Ss]take\w*\s*\(", "stake"),
]
# --- value sources: where money/tokens LEAVE ---
SOURCE_PATTERNS = [
    (r"function\s+\w*[Ww]ithdraw\w*\s*\(", "withdraw"),
    (r"function\s+\w*[Bb]urn\w*\s*\(", "burn"),
    (r"function\s+\w*[Cc]laim\w*\s*\(", "claim"),
    (r"function\s+\w*[Rr]edeem\w*\s*\(", "redeem"),
    (r"function\s+\w*[Pp]ayout\w*\s*\(", "payout"),
    (r"function\s+\w*[Ee]xit\w*\s*\(", "exit"),
    (r"function\s+\w*[Ss]ettle\w*\s*\(", "settle"),
    (r"\.call\{\s*value", "call{value}"),
    (r"safeTransfer\s*\(|\.transfer\s*\(", "transfer-out"),
    (r"_sendValue|sendValue|_sendETH", "send-value"),
]
# --- accounting: state that tracks value ---
ACCOUNTING_PATTERNS = [
    (r"mapping\(address\s*=>\s*uint\w*\)\s*(private\s+)?(public\s+)?\w*[Bb]alance", "balance-mapping"),
    (r"mapping\(address\s*=>\s*uint\w*\)\s*\w*[Ss]hares", "shares-mapping"),
    (r"\btotalSupply\b|\btotalShares\b|\btotalPooledEther\b|\btotalAssets\b", "total-supply"),
    (r"\blockedEther\w*|\bstagedBalance\b|\bpendingEther\b", "locked/staged-ether"),
    (r"\buint\w*\s+(public\s+)?\w*[Bb]alance\b", "balance-var"),
]
# --- guards ---
GUARD_PATTERNS = [
    (r"onlyOwner|onlyRole|onlyAdmin|onlyOperator|_checkRole|auth\b", "access-control"),
    (r"nonReentrant|ReentrancyGuard|_lock\b|whenNotLocked", "reentrancy-guard"),
    (r"require\(|revert\s|if\s*\(", "checks"),
    (r"whenResumed|whenNotPaused|_checkResumed|whenDepositsNotPaused", "pause-gate"),
    (r"_isReportFresh|freshReport|REPORT_FRESHNESS|latestReportTimestamp", "freshness-gate"),
]

STACK_MARKERS = [
    (r"pragma solidity\s+(\S+)", "solidity"),
    (r"import.*@openzeppelin|oz\.|openzeppelin", "openzeppelin"),
    (r"import.*forge-std|import.*forge/std|Test\s+is", "foundry"),
    (r"import.*@pancakeswap|@uniswap|@aave|@liquity|@morpho", "defi-protocol-deps"),
    (r"Ownable|AccessControl", "access-control-lib"),
    (r"UUPSUpgradeable|Initializable|Upgradeable|proxy", "upgradeable/proxy"),
    (r"ERC20|IERC20", "erc20"),
    (r"ERC721|IERC721", "erc721"),
    (r"delegatecall", "delegatecall"),
    (r"assembly\s*\{", "inline-assembly"),
    (r"SafeERC20|safeTransfer", "safe-erc20"),
    (r"CREATE2|create2|clone|Clones", "minimal-proxy/clone"),
]


def _iter_source(root: Path):
    for path in root.rglob("*"):
        if path.is_dir():
            continue
        if any(part in SKIP_DIRS or part.startswith("test") for part in path.relative_to(root).parts):
            continue
        if path.suffix not in EXTENSIONS:
            continue
        yield path


def fingerprint_stack(root: Path) -> dict:
    markers = defaultdict(list)
    solidity_versions = set()
    nfiles = 0
    for path in _iter_source(root):
        nfiles += 1
        try:
            text = path.read_text(errors="replace")
        except OSError:
            continue
        for pat, name in STACK_MARKERS:
            for m in re.finditer(pat, text):
                if name == "solidity":
                    v = re.search(r"(\d+\.\d+\.\d+)", m.group(1))
                    solidity_versions.add(v.group(1) if v else m.group(1))
                elif len(markers[name]) < 3:
                    markers[name].append(str(path.relative_to(root)))
    return {
        "source_files": nfiles,
        "solidity_versions": sorted(solidity_versions),
        "markers": dict(markers),
        "upgradeable": bool(markers.get("upgradeable/proxy")),
        "uses_delegatecall": bool(markers.get("delegatecall")),
        "token_standards": [s for s in ("erc20", "erc721") if markers.get(s)],
    }


def _has_guard(mods: str, body: str) -> bool:
    """Guard evidence for a value-moving function.

    Signature modifiers are the strongest evidence; body-level checks count too
    when they bind the CALLER correctly (msg.sender, not tx.origin), pin an
    authority (owner/impl/admin/role), or enforce a caller-supplied floor
    (minOut / dust / dead-shares). A require on tx.origin is deliberately NOT
    guard evidence — that is the phishing hole itself.
    """
    if re.search(r"onlyOwner|onlyRole|onlyAdmin|onlyOperator|onlyExecutor|"
                 r"nonReentrant|whenResumed|whenNotPaused|_checkResumed|"
                 r"whenDepositsNotPaused|_auth|only\w+", mods):
        return True
    if not re.search(r"\brequire\s*\(|\brevert\b|\bif\s*\(", body):
        return False
    if re.search(r"(require|if)\s*\([^)]*msg\.sender", body, re.I):
        return True
    if "tx.origin" in body:
        return False   # tx.origin auth is the bug, not the guard
    if re.search(r"(require|if)\s*\([^)]*\b(owner|impl|admin|role|governor|"
                 r"guardian|master|controller)\b", body, re.I):
        return True
    if re.search(r"(require|if)\s*\([^)]*(\bmin\b|minOut|minAmount|MIN_|"
                 r"DEAD|dead|dust)", body):
        return True
    return False


def map_value_flows(root: Path) -> dict:
    """Find sinks, sources, accounting, and guards across the target."""
    sinks = defaultdict(list)    # pattern-name -> [file:line]
    sources = defaultdict(list)
    accounting = defaultdict(list)
    guards = defaultdict(list)
    # per-function guard analysis: for each source function, what guards wrap it?
    source_functions = []

    for path in _iter_source(root):
        try:
            text = path.read_text(errors="replace")
        except OSError:
            continue
        rel = str(path.relative_to(root))
        lines = text.splitlines()

        for pat, name in SINK_PATTERNS:
            for m in re.finditer(pat, text):
                ln = text.count("\n", 0, m.start()) + 1
                if len(sinks[name]) < 8:
                    sinks[name].append(f"{rel}:{ln}")
        for pat, name in SOURCE_PATTERNS:
            for m in re.finditer(pat, text):
                ln = text.count("\n", 0, m.start()) + 1
                if len(sources[name]) < 8:
                    sources[name].append(f"{rel}:{ln}")
        # parse function DEFINITIONS for guard analysis (value sources) — accurate,
        # unlike walking back from a call site which grabs the wrong function
        for fm in re.finditer(r"function\s+(\w+)\s*\(([^)]*)\)\s*([^{;]*)\{", text):
            fname, fargs, fmods = fm.group(1), fm.group(2), fm.group(3)
            # only value-moving function names
            if not re.search(r"(withdraw|burn|claim|redeem|payout|exit|settle|send|"
                             r"transfer|execute|repay|borrow|unstake|unwrap|swap)",
                             fname, re.I):
                continue
            # skip view/pure — they don't move value in state
            if re.search(r"\b(view|pure)\b", fmods):
                continue
            # grab the function body for body-level guard evidence
            body = ""
            start = fm.end() - 1
            depth, i = 0, start
            while i < len(text):
                if text[i] == "{":
                    depth += 1
                elif text[i] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
            body = text[start:i + 1]
            ln = text.count("\n", 0, fm.start()) + 1
            has_guard = _has_guard(fmods, body)
            source_functions.append({
                "file": rel, "line": ln, "kind": fname,
                "signature": re.sub(r"\s+", " ", f"function {fname}({fargs}) {fmods}").strip()[:100],
                "modifiers": fmods.strip()[:80], "guarded": has_guard,
            })
        for pat, name in ACCOUNTING_PATTERNS:
            for m in re.finditer(pat, text):
                ln = text.count("\n", 0, m.start()) + 1
                if len(accounting[name]) < 8:
                    accounting[name].append(f"{rel}:{ln}")
        for pat, name in GUARD_PATTERNS:
            for m in re.finditer(pat, text):
                ln = text.count("\n", 0, m.start()) + 1
                if len(guards[name]) < 8:
                    guards[name].append(f"{rel}:{ln}")

    # guard coverage: which value-source functions have NO signature-level guard?
    unguarded_sources = [sf for sf in source_functions if not sf["guarded"]]

    return {
        "sinks": dict(sinks),
        "sources": dict(sources),
        "accounting": dict(accounting),
        "guards": dict(guards),
        "source_functions": source_functions[:40],
        "unguarded_sources": unguarded_sources[:25],
    }


def trace_exploit_paths(root: Path, flows: dict) -> list:
    """Candidate exploit paths: value-out reachable without a matching gate,
    or accounting fed by a parameter rather than a measured delta."""
    paths = []
    # 1. unguarded sources = value can leave without an obvious gate
    for sf in flows.get("unguarded_sources", [])[:12]:
        paths.append({
            "path_type": "unguarded-source",
            "severity_hint": "high",
            "file": sf["file"], "line": sf["line"],
            "description": (f"Value-OUT function `{sf['kind']}` ({sf['signature'][:60]}) has no "
                            f"access-control/reentrancy/pause modifier in its signature. Trace whether "
                            f"a check exists in the body or a caller; if not, value leaves ungated."),
            "exploit_question": (f"Can `{sf['kind']}` be reached by an unintended caller, or with an "
                                f"amount that exceeds what was deposited? What invariant stops value-out "
                                f"> value-in here?"),
        })
    # 2. sinks vs sources imbalance heuristics
    n_sink_kinds = len(flows.get("sinks", {}))
    n_source_kinds = len(flows.get("sources", {}))
    if n_source_kinds > n_sink_kinds:
        paths.append({
            "path_type": "source-sink-imbalance",
            "severity_hint": "medium",
            "file": None, "line": None,
            "description": (f"{n_source_kinds} distinct value-OUT kinds vs {n_sink_kinds} value-IN kinds. "
                            f"More exits than entries is normal, but each exit must be bounded by a "
                            f"matching entry or an invariant."),
            "exploit_question": "For each source, is there a bounded sink or invariant that caps it?",
        })
    # 3. accounting present => look for parameter-fed accounting
    if flows.get("accounting"):
        paths.append({
            "path_type": "accounting-manipulation",
            "severity_hint": "high",
            "file": None, "line": None,
            "description": ("Accounting state exists (balances/shares/lockedEther). The classic exploit: "
                            "an accounting value credited from a caller parameter or an oracle report "
                            "rather than a measured balance delta, enabling inflation/deflation of the "
                            "tracked value."),
            "exploit_question": ("Is any balance/share/locked amount set from msg.value, a function "
                                 "parameter, or an oracle report instead of a measured delta? Can it be "
                                 "inflated (first-deposit/share-inflation) or drained?"),
        })
    return paths


def main(argv=None):
    ap = argparse.ArgumentParser(prog="fingerprint", description=__doc__)
    ap.add_argument("target")
    ap.add_argument("--engagement", default=None)
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)

    root = Path(args.target).expanduser().resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2

    stack = fingerprint_stack(root)
    flows = map_value_flows(root)
    exploit_paths = trace_exploit_paths(root, flows)

    out = {
        "target": str(root),
        "stack_fingerprint": stack,
        "value_flows": {
            "sinks": flows["sinks"], "sources": flows["sources"],
            "accounting": flows["accounting"], "guards": flows["guards"],
        },
        "unguarded_sources": flows["unguarded_sources"],
        "exploit_paths": exploit_paths,
    }
    out_path = Path(args.json) if args.json else (
        Path(args.engagement) / "fingerprint.json" if args.engagement else root / "fingerprint.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2) + "\n")

    print(f"[fingerprint] {stack['source_files']} source files | solc {stack['solidity_versions'] or '?'} | "
          f"upgradeable={stack['upgradeable']} delegatecall={stack['uses_delegatecall']}")
    print(f"[fingerprint] value SINKS (in):  {', '.join(flows['sinks'].keys()) or 'none'}")
    print(f"[fingerprint] value SOURCES(out): {', '.join(flows['sources'].keys()) or 'none'}")
    print(f"[fingerprint] accounting: {', '.join(flows['accounting'].keys()) or 'none'}")
    print(f"[fingerprint] {len(flows['unguarded_sources'])} value-OUT functions with no signature-level guard")
    print(f"[fingerprint] {len(exploit_paths)} exploit-path hypotheses:")
    for p in exploit_paths:
        print(f"  [{p['severity_hint']}] {p['path_type']}: {p['description'][:80]}")
    print(f"\n[fingerprint] wrote {out_path}")
    print("[fingerprint] feed these into the hunt: unguarded sources + parameter-fed accounting "
          "are where value leaks. The hunter attacks the exits first.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())