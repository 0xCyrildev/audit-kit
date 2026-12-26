#!/usr/bin/env python3
from __future__ import annotations

import argparse
import random
from pathlib import Path

WORDS = ("the", "value", "is", "updated", "after", "before", "transfer", "when",
         "caller", "can", "cause", "rounding", "state", "check", "missing", "a",
         "an", "of", "to", "in", "which", "returns", "stale", "balance", "share",
         "price", "order", "fee", "reward", "index", "account", "position")


def ident(rng: random.Random, n: int) -> str:
    parts = ["".join(rng.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(rng.randint(3, 7)))
             for _ in range(2)]
    return f"{parts[0]}_{parts[1]}_{n}"


def sentence(rng: random.Random, idents: list[str]) -> str:
    words = [rng.choice(WORDS) for _ in range(rng.randint(10, 18))]
    words.insert(rng.randrange(len(words)), f"`{rng.choice(idents)}`")
    return " ".join(words).capitalize() + "."


def page(rng: random.Random, k: int) -> tuple[str, list[str]]:
    idents = [ident(rng, k * 10 + j) for j in range(4)]
    contract = f"Module{k:03d}"
    out = [f"# Synthetic audit page {k:03d}", "", f"## [M-{k:03d}] {contract}.{idents[0]} can be misused", "",
           f"Location: src/{contract}.sol", ""]
    body = []
    while sum(len(s) + 1 for s in body) < 2600:
        body.append(sentence(rng, idents))
    out += [" ".join(body[i:i + 4]) for i in range(0, len(body), 4)]
    out += ["", "### Recommendation", "", f"Check the result of {idents[1]}() before {idents[2]}().", ""]
    return "\n".join(out), idents


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=500)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    out = Path(a.out)
    (out / "audits").mkdir(parents=True, exist_ok=False)
    middle: list[str] = []
    for k in range(1, a.pages + 1):
        text, idents = page(rng, k)
        if k == (a.pages + 1) // 2:
            middle = idents
        (out / "audits" / f"page-{k:03d}.md").write_text(text, encoding="utf-8", newline="\n")
    (out / "program.yaml").write_text("name: synthetic-perf\nplatform: synthetic\nknown_issues: known-issues.md\n",
                                      encoding="utf-8", newline="\n")
    (out / "scope.md").write_text("# Scope\n\nIn scope:\n\n" + "".join(f"- src/Module{k:03d}.sol\n" for k in range(1, a.pages + 1)),
                                  encoding="utf-8", newline="\n")
    (out / "known-issues.md").write_text("# Known issues\n\n" + "".join(f"- {sentence(rng, [ident(rng, 9000 + j)])}\n" for j in range(20)),
                                         encoding="utf-8", newline="\n")
    (out / "finding.md").write_text(
        "# Draft\n\nSeverity: High\n\n"
        f"`{middle[0]}` updates state before `{middle[1]}` returns, so `{middle[2]}` reads a stale value.\n",
        encoding="utf-8", newline="\n")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
