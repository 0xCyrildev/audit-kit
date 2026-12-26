#!/usr/bin/env python3
"""Mutation recall measured with `realism-gate mutate` (plan Workstream 2).

For every eligible source, `mutate` produces a valid mutant: it parses and the
defect is present as the rule defines it, checked structurally and independently
of the rule's verdict. This script then runs a (frozen) binary on each mutant
and counts the ones where the target rule fires. Validity never depends on the
measured binary, so the number is not the generator measuring itself.

Usage:
  run.py --binary BIN --out results.json --md results.md [--split tuning|held-out|all]
  run.py --binary BIN --out results.json --md results.md --check
  run.py ... --sample sample.jsonl     # gate: every miss needs a verdict

`--check` regenerates both files and fails on any difference.

R4 amendment (see `AMENDMENT-R4-2026-12-02.md`): every miss is recorded in the
results with its source, test and line; the corpus filter drops any path
component that starts with `_legacy` or contains `disabled`; and with
`--sample` a number is reported only when every miss has a verdict in the
hand-read sample (exit status 3 otherwise).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SEED = "rg-recall-mutate-2026-12-02"
TUNE_MAX = 49
RULES = ("RG08", "RG09", "RG10", "RG11")
LANGS = ("solidity", "rust", "typescript")
SUFFIX = {"solidity": (".sol",), "rust": (".rs",), "typescript": (".ts",)}


def corpus_dirs(lang: str) -> list[Path]:
    if lang == "solidity":
        bases = [".corpus/defihacklabs/src/test", ".corpus/defivulnlabs/src/test"]
    else:
        bases = [".corpus/solana-poc-v6"]
    out = []
    for base in bases:
        d = ROOT / base
        if d.is_dir():
            out.append(d)
    return out


def excluded(parts: tuple[str, ...]) -> bool:
    """Whether a path (relative to its corpus root) is not a PoC source.

    R4: a component that starts with `_legacy` or contains `disabled` marks
    retired or switched-off tests (`_legacy_v12_disabled/`), not PoCs. The
    first version of this filter compared `_legacy` as an exact name.
    """
    return any(
        part in ("node_modules", "target")
        or part.startswith("_legacy")
        or "disabled" in part.lower()
        for part in parts
    )


def sources(lang: str) -> list[tuple[str, Path]]:
    out: list[tuple[str, Path]] = []
    for d in corpus_dirs(lang):
        for suffix in SUFFIX[lang]:
            for p in d.rglob(f"*{suffix}"):
                if (
                    excluded(p.relative_to(d).parts)
                    or p.name.endswith(".d.ts")
                    or p.stat().st_size > 200_000
                ):
                    continue
                out.append((p.relative_to(ROOT).as_posix(), p))
    out.sort()
    return out


def split_of(source_id: str) -> str:
    h = int(hashlib.sha256(f"{SEED}|{source_id}".encode()).hexdigest()[:8], 16) % 100
    return "tuning" if h <= TUNE_MAX else "held-out"


def run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, cwd=ROOT)


def mutants(binary: str, path: Path, rule: str, no_gate: bool = False) -> list[dict]:
    args = [binary, "mutate", str(path), "--rule", rule]
    if no_gate:
        args.append("--no-gate")
    try:
        out = subprocess.run(
            args,
            capture_output=True,
            cwd=ROOT,
            timeout=120,
        )
    except subprocess.TimeoutExpired:
        # A silent empty list here dropped a file's mutants under load and made
        # `--check` flaky (`tests_not_read` 4 vs 2). A timeout is an error, not
        # "no mutants".
        raise SystemExit(f"mutate timed out: {path} {rule}")
    if out.returncode != 0:
        return []
    try:
        return json.loads(out.stdout).get("mutants", [])
    except json.JSONDecodeError:
        return []


_REPORT_CACHE: dict[tuple[str, str], dict] = {}


def check(binary: str, path: Path) -> dict:
    key = (binary, str(path))
    if key in _REPORT_CACHE:
        return _REPORT_CACHE[key]
    out = run(
        [
            binary,
            "check",
            str(path),
            "--no-declaration",
            "--no-config",
            "--format",
            "json",
            "--fail-on",
            "never",
        ]
    )
    try:
        report = json.loads(out.stdout)
    except json.JSONDecodeError:
        report = {"findings": [], "parse_errors": [out.stderr.decode(errors="replace")[:200]]}
    _REPORT_CACHE[key] = report
    return report


def wilson(k: int, n: int) -> list[float] | None:
    if n == 0:
        return None
    z = 1.959964
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [max(0.0, centre - half), min(1.0, centre + half)]


def write_exact(path: Path, text: str) -> None:
    """Write `text` byte for byte. `Path.write_text` translates `\\n` to
    `\\r\\n` on Windows, which turns a CRLF source into `\\r\\r\\n` and made
    the same mutant behave differently on Windows and Linux (R4 finding)."""
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as fh:
        fh.write(text)


def read_exact(path: Path) -> str:
    with open(path, encoding="utf-8", errors="surrogateescape", newline="") as fh:
        return fh.read()


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()


def measure(
    generator: str, binary: str, split: str, tmp: Path, max_files: int,
    no_gate: bool = False,
) -> dict:
    cells: dict[str, dict[str, dict]] = {}
    misses: list[dict] = []
    counts = {}
    for lang in LANGS:
        found = sources(lang)
        counts[lang] = {"eligible_sources": len(found), "scanned": min(len(found), max_files)}
    for rule in RULES:
        for lang in LANGS:
            detected = valid = gated_valid = gated_detected = 0
            scope: dict[str, int] = {}
            for source_id, path in sources(lang)[:max_files]:
                if split != "all" and split_of(source_id) != split:
                    continue
                for i, mutant in enumerate(mutants(generator, path, rule, no_gate)):
                    if mutant.get("operator") == "scope":
                        # A test the tool does not read: never edited, counted
                        # so the denominator's boundary is visible. Only under
                        # the gate; --no-gate edits these tests instead.
                        reason = mutant.get("reason") or ""
                        scope[reason] = scope.get(reason, 0) + 1
                        continue
                    if not mutant.get("valid") or not mutant.get("source"):
                        continue
                    gated = bool(mutant.get("gated"))
                    valid += 1
                    if gated:
                        gated_valid += 1
                    out = tmp / f"{rule}-{lang}-{valid}-{i}{path.suffix}"
                    write_exact(out, mutant["source"])
                    report = check(binary, out)
                    fired = any(f.get("rule") == rule for f in report.get("findings", []))
                    if fired:
                        detected += 1
                        if gated:
                            gated_detected += 1
                    else:
                        miss = {
                            "rule": rule,
                            "language": lang,
                            "source": source_id,
                            "split": split_of(source_id),
                            "test": mutant.get("test", ""),
                            "line": mutant.get("line", 0),
                            "mutant_sha256": sha(mutant["source"]),
                        }
                        if gated:
                            miss["gated"] = True
                            miss["gate_reason"] = mutant.get("gate_reason", "")
                        misses.append(miss)
            cell = {
                "detected": detected,
                "valid": valid,
                "interval": wilson(detected, valid) if valid >= 10 else None,
                "tests_not_read": dict(sorted(scope.items())),
            }
            # Only an ungated run reports the gated subset, so the committed
            # gated results stay byte-identical under --check.
            if no_gate:
                cell["gated_valid"] = gated_valid
                cell["gated_detected"] = gated_detected
            cells.setdefault(rule, {})[lang] = cell
            print(f"{rule} {lang}: {detected}/{valid}", file=sys.stderr)
    result = {
        "seed": SEED,
        "split": split,
        "sources": counts,
        "cells": cells,
        "misses": misses,
    }
    if no_gate:
        result["no_gate"] = True
    return result


def unverified(misses: list[dict], sample: Path) -> list[dict]:
    """Misses with no verdict in the hand-read sample."""
    verdicts = set()
    for line in sample.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("verdict"):
            verdicts.add((row["rule"], row["source"], row["mutant_sha256"]))
    return [
        m for m in misses if (m["rule"], m["source"], m["mutant_sha256"]) not in verdicts
    ]


def markdown(result: dict) -> str:
    lines = [
        "# Mutation recall (structural mutants)",
        "",
        f"Seed `{result['seed']}`; split **{result['split']}**. Detection / valid; "
        "Wilson 95% where n >= 10, otherwise counts.",
        "",
        "| Rule | Language | Detected / valid | 95% interval |",
        "|---|---|---:|---|",
    ]
    for rule in RULES:
        for lang in LANGS:
            cell = result["cells"].get(rule, {}).get(lang)
            if not cell:
                continue
            interval = cell["interval"]
            shown = (
                f"[{interval[0]:.3f}, {interval[1]:.3f}]"
                if interval
                else f"count ({cell['valid']} < 10)"
            )
            lines.append(
                f"| {rule} | {lang} | {cell['detected']}/{cell['valid']} | {shown} |"
            )
    sources = result.get("sources")
    if sources:
        lines += ["", "Sources (after the R4 corpus filter): " + ", ".join(
            f"{lang} {c['scanned']} scanned of {c['eligible_sources']} eligible"
            for lang, c in sources.items()
        ) + "."]
    not_read: dict[str, int] = {}
    for rule in RULES:
        for lang in LANGS:
            cell = result["cells"].get(rule, {}).get(lang) or {}
            if rule == "RG09":
                for reason, n in (cell.get("tests_not_read") or {}).items():
                    not_read[f"{lang}: {reason}"] = n
    if not_read:
        lines += ["", "Tests the tool does not read (never edited; RG09 scan, counted once per source scanned):"]
        lines += [f"- {k}: {v}" for k, v in sorted(not_read.items())]
    misses = result.get("misses")
    if misses is not None:
        lines += ["", f"Misses recorded: {len(misses)}."]
        for m in misses:
            tag = ""
            if m.get("gated"):
                tag = f" [gated: {m.get('gate_reason', '')}]"
            lines.append(
                f"- {m['rule']} {m['language']} `{m['source']}` ({m['split']}) "
                f"test `{m['test']}` line {m['line']}{tag}"
            )
    if result.get("no_gate"):
        lines += [
            "",
            "Ungated run (`mutate --no-gate`): the generator also edits tests the "
            "rules do not read, and labels each such mutant `gated: true`. The "
            "denominator is therefore larger than the gated table's; a gated miss "
            "carries the gate's reason after its line.",
        ]
    lines += [
        "",
        "Reproduce with `python eval/recall/run.py --binary <binary> --out ... --md ...`.",
        "The generator is `realism-gate mutate`; validity is structural and does",
        "not consult the rule's verdict. The measured binary is the one passed in.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", required=True)
    ap.add_argument("--generator", help="the build with `mutate` (default: --binary)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--md", required=True)
    ap.add_argument("--split", choices=("tuning", "held-out", "all"), default="all")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--max-files", type=int, default=150)
    ap.add_argument("--sample", help="hand-read sample; every miss needs a verdict in it")
    ap.add_argument(
        "--no-gate",
        action="store_true",
        help="generator edits tests the rules do not read too (`mutate --no-gate`); "
        "writes the ungated table (results-r4-ungated.*)",
    )
    args = ap.parse_args()

    import tempfile

    with tempfile.TemporaryDirectory(dir=ROOT / "eval" / "recall") as tmp:
        result = measure(
            args.generator or args.binary,
            args.binary,
            args.split,
            Path(tmp),
            args.max_files,
            no_gate=args.no_gate,
        )
    out = json.dumps(result, indent=2, sort_keys=True) + "\n"
    md = markdown(result)
    if args.sample:
        missing = unverified(result["misses"], Path(args.sample))
        if missing:
            for m in missing:
                print(
                    f"no verdict for miss: {m['rule']} {m['source']} line {m['line']}",
                    file=sys.stderr,
                )
            print(
                f"{len(missing)} miss(es) have no verdict: the numbers are not reportable",
                file=sys.stderr,
            )
            return 3
    if args.check:
        ok = True
        for path, want in ((Path(args.out), out), (Path(args.md), md)):
            if not path.exists() or read_exact(path) != want:
                print(f"stale: {path}", file=sys.stderr)
                ok = False
        return 0 if ok else 1
    write_exact(Path(args.out), out)
    write_exact(Path(args.md), md)
    print(f"wrote {args.out} and {args.md}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
