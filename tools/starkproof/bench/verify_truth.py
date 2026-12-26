#!/usr/bin/env python3
"""Check the benchmark's ground truth.

For every fixture with a reference exploit in truth/<name>/poc.cairo:
  - vulnerable fixtures: the exploit test must PASS
  - clean twins: the same exploit test must FAIL (the fix holds)

Usage: python3 bench/verify_truth.py [fixture ...]
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures")
TRUTH = os.path.join(HERE, "truth")


def run_poc(name: str) -> tuple[bool, str]:
    work = tempfile.mkdtemp(prefix=f"gt-{name}-")
    dst = os.path.join(work, "pkg")
    shutil.copytree(os.path.join(FIX, name), dst, ignore=shutil.ignore_patterns("target"))
    os.makedirs(os.path.join(dst, "tests"), exist_ok=True)
    shutil.copy(os.path.join(TRUTH, name, "poc.cairo"), os.path.join(dst, "tests", "poc.cairo"))
    proc = subprocess.run(["snforge", "test"], cwd=dst, capture_output=True, text=True, timeout=600)
    out = proc.stdout + proc.stderr
    shutil.rmtree(work, ignore_errors=True)
    passed = bool(re.search(r"Tests: [1-9]\d* passed, 0 failed", out))
    return passed, out


def main() -> int:
    names = sys.argv[1:] or sorted(os.listdir(TRUTH))
    bad = 0
    for name in names:
        truth = json.load(open(os.path.join(TRUTH, name, "truth.json")))
        if not os.path.exists(os.path.join(TRUTH, name, "poc.cairo")):
            print(f"{name:24} skip (no reference exploit)")
            continue
        passed, out = run_poc(name)
        want = truth["vulnerable"]
        ok = passed == want
        bad += not ok
        verdict = "exploit works" if passed else "exploit blocked"
        print(f"{name:24} {'ok ' if ok else 'BAD'} {verdict}")
        if not ok:
            tail = [l for l in out.splitlines() if "Failure data" in l or "error" in l.lower() or "0x" in l]
            print("    " + "\n    ".join(tail[:6]))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
