#!/usr/bin/env python3
"""blindspot_detector - hunt AI & developer blindspots in a target tree.

Reads the knowledge base (knowledge/blindspot-patterns.md) and greps the target
for the code shapes that static analyzers and the original developers miss.
Emits falsifiable hypotheses (NO_SIGNAL by default) that the lead agent must
convert into PoCs under /tmp/opencode before anything is reported.

Usage:
    python3 bin/blindspot_detector.py <target-dir> [--out <dir>]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SKIP_DIRS = {
    ".git", "node_modules", "target", "out", "cache", "lib", "vendor", "dist",
    "build", ".venv", "venv", "__pycache__", ".next", "artifacts", "broadcast",
    "coverage", ".idea", ".vscode", ".solidity-auditor",
}
EXTENSIONS = {".sol", ".rs", ".move", ".py", ".js", ".ts", ".go"}

# Each blindspot: id, title, what to grep for, the boundary question to answer.
BLINDSPOTS = [
    {
        "id": "BS-01",
        "title": "Silent saturation / truncation at the boundary",
        "grep": [r"uint128\(", r"uint96\(", r"uint168\(", r"uint160\(",
                 r"\bmin\(", r"\bmax\(", r"uint256\(.*\)\s*[-+*/]"],
        "question": "Can a realistic input reach the downcast/saturation "
                    "boundary? Does the dropped remainder break the invariant "
                    "in the *other* direction (owed under-credited while "
                    "paidOut still counts)?",
    },
    {
        "id": "BS-02",
        "title": "Cross-contract state ordering",
        "grep": [r"PayoutLib\.", r"\.inject\(", r"\.allocate\(",
                 r"\.applySettlement\(", r"\.reserved\s*="],
        "question": "Is there a window where one contract's state reflects an "
                    "action the other hasn't applied yet? Can a caller force "
                    "the ordering (frontrun between the two calls)?",
    },
    {
        "id": "BS-03",
        "title": "Lazy-update machinery with a stale cursor",
        "grep": [r"tG\b", r"tI\b", r"_syncGlobal", r"_syncOption",
                 r"_gAt\(", r"_tAt\("],
        "question": "Can t == tG while the accumulator is empty, then a "
                    "buy-in syncs G with a stale tG? Does _gAt divide by zero "
                    "when totalPrincipal == 0?",
    },
    {
        "id": "BS-04",
        "title": "One-shot gates that become permanent",
        "grep": [r"AlreadyApplied", r"applied\s*=\s*true", r"reserved\s*=\s*0",
                 r"AlreadyFinalized", r"fin\s*=\s*true"],
        "question": "Does any path need the flag to be true *after* it's "
                    "cleared? Can applySettlement / finalizeOption be called "
                    "twice, or fail midway and brick the market?",
    },
    {
        "id": "BS-05",
        "title": "Permissionless functions with refillable budgets",
        "grep": [r"classifyBallots", r"maxClassify", r"function classify\(",
                 r"function commitMany\("],
        "question": "Can a permissionless function be called repeatedly to "
                    "exhaust a budget, starve a queue, or force a revert that "
                    "blocks a dependent path?",
    },
    {
        "id": "BS-06",
        "title": "Bitmap / bit-packed claim status collisions",
        "grep": [r"claimed\s*\[\s*\w+\s*\]\s*\[\s*\w+\s*\]\s*\|\=\s*\d+",
                 r"refClaimed\s*\[\s*\w+\s*\]\s*\[\s*\w+\s*\]\s*\|\=\s*\(1\s*<<\s*it\.a",
                 r"it\.a\s*>?=\s*254", r"1\s*<<\s*it\.a"],
        "question": "Are bit positions disjoint across claim kinds? Can "
                    "it.a >= 256 shift out of range? Can position-claim bit 0 "
                    "collide with pid-0 refund bits?",
    },
    {
        "id": "BS-07",
        "title": "Width casts that fit 'in practice' but not at the boundary",
        "grep": [r"CAP\s*=", r"2\^124", r"unreachable in practice",
                 r"uint256\(o\.W\)\s*\*\s*_tNow", r"elapsed\s*\*\s*1e36",
                 r"uint160\(", r"uint168\("],
        "question": "Compute the exact maximum of each packed field at CAP. "
                    "Does o.W * tv overflow uint128 before the cast? Does the "
                    "largest elapsed * 1e36 fit uint160?",
    },
    {
        "id": "BS-08",
        "title": "Empty-collection edge dividing by zero",
        "grep": [r"if\s*\(b\s*==\s*0\)", r"if\s*\(d\s*==\s*0\)",
                 r"M\s*-\s*h\b", r"totalPrincipal\s*==\s*0",
                 r"M - x\.h", r"x\.M - x\.W"],
        "question": "Can h == M while b != 0 (divide by M-h == 0)? Can "
                    "totalPrincipal == 0 at sync (d == 0)? Is the empty case "
                    "actually unreachable, or just untested?",
    },
    {
        "id": "BS-09",
        "title": "Oracle-down does not revert but settlement assumes reservation",
        "grep": [r"_usd\(", r"ethUsdValue", r"reserved\s*=\s*0",
                 r"mintSum\s*>\s*r", r"mint\s*=\s*reserved\s*-\s*wBucket",
                 r"wBucket\s*>\s*reserved"],
        "question": "If every buy-in had got == 0 (oracle down), is mint == 0 "
                    "and does settlement still succeed? Does wBucket > "
                    "reserved panic?",
    },
    {
        "id": "BS-10",
        "title": "One-key-per-period 'structurally unreachable' window",
        "grep": [r"nBallots\s*==\s*0", r"first\s*=\s*b\.state\s*==\s*0",
                 r"minPendingR", r"_scanStart", r"KeyWindowTooNarrow",
                 r"keyTail"],
        "question": "Can the same (voter, mid) re-enter state 0? Can nBallots "
                    "exceed the bucket array? Does minPendingR interact with "
                    "_scanStart to skip a matured key permanently?",
    },
    {
        "id": "BS-11",
        "title": "Fuzz budget too small for the boundary",
        "grep": [r"runs\s*=\s*24", r"depth\s*=\s*60", r"fail_on_revert\s*=\s*false",
                 r"\[profile\.[^\]]*invariant]"],
        "question": "Does the invariant need a longer chain than runs=24/"
        "depth=60 reaches? Re-run with depth >= 200 — does "
        "Σ owed + paidOut <= injected break?",
    },
    {
        "id": "BS-12",
        "title": "View vs write-path math disagreement",
        "grep": [r"quoteBuyIn", r"settleInputs", r"claimInputs", r"previewClaim",
                 r"snap\s*=\s*_snapAt", r"wWeight\s*="],
        "question": "Differential-test view vs write on the same state — do "
                    "they ever disagree? Is previewClaim identical to claim?",
    },
    {
        "id": "BS-13",
        "title": "Known-issues exclusion roadmap not cross-checked",
        "grep": [r"known-issues", r"§5\.", r"rounding", r"CAPACITY",
                 r"report-before-108h"],
        "question": "Take each known-issue: does combining it with an in-scope "
                    "path create a boundary violation the doc didn't consider "
                    "(rounding dust + CAPACITY panic + fee split)?",
    },
    {
        "id": "BS-14",
        "title": "Unreachable-by-construction claims never proven on bytecode",
        "grep": [r"not checked", r"safe direction", r"structurally unreachable",
                 r"U0\b", r"periodAgg", r"ORIGIN\s*\(\s*\)"],
        "question": "Verify cross-contract key consistency on-chain (U0 on "
                    "Voting/Ledger/Fund must match). Re-derive every 'safe "
                    "direction' claim against storage layout, not comments.",
    },
    {
        "id": "BS-15",
        "title": "ecrecover / classical-signature assumption (PQ-migration bypass)",
        "grep": [r"ecrecover\s*\(", r"PRECOMPILE.*\b0x01\b", r"0x01\b.*ecrecover",
                 r"secp256k1", r"onlyOwner.*sig", r"signature.*verify"],
        "question": "Contracts calling ecrecover (or reimplementing secp256k1) "
                    "silently assume classical signatures forever. When PQ "
                    "account abstraction lands (EIP-8141 frame transactions), "
                    "any contract path authenticating via legacy ECDSA becomes a "
                    "bypass around a migrated account. EF: retiring a legacy key "
                    "must close BOTH transaction-level AND contract-level paths. "
                    "Audit every signature-based access-control path (ownership, "
                    "roles, permits, session keys) in protocols whose accounts "
                    "may migrate.",
    },
    {
        "id": "BS-16",
        "title": "BN254 / pairing-curve dependence (classical curve break)",
        "grep": [r"BN254", r"bn254", r"bn128", r"pairing", r"Groth16",
                 r"verifyingKey", r"GROTH16_VERIFIER", r"Tornado", r"PrivacyPool"],
        "question": "EF warning 6 Dec 2026: BN254 'should be treated as insecure, "
                    "including against classical, non-quantum attackers.' Any "
                    "SNARK/zk system, mixer, or privacy protocol on BN254 is an "
                    "immediate target class. Check: (a) which proof system "
                    "verifies on-chain and on which curve; (b) whether a "
                    "hash-based wrapper actually provides ZK or just succinctness "
                    "(SP1's Groth16-wrap pattern); (c) whether the BN254 scalar "
                    "field is baked into circuits via Poseidon/Baby Jubjub/"
                    "Grumpkin — migrating the proof system without the field is "
                    "half a fix.",
    },
]

# Structural blindspots: function-scoped checks that need ORDERING or context,
# which line-greps cannot see. Derived from the root-cause classes in knowledge/
# (DeFiHackLabs + audit-findings) - never from a single target's identifiers -
# so they generalize. Each is a falsifiable question, not a verdict.
STRUCTURAL = [
    {
        "id": "BS-17",
        "title": "External value call before state effect (CEI violation)",
        "kind": "cei",
        "question": "The function reads a balance/slot, sends value, then "
                    "writes that slot. Can the receiver re-enter between the "
                    "send and the write and double-spend the same balance?",
    },
    {
        "id": "BS-18",
        "title": "tx.origin used for authorization",
        "kind": "txorigin",
        "question": "Does any path authenticate with tx.origin? Can a "
                    "phishing contract the owner legitimately interacts with "
                    "act as the owner here?",
    },
    {
        "id": "BS-19",
        "title": "Oracle round data read without staleness/validity check",
        "kind": "oracle",
        "question": "Is updatedAt/answeredInRound/staleness checked before "
                    "this price settles value? What happens on a frozen or "
                    "incomplete round?",
    },
    {
        "id": "BS-20",
        "title": "block.timestamp used as an outcome or entropy source",
        "kind": "timestamp",
        "question": "Can the outcome be ground (block.timestamp % n) or "
                    "influenced by the producer? Is the result predictable "
                    "before the transaction lands?",
    },
    {
        "id": "BS-21",
        "title": "First-deposit zero-branch share mint without a floor",
        "kind": "inflation",
        "question": "On totalSupply == 0 the mint is 1:1 with no minimum - "
                    "can a 1-wei donation inflate share price so the next "
                    "deposit rounds down to zero shares?",
    },
    {
        "id": "BS-22",
        "title": "delegatecall to a non-immutable target",
        "kind": "delegatecall",
        "question": "Is the delegatecall target pinned to an audited "
                    "implementation? What storage can a caller-controlled "
                    "target overwrite in this contract's layout?",
    },
]


def _iter_files(root: Path):
    for path in root.rglob("*"):
        if path.is_dir():
            continue
        if set(path.relative_to(root).parts) & SKIP_DIRS:
            continue
        if path.suffix not in EXTENSIONS:
            continue
        yield path


def _functions(text: str):
    """Yield (name, body, first_line) for each function definition."""
    for m in re.finditer(r"function\s+(\w+)\s*\([^)]*\)[^{;]*\{", text):
        start = m.end() - 1          # the opening brace
        depth, i = 0, start
        while i < len(text):
            if text[i] == "{":
                depth += 1
            elif text[i] == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        yield m.group(1), text[start:i + 1], text.count("\n", 0, m.start()) + 1


def _strip_comments(text: str) -> str:
    """Blank out comments (preserving line numbers) — structural checks must
    read code, not prose like '// no updatedAt check'."""
    text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)),
                  text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def _structural_hit(kind: str, fname: str, body: str, line0: int) -> list:
    """Return [(line, snippet, note)] for one structural check on one function."""
    out = []
    lines = body.splitlines()

    if kind == "cei":
        call_i = next((i for i, l in enumerate(lines)
                       if re.search(r"\.call\{value|\.transfer\(|\.send\(", l)), None)
        if call_i is not None:
            # only flag when the SAME slot read before the call is written after it
            before = set(re.findall(r"\w+\s*\[[^\]]*\]", "\n".join(lines[:call_i])))
            for j in range(call_i + 1, len(lines)):
                m = re.search(r"(\w+\s*\[[^\]]*\])\s*=", lines[j])
                if m and m.group(1) in before:
                    out.append((line0 + j, lines[j].strip(),
                                f"{fname}: state write AFTER value call"))
                    break

    elif kind == "txorigin":
        for i, l in enumerate(lines):
            if re.search(r"\btx\.origin\b", l):
                out.append((line0 + i, l.strip(), f"{fname}: tx.origin auth"))
                break

    elif kind == "oracle":
        if re.search(r"latestRoundData|getRoundData", body) and not re.search(
                r"updatedAt|answeredInRound|stale|roundId", body, re.I):
            i = next(i for i, l in enumerate(lines)
                     if re.search(r"latestRoundData|getRoundData", l))
            out.append((line0 + i, lines[i].strip(),
                        f"{fname}: oracle read without staleness check"))

    elif kind == "timestamp":
        m = re.search(r"block\.timestamp\s*[%*]|encodePacked\([^)]*block\.timestamp",
                      body)
        if m:
            i = body[:m.start()].count("\n")
            out.append((line0 + i, lines[i].strip() if i < len(lines) else "",
                        f"{fname}: block.timestamp as outcome/entropy"))

    elif kind == "inflation":
        if re.search(r"(totalShares|totalSupply|_totalSupply)\s*==\s*0", body) \
                and not re.search(r"require\([^)]*(DEAD|dead|dust|\bmin\b|MINS|"
                                  r"MIN_|minted\s*>\s*0)", body, re.I):
            i = next(i for i, l in enumerate(lines)
                     if re.search(r"(totalShares|totalSupply|_totalSupply)\s*==\s*0", l))
            out.append((line0 + i, lines[i].strip(),
                        f"{fname}: zero-branch mint without share floor"))

    elif kind == "delegatecall":
        if re.search(r"\.delegatecall\(", body) and not re.search(
                r"require\([^)]*(impl|implementation|whitelist|allowed|trusted)",
                body, re.I):
            i = next(i for i, l in enumerate(lines) if ".delegatecall(" in l)
            out.append((line0 + i, lines[i].strip(),
                        f"{fname}: delegatecall to non-pinned target"))

    return out


def _scan_file(path: Path):
    """Return list of (line_no, line_text, pattern) hits."""
    hits = []
    try:
        text = path.read_text(errors="replace")
    except OSError:
        return hits
    for i, line in enumerate(text.splitlines(), 1):
        for pat in _COMPILED:
            if _COMPILED[pat].search(line):
                hits.append((i, line.strip(), pat))
    return hits


# compile all grep patterns once
_COMPILED = {p: re.compile(p) for bs in BLINDSPOTS for p in bs["grep"]}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="blindspot_detector", description=__doc__)
    ap.add_argument("target")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)

    root = Path(args.target).expanduser().resolve()
    if not root.is_dir():
        print(f"not a directory: {root}", file=sys.stderr)
        return 2

    out = Path(args.out).expanduser().resolve() if args.out else None
    if out:
        out.mkdir(parents=True, exist_ok=True)

    results = {"target": str(root), "blindspots": []}
    total_hits = 0
    for bs in BLINDSPOTS:
        file_hits = {}
        for path in _iter_files(root):
            hits = _scan_file(path)
            if hits:
                file_hits[str(path)] = hits[:8]  # cap per file
                total_hits += len(hits)
        entry = {
            "id": bs["id"],
            "title": bs["title"],
            "question": bs["question"],
            "hits": file_hits,
            "state": "INTERESTING" if file_hits else "NO_SIGNAL",
            "note": "grepped code shape only; must be falsified with a PoC "
                    "under /tmp/opencode before anything is reported.",
        }
        results["blindspots"].append(entry)

    # structural (function-scoped) checks: ordering + context a line-grep misses
    struct_hits = {bs["id"]: {} for bs in STRUCTURAL}
    for path in _iter_files(root):
        try:
            text = path.read_text(errors="replace")
        except OSError:
            continue
        for fname, body, line0 in _functions(_strip_comments(text)):
            for bs in STRUCTURAL:
                for h in _structural_hit(bs["kind"], fname, body, line0):
                    struct_hits[bs["id"]].setdefault(str(path), []).append(h)
                    total_hits += 1
    for bs in STRUCTURAL:
        file_hits = {f: hs[:8] for f, hs in struct_hits[bs["id"]].items()}
        results["blindspots"].append({
            "id": bs["id"],
            "title": bs["title"],
            "question": bs["question"],
            "hits": file_hits,
            "state": "INTERESTING" if file_hits else "NO_SIGNAL",
            "note": "structural code shape (function-scoped); must be "
                    "falsified with a PoC under /tmp/opencode before "
                    "anything is reported.",
        })

    results["summary"] = {
        "blindspots_checked": len(results["blindspots"]),
        "blindspots_with_code_shape": sum(
            1 for b in results["blindspots"] if b["state"] == "INTERESTING"),
        "total_grep_hits": total_hits,
    }

    print(json.dumps(results, indent=2))
    if out:
        (out / "blindspots.json").write_text(json.dumps(results, indent=2) + "\n")
        print(f"written {out / 'blindspots.json'}", file=sys.stderr)
    # human-readable lines go to stderr: stdout is the machine-readable JSON
    print(f"\n{results['summary']['blindspots_with_code_shape']}/"
          f"{results['summary']['blindspots_checked']} blindspots have a code "
          f"shape in the target ({total_hits} grep hits).", file=sys.stderr)
    print("None of these are findings: each needs a PoC under /tmp/opencode.",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
