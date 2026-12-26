#!/usr/bin/env python3
"""Record what a binary reports for each R6 fixture.

Used to write `expected.json` from measured output rather than from a guess,
and re-runnable by a reviewer to check the recorded `currently` values.

Usage: python eval/recall/fixtures/r6/measure.py <binary> [--gated]
Prints JSON: {fixture: {"rules": [...], "rg08": bool, "skipped": n, "tests": n}}
"""
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]

FIXTURES = [
    "sib-alone.ts",
    "sib-after-passing-sibling.ts",
    "b1-03-checked-add.ts",
    "b1-03-summary.ts",
    "b1-05-closing-authority.ts",
    "b1-05-summary.ts",
    "b1-woofi-swap.ts",
]


def measure(binary: str, name: str) -> dict:
    path = HERE / name
    proc = subprocess.run(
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
        ],
        capture_output=True,
        cwd=ROOT,
    )
    if not proc.stdout.strip():
        return {"error": proc.stderr.decode("utf-8", "replace")[:400]}
    rep = json.loads(proc.stdout)
    rules = sorted({f["rule"] for f in rep["findings"]})
    summary = rep["summary"]
    return {
        "rules": rules,
        "rg08": "RG08" in rules,
        "tests": summary["tests"],
        "skipped": summary.get("skipped", 0),
    }


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    binary = sys.argv[1]
    out = {name: measure(binary, name) for name in FIXTURES}
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
