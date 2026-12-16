#!/usr/bin/env python3
"""Build the 12 Pashov Solidity-auditor bundles for one engagement.

Solidity only: when the source tree holds no .sol files this exits with code 3
and prints the gate message, so the pipeline can skip the Pashov stage for
Move, Rust/Solana, Go and web2 targets.

    python3 bin/pashov_bundles.py --source-dir TARGET/contracts --out WORKDIR

Layout of WORKDIR:
    .solidity-auditor/runs/<stamp>/source.md
    .solidity-auditor/runs/<stamp>/scope.tsv
    .solidity-auditor/runs/<stamp>/agent-N-bundle.md
    .solidity-auditor/runs/<stamp>/agent-N-prompt.txt
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

SPECIALTIES = [
    "math-precision", "access-control", "economic-security", "execution-trace",
    "invariant", "periphery", "first-principles", "asymmetry", "boundary",
    "numerical-gap", "trust-gap", "flow-gap",
]
EXCLUDE_DIRS = {
    "node_modules", "lib", "out", "cache", "artifacts", "broadcast", "coverage", "dist",
    "build", ".git", ".solidity-auditor",
}

PROMPT = """You are an attacker and the single-specialty auditor ({spec}) for a Pashov Solidity audit. Read first {bundle} ({lines} lines) fully; it contains all in-scope source, the senior auditor SOP, your specialty, shared rules, and output rules. Do NOT edit or create any file in the audited repository; this is a read-only source audit. You may use Read/Grep only for cross-file context (interfaces/tests/deps). Return only your FINDING and LEAD blocks exactly in the format required by the bundle, with concrete file, function, root cause, minimal fix, and proof (quoted lines/numbers/trace). Also list each finding's bug class label. Do not report admin-privilege-only issues without an unprivileged amplifier, lint, gas, or missing events.
"""


def collect_sources(root: Path, include_tests: bool) -> list:
    files = []
    for path in sorted(root.rglob("*.sol")):
        if set(path.relative_to(root).parts) & EXCLUDE_DIRS:
            continue
        if not include_tests and (
            path.name.endswith(".t.sol") or "test" in path.parts or "Test" in path.name
            or "Mock" in path.name
        ):
            continue
        files.append(path)
    return files


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Build Pashov Solidity auditor bundles.")
    parser.add_argument("--source-dir", required=True, help="target contract sources")
    parser.add_argument("--out", required=True, help="workspace for the run")
    parser.add_argument("--skills", default="~/audit/pashov-skills",
                        help="clone of https://github.com/pashov/skills")
    parser.add_argument("--name", default="engagement")
    parser.add_argument("--include-tests", action="store_true")
    args = parser.parse_args(argv)

    src = Path(args.source_dir).expanduser().resolve()
    if not src.is_dir():
        print(f"not a directory: {src}", file=sys.stderr)
        return 2
    files = collect_sources(src, args.include_tests)
    if not files:
        print(
            f"pashov-skills: SKIPPED - no Solidity sources under {src}. "
            "The Pashov stage only runs for Solidity projects.",
            file=sys.stderr,
        )
        return 3

    refs = Path(args.skills).expanduser() / "solidity-auditor" / "references"
    shared = [refs / "senior-auditor-sop.md", refs / "hacking-agents" / "shared-rules.md",
              refs / "report-language.md"]
    shared += [refs / "hacking-agents" / f"{spec}-agent.md" for spec in SPECIALTIES]
    missing = [str(p) for p in shared if not p.is_file()]
    if missing:
        print("missing Pashov reference files (update the skills clone):\n  "
              + "\n  ".join(missing), file=sys.stderr)
        return 2

    out = Path(args.out).expanduser()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    run = out / ".solidity-auditor" / "runs" / stamp
    run.mkdir(parents=True, exist_ok=True)

    source_lines = []
    for path in files:
        source_lines += [f"### {path.relative_to(src)}", "```solidity",
                         path.read_text(encoding="utf-8", errors="replace"), "```", ""]
    source_md = "\n".join(source_lines)
    (run / "source.md").write_text(source_md, encoding="utf-8")
    (run / "scope.tsv").write_text(
        "name\t%s\nmode\tfilename\nfiles\t%s\npasses_planned\t1\n"
        % (args.name, " ".join(str(p.relative_to(src)) for p in files)),
        encoding="utf-8",
    )

    sop = (refs / "senior-auditor-sop.md").read_text(encoding="utf-8")
    rules = (refs / "hacking-agents" / "shared-rules.md").read_text(encoding="utf-8")
    language = (refs / "report-language.md").read_text(encoding="utf-8")
    for i, spec in enumerate(SPECIALTIES, 1):
        specialty = (refs / "hacking-agents" / f"{spec}-agent.md").read_text(encoding="utf-8")
        bundle = "\n".join([source_md, sop, specialty, rules, language])
        bundle_path = run / f"agent-{i}-bundle.md"
        bundle_path.write_text(bundle, encoding="utf-8")
        (run / f"agent-{i}-prompt.txt").write_text(
            PROMPT.format(spec=spec, bundle=bundle_path, lines=bundle.count("\n") + 1),
            encoding="utf-8",
        )
    print(f"built 12 Pashov bundles in {run} from {len(files)} Solidity files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
