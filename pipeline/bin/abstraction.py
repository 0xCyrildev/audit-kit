#!/usr/bin/env python3
"""abstraction - abstracts concrete leads into reusable bug CLASSES and finds
every instance of each class across the target. Supplements the chaining and
escalation logic with class-level reasoning.

The reiteration engine chains CONCRETE primitives ("reentrancy + access control
= theft"). The abstraction engine works one level up:

  ABSTRACT   each concrete lead / blindspot hit / refuted claim is mapped to a
             general bug CLASS (a invariant-that-breaks + a detection signature)
  INSTANCE   scan the whole target for EVERY instance of each class, not just
             the one that was found — the bug you saw is rarely the only one
  CO-OCCUR   two classes meeting in one contract is an escalation signal even
             before either is confirmed (class A + class B in file F => F is
             hotter than either alone)

This supplements `_escalate`: where reiteration chains confirmed findings by
name, abstraction chains by CLASS, so a confirmed instance of class A lights up
every other file that also instantiates A, and flags co-occurrence with B.

Usage:
    python3 bin/abstraction.py <target-dir> [--engagement <dir>] [--json out.json]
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

# The abstract bug-class library. Each class = an invariant that breaks + a
# detection signature. Derived from the blindspot patterns, the DeFiHackLabs
# root-cause classes, and the audit-findings classes.
ABSTRACT_CLASSES = [
    {
        "id": "ABS-narrowed-write", "name": "narrowed state write without SafeCast",
        "invariant": "a value is cast into a narrower storage type without a bounds check",
        "sig": r"uint(?:8|16|24|40|48|56|64|72|80|88|96|104|112|120|128|136|144|152|160|168|176|184|192|200|208|216|224|232|240|248|256)\s*\(\s*\w+\s*\)\s*(?:;|=)|\.\w+\s*=\s*uint(?:96|104|112|120|128)\(",
        "chainable_with": ["ABS-boundary-math", "ABS-balance-from-param"],
    },
    {
        "id": "ABS-unguarded-call", "name": "external call without reentrancy guard where state matters",
        "invariant": "state is read/written across an external call with no mutex",
        "sig": r"\.call\{|\.call\(|\.send\(|delegatecall|\.transfer\(| safeTransfer",
        "chainable_with": ["ABS-cross-contract-order", "ABS-balance-from-param"],
    },
    {
        "id": "ABS-missing-freshness", "name": "state read without a freshness/staleness gate",
        "invariant": "a value is used that a prior routine should have refreshed",
        "sig": r"latestReport|lastUpdate|lastReportTimestamp|_isReportFresh|REPORT_FRESHNESS|staleness",
        "chainable_with": ["ABS-oracle-dep", "ABS-cross-contract-order"],
    },
    {
        "id": "ABS-balance-from-param", "name": "balance/amount credited from a parameter, not a measured delta",
        "invariant": "bookkeeping uses the caller-supplied amount rather than the actual balance delta",
        "sig": r"msg\.value\)|_amount\)|amountOf\w*\)|balanceOf\(\s*address\(this\)\)",
        "chainable_with": ["ABS-narrowed-write", "ABS-unguarded-call"],
    },
    {
        "id": "ABS-permissionless-write", "name": "state-writing function with no access control",
        "invariant": "a privileged mutation is reachable by anyone",
        "sig": r"function\s+\w+\s*\([^)]*\)\s+external(?:\s+payable)?\s*\{(?![^}]*onlyRole)(?![^}]*onlyOwner)(?![^}*=msg\.sender])",
        "chainable_with": ["ABS-unguarded-call", "ABS-one-shot-gate"],
    },
    {
        "id": "ABS-oracle-dep", "name": "oracle/price dependence without deviation/staleness guard",
        "invariant": "a price/value is read from an oracle that can be moved or is stale",
        "sig": r"latestRoundData|getReserves|slot0|getAmountOut|PriceOracle|_usd\(|ethUsd|getPooledEth|shareRate|convertSnToBalance|totalPooledEther",
        "chainable_with": ["ABS-missing-freshness", "ABS-boundary-math"],
    },
    {
        "id": "ABS-boundary-math", "name": "boundary math (cap/min/max/ceilDiv) at a reachable edge",
        "invariant": "a clamp/division/rounding operates at a boundary an input can reach",
        "sig": r"\bmin\(|\bmax\(|ceilDiv|roundUp|roundDown|\bCAP\b|\bMAX_\w+|/\s*\w+\s*;|%\s*\w+",
        "chainable_with": ["ABS-narrowed-write", "ABS-rounding-drain"],
    },
    {
        "id": "ABS-one-shot-gate", "name": "one-shot gate that becomes permanent or re-triggerable",
        "invariant": "a flag/gate is set once but a path needs it true after, or it can be re-set",
        "sig": r"already\w*|AlreadyApplied|AlreadyInit|initialized\s*=\s*true|_initialized|hasBeen\w*",
        "chainable_with": ["ABS-permissionless-write"],
    },
    {
        "id": "ABS-bitmap-collision", "name": "bit-packed claim/status with overlapping positions",
        "invariant": "bit positions for different kinds collide or shift out of range",
        "sig": r"\|=\s*\d|1\s*<<\s*\w|>>\s*\w|bitmap|claimed\w*\s*\[",
        "chainable_with": ["ABS-boundary-math"],
    },
    {
        "id": "ABS-cross-contract-order", "name": "cross-contract state written in an unsafe order",
        "invariant": "two contracts' state diverges because of call ordering",
        "sig": r"\.inject\(|\.allocate\(|onMintedShares|onBurnedShares|applySettlement|\.mint\(|\.burn\(|rebalanceExternal",
        "chainable_with": ["ABS-unguarded-call", "ABS-missing-freshness"],
    },
    {
        "id": "ABS-rounding-drain", "name": "floor division repeated to harvest truncation",
        "invariant": "integer division truncates in the attacker's favour across many small ops",
        "sig": r"/\s*\d+\s*;|/\s*\w+\s*;|divFloor|floor",
        "chainable_with": ["ABS-boundary-math"],
    },
    {
        "id": "ABS-reinit", "name": "uninitialized / re-initializable contract",
        "invariant": "initialize can run twice or an uninitialized proxy is pointable",
        "sig": r"function\s+initialize|initializer|reinitializer|_disableInitializers|upgradeTo",
        "chainable_with": ["ABS-permissionless-write"],
    },
]

_COMPILED = {c["id"]: re.compile(c["sig"], re.MULTILINE) for c in ABSTRACT_CLASSES}
_CLASS_BY_ID = {c["id"]: c for c in ABSTRACT_CLASSES}


def _iter_source(root: Path):
    for path in root.rglob("*"):
        if path.is_dir():
            continue
        if any(part in SKIP_DIRS or part.startswith("test") for part in path.relative_to(root).parts):
            continue
        if path.suffix not in EXTENSIONS:
            continue
        yield path


def scan_target(root: Path) -> dict:
    """Find every instance of every abstract class across the target."""
    instances = defaultdict(list)  # class_id -> [file:line snippets]
    by_file = defaultdict(set)     # file -> {class_ids}
    for path in _iter_source(root):
        try:
            text = path.read_text(errors="replace")
        except OSError:
            continue
        rel = str(path)
        for cid, rx in _COMPILED.items():
            hits = list(rx.finditer(text))
            if hits:
                # cap snippets per file per class
                for m in hits[:3]:
                    line_no = text.count("\n", 0, m.start()) + 1
                    instances[cid].append({"file": rel, "line": line_no,
                                           "snippet": m.group(0)[:60]})
                by_file[rel].add(cid)
    return {"instances": dict(instances), "by_file": {k: sorted(v) for k, v in by_file.items()}}


def cooccurrence_escalation(by_file: dict) -> list:
    """Two+ abstract classes meeting in one file = an escalation signal.

    Rank by (number of classes, whether any are in another class's chainable_with).
    """
    signals = []
    for f, classes in by_file.items():
        if len(classes) < 2:
            continue
        # count chainable pairs
        chain_pairs = []
        for a in classes:
            for b in classes:
                if a < b and b in _CLASS_BY_ID.get(a, {}).get("chainable_with", []):
                    chain_pairs.append((a, b))
        signals.append({
            "file": f, "classes": sorted(classes), "class_count": len(classes),
            "chainable_pairs": chain_pairs,
            "escalation": (f"{len(classes)} bug classes co-occur in {Path(f).name}"
                           + (f", including chainable pair {chain_pairs[0]}" if chain_pairs else "")),
        })
    signals.sort(key=lambda s: (-len(s["chainable_pairs"]), -s["class_count"]))
    return signals


def map_observations(engagement: Path) -> dict:
    """Map existing leads / blindspots / ledger claims to abstract classes."""
    mapping = {"leads": [], "blindspots": [], "ledger": []}
    # blindspot id -> abstract class (rough mapping)
    bs_to_class = {"BS-01": "ABS-narrowed-write", "BS-02": "ABS-cross-contract-order",
                   "BS-03": "ABS-missing-freshness", "BS-04": "ABS-one-shot-gate",
                   "BS-05": "ABS-permissionless-write", "BS-06": "ABS-bitmap-collision",
                   "BS-07": "ABS-narrowed-write", "BS-08": "ABS-boundary-math",
                   "BS-09": "ABS-oracle-dep", "BS-11": "ABS-boundary-math",
                   "BS-12": "ABS-missing-freshness", "BS-15": "ABS-permissionless-write",
                   "BS-16": "ABS-oracle-dep"}
    lp = engagement / "leads.json"
    if lp.is_file():
        try:
            for l in json.loads(lp.read_text()).get("leads", []):
                pat = l.get("pattern", "")
                cls = {"XR-REENTRANCY": "ABS-unguarded-call", "XR-ACCESS": "ABS-permissionless-write",
                       "XR-SATURATION": "ABS-narrowed-write", "XR-ORACLE": "ABS-oracle-dep",
                       "XR-TOKEN": "ABS-balance-from-param"}.get(pat, "ABS-boundary-math")
                mapping["leads"].append({"file": l.get("file"), "pattern": pat, "abstract_class": cls})
        except (json.JSONDecodeError, KeyError):
            pass
    bp = engagement / "blindspots" / "blindspots.json"
    if bp.is_file():
        try:
            for b in json.loads(bp.read_text()).get("blindspots", []):
                if b.get("state") == "INTERESTING" and b["id"] in bs_to_class:
                    mapping["blindspots"].append({"blindspot": b["id"], "abstract_class": bs_to_class[b["id"]]})
        except (json.JSONDecodeError, KeyError):
            pass
    return mapping


def main(argv=None):
    ap = argparse.ArgumentParser(prog="abstraction", description=__doc__)
    ap.add_argument("target")
    ap.add_argument("--engagement", default=None, help="engagement dir to map observations from")
    ap.add_argument("--json", default=None)
    args = ap.parse_args(argv)

    root = Path(args.target).expanduser().resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2

    scan = scan_target(root)
    escalation = cooccurrence_escalation(scan["by_file"])
    mapping = map_observations(Path(args.engagement)) if args.engagement else {}

    # summarize: instances per class
    summary = {cid: len(insts) for cid, insts in scan["instances"].items()}
    out = {
        "target": str(root),
        "abstract_classes": [{k: v for k, v in c.items()} for c in ABSTRACT_CLASSES],
        "instance_counts": summary,
        "cooccurrence_escalation": escalation[:20],
        "observation_mapping": mapping,
    }
    out_path = Path(args.json) if args.json else (
        Path(args.engagement) / "abstraction.json" if args.engagement else root / "abstraction.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, indent=2) + "\n")

    print(f"[abstraction] {len(ABSTRACT_CLASSES)} abstract bug classes")
    print(f"[abstraction] instances found: {sum(summary.values())} across "
          f"{len(scan['by_file'])} files")
    top = sorted(summary.items(), key=lambda kv: -kv[1])[:6]
    for cid, n in top:
        print(f"  {cid:<28} {n} instances")
    print(f"\n[abstraction] {len(escalation)} files with 2+ co-occurring classes "
          f"(escalation signals). Top:")
    for s in escalation[:5]:
        print(f"  {s['class_count']} classes in {Path(s['file']).name}: {', '.join(s['classes'])}")
        if s["chainable_pairs"]:
            print(f"     chainable: {s['chainable_pairs'][0]}")
    print(f"\n[abstraction] wrote {out_path}")
    print("[abstraction] co-occurrence supplements _escalate: a confirmed instance of a "
          "class lights up every file instantiating it, and class pairs flag heat before "
          "confirmation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())