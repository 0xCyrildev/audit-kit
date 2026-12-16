#!/usr/bin/env python3
"""differential - run a corpus through a reference and a candidate, diff, minimize.

Differential testing as a hunting medium: two implementations that should agree
are fed the same inputs; every disagreement is a lead. Works for any stack whose
two sides can be invoked as commands (old vs new bundle, patched vs unpatched
service, spec vs implementation). For Solidity and Rust targets it also writes a
native harness template (Foundry fuzz test / proptest) into <out>/native/.

    python3 bin/differential.py --out diff/ --reference "node old.mjs" --candidate "node new.mjs"
    python3 bin/differential.py --out diff/ --reference "cmd-a" --candidate "cmd-b" \
        --corpus inputs.jsonl --generate 20 --target engagements/x/target

The input is written to a temp file; '{}' in a command is replaced by its path,
otherwise the input is fed on stdin. Exit codes: 0 agreement, 1 mismatches,
2 harness error.
"""
from __future__ import annotations

import argparse
import json
import random
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def gen_corpus(n: int, seed: int) -> list:
    rnd = random.Random(seed)
    alphabet = "abc0123-_/:.<>@%&?= "
    out = []
    for _ in range(n):
        choice = rnd.randrange(5)
        if choice == 0:
            out.append(rnd.randint(-10**6, 10**6))
        elif choice == 1:
            out.append("".join(rnd.choice(alphabet) for _ in range(rnd.randrange(1, 40))))
        elif choice == 2:
            out.append({rnd.choice(["id", "addr", "amount", "path"]): rnd.choice([0, 1, -1, 10**18, "0x1"])})
        elif choice == 3:
            out.append([rnd.randint(0, 9) for _ in range(rnd.randrange(0, 6))])
        else:
            out.append(rnd.choice([True, False, None, "\u0000", "\u00e9\u4e16"]))
    return out


def render_input(item) -> str:
    return item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)


def run_side(cmd: str, payload: str, timeout: float) -> dict:
    with tempfile.NamedTemporaryFile("w", suffix=".in", delete=False, encoding="utf-8") as fh:
        fh.write(payload)
        path = fh.name
    argv = cmd.replace("{}", path)
    try:
        proc = subprocess.run(
            argv, shell=True, input=payload, capture_output=True, text=True, timeout=timeout,
        )
        return {"rc": proc.returncode, "stdout": proc.stdout, "stderr_head": proc.stderr[:400]}
    except subprocess.TimeoutExpired:
        return {"rc": "timeout", "stdout": "", "stderr_head": ""}
    finally:
        Path(path).unlink(missing_ok=True)


def differs(a: dict, b: dict) -> bool:
    return a["rc"] != b["rc"] or a["stdout"] != b["stdout"]


def shrink(item, still_differs, attempts: list) -> object:
    """Greedy structural minimization while the disagreement survives."""
    cur = item
    if isinstance(cur, dict):
        for key in list(cur):
            cand = dict(cur)
            cand.pop(key, None)
            if still_differs(cand):
                cur = cand
    elif isinstance(cur, list):
        changed = True
        while changed and cur:
            changed = False
            for i in range(len(cur)):
                cand = cur[:i] + cur[i + 1:]
                if still_differs(cand):
                    cur = cand
                    changed = True
                    break
    elif isinstance(cur, str) and len(cur) > 1:
        while len(cur) > 1:
            cand = cur[: len(cur) // 2]
            if still_differs(cand):
                cur = cand
            else:
                break
    attempts.append(cur)
    return cur


def native_harness(target: Path, out: Path) -> str | None:
    """Write a stack-native differential harness template; return the stack name."""
    try:
        import route as router
    except Exception:  # noqa: BLE001
        return None
    if not target.is_dir():
        return None
    stack = router.route(target)["stack"]
    nat = out / "native"
    nat.mkdir(parents=True, exist_ok=True)
    if stack == "solidity":
        (nat / "Differential.t.sol").write_text(
            '// SPDX-License-Identifier: MIT\n'
            'pragma solidity ^0.8.20;\n\n'
            'import {Test} from "forge-std/Test.sol";\n\n'
            '/// Fuzz the same call sequence against a reference and a candidate\n'
            '/// implementation and assert the observable state agrees.\n'
            'contract DifferentialTest is Test {\n'
            '    address reference;\n'
            '    address candidate;\n\n'
            '    function setUp() public {\n'
            '        // reference = address(new Reference());\n'
            '        // candidate = address(new Candidate());\n'
            '    }\n\n'
            '    function testFuzz_agrees(uint256 seed, uint96 amount) public {\n'
            '        vm.assume(reference != address(0) && candidate != address(0));\n'
            '        (bool okA, bytes memory a) = reference.call(abi.encodeWithSignature("step(uint256,uint96)", seed, amount));\n'
            '        (bool okB, bytes memory b) = candidate.call(abi.encodeWithSignature("step(uint256,uint96)", seed, amount));\n'
            '        assertEq(okA, okB, "revert disagreement");\n'
            '        assertEq(a, b, "return disagreement");\n'
            '    }\n'
            '}\n'
        )
        (nat / "README.md").write_text(
            "# Native differential harness (Solidity)\n\n"
            "Fill in reference/candidate deployments in setUp, then:\n\n"
            "    forge test --match-contract DifferentialTest -vvv\n\n"
            "Every counterexample forge prints is a differential lead: shrink it, then\n"
            "file it as a claim with the failing call sequence as evidence.\n"
        )
    elif stack in {"rust", "solana-rust"}:
        (nat / "differential_proptest.rs").write_text(
            "// Drop into tests/ of a crate that depends on both implementations.\n"
            "use proptest::prelude::*;\n\n"
            "proptest! {\n"
            "    #[test]\n"
            "    fn reference_and_candidate_agree(seed in any::<u64>(), amount in 0u128..) {\n"
            "        let a = reference::step(seed, amount);\n"
            "        let b = candidate::step(seed, amount);\n"
            "        prop_assert_eq!(a, b);\n"
            "    }\n"
            "}\n"
        )
        (nat / "README.md").write_text(
            "# Native differential harness (Rust)\n\n"
            "Add proptest to dev-dependencies, expose both implementations as crates,\n"
            "fill in `step`, then `cargo test --test differential_proptest`.\n"
        )
    else:
        (nat / "README.md").write_text(
            f"# Native harness\n\nStack `{stack}`: use the generic command runner\n"
            "(`--reference`/`--candidate`) for differential testing; no native template.\n"
        )
    return stack


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="differential", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--reference", help="command for the reference side ('{}' = input path)")
    ap.add_argument("--candidate", help="command for the candidate side ('{}' = input path)")
    ap.add_argument("--corpus", help="jsonl corpus; one JSON value per line")
    ap.add_argument("--generate", type=int, default=50, help="generated inputs when no corpus")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=20.0)
    ap.add_argument("--target", help="target dir: also emits a native harness for its stack")
    args = ap.parse_args(argv)

    out = Path(args.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)

    if args.corpus:
        corpus = [json.loads(line) for line in Path(args.corpus).read_text().splitlines() if line.strip()]
    else:
        corpus = gen_corpus(args.generate, args.seed)

    if not (args.reference and args.candidate):
        (out / "differential-plan.json").write_text(json.dumps(
            {"corpus": len(corpus), "reference": args.reference, "candidate": args.candidate,
             "status": "plan only - both commands are required to run"}, indent=2) + "\n")
        if args.target:
            stack = native_harness(Path(args.target).expanduser().resolve(), out)
            print(f"plan written; native harness for stack: {stack}")
        else:
            print("plan written (no commands given)")
        return 0

    mismatches = []
    for item in corpus:
        payload = render_input(item)
        a = run_side(args.reference, payload, args.timeout)
        b = run_side(args.candidate, payload, args.timeout)
        if differs(a, b):
            minimized = shrink(item, lambda cand: differs(
                run_side(args.reference, render_input(cand), args.timeout),
                run_side(args.candidate, render_input(cand), args.timeout)), [])
            mismatches.append({"input": item, "minimized": minimized, "reference": a, "candidate": b})

    report = {"corpus": len(corpus), "seed": args.seed, "mismatches": len(mismatches),
              "reference": args.reference, "candidate": args.candidate,
              "examples": mismatches[:20]}
    (out / "differential-report.json").write_text(json.dumps(report, indent=2) + "\n")
    cex = out / "counterexamples"
    if mismatches:
        cex.mkdir(exist_ok=True)
        for i, m in enumerate(mismatches[:20]):
            (cex / f"case-{i:03d}.json").write_text(json.dumps(m, indent=2) + "\n")
    if args.target:
        native_harness(Path(args.target).expanduser().resolve(), out)
    print(json.dumps({"corpus": len(corpus), "mismatches": len(mismatches),
                      "out": str(out)}))
    return 1 if mismatches else 0


if __name__ == "__main__":
    raise SystemExit(main())
