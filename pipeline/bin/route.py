#!/usr/bin/env python3
"""Route an audit target to a stack and an engine plan.

Detects the stack from file markers and extensions, then prints which engines
run for it. The Pashov Solidity skills are gated on Solidity: for every other
stack the plan says they are skipped.

    python3 bin/route.py ~/engagements/nexis/target
    python3 bin/route.py ~/knell --json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SKIP_DIRS = {
    ".git", "node_modules", "target", "out", "cache", "lib", "vendor", "dist", "build",
    ".venv", "venv", "__pycache__", ".next", "artifacts", "broadcast", "coverage",
    ".idea", ".vscode", ".solidity-auditor",
}
MAX_FILES = 40000

STACKS = {
    "solidity": {
        "strong_markers": ["foundry.toml", "hardhat.config.ts", "hardhat.config.js",
                           "truffle-config.js"],
        "markers": ["remappings.txt"],
        "exts": [".sol"],
        "engines": ["rouge-kali-oxjade", "pashov-skills", "streatham"],
        "pashov": True,
        "sandbox": "foundry (pinned solc; via_ir when the target needs it)",
        "poc": "forge test",
    },
    "move": {
        "strong_markers": ["Move.toml"],
        "markers": ["Move.lock"],
        "exts": [".move"],
        "engines": ["rouge-kali-oxjade", "streatham"],
        "pashov": False,
        "sandbox": "sui/aptos CLI image",
        "poc": "sui move test / aptos move test",
    },
    "solana-rust": {
        "strong_markers": ["Anchor.toml"],
        "markers": [],
        "exts": [".rs"],
        "engines": ["rouge-kali-oxjade", "streatham"],
        "pashov": False,
        "sandbox": "rust (cargo-build-sbf)",
        "poc": "anchor test / cargo test-sbf",
    },
    "rust": {
        "strong_markers": [],
        "markers": ["Cargo.toml"],
        "exts": [".rs"],
        "engines": ["rouge-kali-oxjade", "streatham"],
        "pashov": False,
        "sandbox": "rust",
        "poc": "cargo test",
    },
    "go": {
        "strong_markers": [],
        "markers": ["go.mod"],
        "exts": [".go"],
        "engines": ["rouge-kali-oxjade", "streatham"],
        "pashov": False,
        "sandbox": "golang",
        "poc": "go test ./...",
    },
    "web2": {
        "strong_markers": [],
        "markers": ["package.json", "requirements.txt", "pyproject.toml", "Gemfile",
                    "composer.json", "pom.xml"],
        "exts": [".js", ".ts", ".tsx", ".jsx", ".py", ".rb", ".php", ".java"],
        "engines": ["rouge-kali-oxjade", "streatham"],
        "pashov": False,
        "sandbox": "process/container (python3 or node)",
        "poc": "pytest / node --test",
    },
}
PRIORITY = ["solidity", "move", "solana-rust", "rust", "go", "web2"]


def scan(root: Path):
    names, exts = set(), {}
    count = 0
    for path in root.rglob("*"):
        if count >= MAX_FILES:
            break
        if path.is_dir():
            continue
        if set(path.relative_to(root).parts) & SKIP_DIRS:
            continue
        count += 1
        names.add(path.name)
        exts[path.suffix] = exts.get(path.suffix, 0) + 1
    return names, exts, count


def score(stack: str, names, exts) -> tuple:
    cfg = STACKS[stack]
    strong = [m for m in cfg["strong_markers"] if m in names]
    weak = [m for m in cfg["markers"] if m in names]
    ext_hits = {e: exts.get(e, 0) for e in cfg["exts"] if exts.get(e)}
    total = 5 * len(strong) + 3 * len(weak) + min(sum(ext_hits.values()), 5)
    found = strong + weak + [f"{e} x{n}" for e, n in sorted(ext_hits.items())]
    return total, sum(ext_hits.values()), found


def route(target: Path) -> dict:
    names, exts, scanned = scan(target)
    results = []
    for stack in PRIORITY:
        total, ext_total, found = score(stack, names, exts)
        if total:
            results.append({"stack": stack, "score": total, "ext_total": ext_total,
                            "found": found})
    results.sort(key=lambda r: (-r["score"], -r["ext_total"], PRIORITY.index(r["stack"])))
    primary = results[0] if results else {"stack": "web2", "score": 0, "found": []}
    cfg = STACKS[primary["stack"]]
    return {
        "target": str(target),
        "files_scanned": scanned,
        "candidates": results,
        "stack": primary["stack"],
        "engines": cfg["engines"],
        "pashov": "enabled" if cfg["pashov"] else "skipped (not Solidity)",
        "sandbox": cfg["sandbox"],
        "poc": cfg["poc"],
    }


def print_plan(plan: dict) -> None:
    print(f"target: {plan['target']}  ({plan['files_scanned']} files scanned)")
    print("detection:")
    if not plan["candidates"]:
        print("  no stack markers - defaulting to web2")
    for row in plan["candidates"]:
        print(f"  {row['stack']:<12} score {row['score']:<3} {', '.join(row['found'][:6])}")
    print(f"\nplan: {plan['stack']}")
    print(f"  engines : {', '.join(plan['engines'])}")
    print(f"  pashov  : {plan['pashov']}")
    print(f"  sandbox : {plan['sandbox']}")
    print(f"  poc     : {plan['poc']}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Route an audit target to a stack and engine plan.")
    parser.add_argument("target")
    parser.add_argument("--json", action="store_true", help="machine-readable plan")
    args = parser.parse_args(argv)
    target = Path(args.target).expanduser()
    if not target.is_dir():
        print(f"not a directory: {target}", file=sys.stderr)
        return 2
    plan = route(target)
    if args.json:
        print(json.dumps(plan, indent=2))
    else:
        print_plan(plan)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
