#!/usr/bin/env python3
"""Summarise cargo-mutants output directories, one per shard.

Usage: python eval/mutation/summary.py mutants/rules-s1 mutants/rules-s2 ...
"""

from __future__ import annotations

import sys
from pathlib import Path


def counts(shard: Path) -> dict[str, int]:
    out = shard / "mutants.out"
    if not out.is_dir():
        out = shard
    result = {}
    for name in ("caught", "missed", "timeout", "unviable"):
        path = out / f"{name}.txt"
        result[name] = len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0
    return result


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    total = {k: 0 for k in ("caught", "missed", "timeout", "unviable")}
    missed: list[str] = []
    print("| Shard | caught | missed | timeout | unviable |")
    print("|---|---:|---:|---:|---:|")
    for raw in sys.argv[1:]:
        shard = Path(raw)
        row = counts(shard)
        for k in total:
            total[k] += row[k]
        out = shard / "mutants.out"
        if not out.is_dir():
            out = shard
        path = out / "missed.txt"
        if path.exists():
            missed.extend(path.read_text(encoding="utf-8").splitlines())
        print(
            f"| `{shard.as_posix()}` | {row['caught']} | {row['missed']} | "
            f"{row['timeout']} | {row['unviable']} |"
        )
    tested = total["caught"] + total["missed"]
    rate = f"{100 * total['missed'] / tested:.1f}%" if tested else "n/a"
    print(
        f"| **total** | {total['caught']} | {total['missed']} | "
        f"{total['timeout']} | {total['unviable']} |"
    )
    print(f"\nSurvival rate (missed / caught+missed): **{rate}** over {tested} tested mutants.")
    if missed:
        print("\n## Missed mutants\n")
        by_file: dict[str, list[str]] = {}
        for line in missed:
            path = line.split(":", 1)[0].strip()
            by_file.setdefault(path, []).append(line)
        for path in sorted(by_file):
            print(f"### `{path}` ({len(by_file[path])})\n")
            for line in by_file[path]:
                print(f"- {line}")
            print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
