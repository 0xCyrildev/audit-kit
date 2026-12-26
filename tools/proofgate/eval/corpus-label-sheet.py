#!/usr/bin/env python3
"""Build a blind B3 label sheet from eval/corpus-delta.py output: for each added
or removed finding, print the test source excerpt, the rule id and the rule's
one-line claim, but NO verdict. A second step labels, a third joins.

Usage: python eval/corpus-label-sheet.py <delta.json> <sheet.md>
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CLAIMS = {
    "RG02": "a privileged key is a signer of an exploit transaction",
    "RG03": "the exploit is signed only by the deployer",
    "RG08": "the test asserts nothing (it prints values but does not check them)",
    "RG09": "an assertion cannot fail (both sides are the same or constant)",
    "RG10": "a gain is asserted with no before-value",
    "RG11": "accounts are read from a live RPC endpoint",
    "RG01": "the attacker is made a role (admin/authority)",
    "RG04": "the test writes protocol state itself",
    "RG06": "the test sets a program account's balance",
}


def test_body(text, line, before=6, after=30):
    lines = text.splitlines()
    start = max(0, line - before)
    end = min(len(lines), line + after)
    return "\n".join(f"{i+1:5}: {lines[i]}" for i in range(start, end))


def main():
    delta = json.load(open(sys.argv[1]))
    out = ["# B3 blind label sheet (verdict withheld)\n"]
    idx = 0
    for kind in ("added", "removed"):
        out.append(f"\n## {kind}\n")
        for f in delta[kind]:
            idx += 1
            src = (ROOT / f["file"]).read_text(encoding="utf-8", errors="replace")
            out.append(f"\n### {idx}. [{kind}] {f['rule']} — {f['file']}:{f['line']}")
            out.append(f"Test: `{f['test']}`")
            out.append(f"Rule's one-line claim: {CLAIMS.get(f['rule'], '?')}\n")
            out.append("```\n" + test_body(src, f["line"]) + "\n```\n")
    Path(sys.argv[2]).write_text("\n".join(out), encoding="utf-8", newline="\n")
    print(f"wrote {sys.argv[2]} with {idx} rows")


if __name__ == "__main__":
    main()
