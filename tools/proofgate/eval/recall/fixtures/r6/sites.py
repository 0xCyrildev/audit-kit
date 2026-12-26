#!/usr/bin/env python3
"""Print the RG08 findings and test/skip counts for the corpus files named by
the R5 B1 diagnosis. Used to check a fixture mirrors its corpus site.

Usage: python eval/recall/fixtures/r6/sites.py <binary>
"""
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[3]

SITES = {
    "03-arithmetic-overflow": ".corpus/solana-poc-v6/solana-security-patterns/"
    "examples/03-arithmetic-overflow/tests/secure.ts",
    "05-account-closure": ".corpus/solana-poc-v6/solana-security-patterns/"
    "examples/05-account-closure/tests/secure.ts",
    "woofi-1_woofi_swap": ".corpus/solana-poc-v6/woofi-code/WOOFi_Solana/"
    "tests/1_woofi_swap.ts",
}


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    binary = sys.argv[1]
    for label, rel in SITES.items():
        p = ROOT / rel
        if not p.exists():
            print(f"{label}: corpus file absent ({rel})")
            continue
        proc = subprocess.run(
            [binary, "check", rel, "--no-declaration", "--no-config",
             "--format", "json", "--fail-on", "never"],
            capture_output=True, cwd=ROOT,
        )
        if not proc.stdout.strip():
            print(f"{label}: no report ({proc.stderr.decode('utf-8','replace')[:200]})")
            continue
        rep = json.loads(proc.stdout)
        s = rep["summary"]
        print(f"{label}: tests={s['tests']} skipped={s.get('skipped')} "
              f"findings={len(rep['findings'])}")
        for f in rep["findings"]:
            if f["rule"] == "RG08":
                print(f"   RG08 line {f['line']} {f.get('tests')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
