#!/usr/bin/env python3
"""Count realism-gate findings over the 708 .rs/.ts files of solana-poc-v6.

Reproduces the R4 corpus figure (319 findings on the frozen 1.5.7 binary) with
the binary under test, so A1 can show the skipped-test notes change no finding.

Usage: python eval/corpus-count-708.py <binary>
"""
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CORPUS = ROOT / ".corpus" / "solana-poc-v6"


def excluded(parts):
    return any(
        p in ("node_modules", "target") or p.startswith("_legacy") or "disabled" in p.lower()
        for p in parts
    )


def files():
    out = []
    for p in CORPUS.rglob("*"):
        if not p.is_file() or p.suffix not in (".rs", ".ts"):
            continue
        if p.name.endswith(".d.ts"):
            continue
        if excluded(p.relative_to(CORPUS).parts):
            continue
        if p.stat().st_size > 200_000:
            continue
        out.append(p)
    return sorted(out)


def main():
    binary = sys.argv[1]
    per_rule = {}
    total = 0
    skipped = 0
    fs = files()
    for f in fs:
        out = subprocess.run(
            [binary, "check", str(f.relative_to(ROOT)), "--no-declaration",
             "--no-config", "--format", "json", "--fail-on", "never"],
            capture_output=True, cwd=ROOT,
        )
        if not out.stdout.strip():
            continue
        rep = json.loads(out.stdout)
        total += len(rep["findings"])
        skipped += rep["summary"].get("skipped", 0)
        for finding in rep["findings"]:
            per_rule[finding["rule"]] = per_rule.get(finding["rule"], 0) + 1
    print(f"files={len(fs)} findings={total} skipped={skipped}")
    print("per rule:", dict(sorted(per_rule.items())))


if __name__ == "__main__":
    main()
