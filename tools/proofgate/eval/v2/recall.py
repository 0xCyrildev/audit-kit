#!/usr/bin/env python3
"""C1: mutation recall over real PoCs (eval/v2/PREREGISTRATION.md).

Generates one operator-level mutant from a real, sound PoC per (rule,
language) and reports detected / valid with Wilson 95% intervals. The base
must raise no finding for the targeted rule; validity additionally requires
that the mutant parses and that the defect is present.

This file is the generator; it is not run by the test suite. The committed
`results.json` / `results.md` are its output and `--check` reproduces them.

Usage:
  recall.py --binary BIN --out results.json --md results.md [--split tuning|held-out|all]
  recall.py --binary BIN --out results.json --md results.md --check
"""

from __future__ import annotations

import hashlib
import json
import os
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ.get("RG_ROOT", Path(__file__).resolve().parents[2]))
SEED = "rg-v2-mutation-2026-12-02"
TUNE_MAX = 49


# --------------------------------------------------------------------- sources


def _git_files(dir_name: str, commit: str, path: str, suffixes: tuple[str, ...]) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(ROOT / dir_name), "ls-tree", "-r", "--name-only", commit, "--", path],
        check=True,
        capture_output=True,
    ).stdout.decode()
    return [p for p in out.splitlines() if p.endswith(suffixes)]


def solidity_sources() -> list[tuple[str, Path]]:
    pins = json.loads((ROOT / "eval" / "corpus.json").read_text(encoding="utf-8"))
    files = _git_files(pins["in_sample"]["dir"], pins["in_sample"]["commit"], pins["in_sample"]["path"], (".sol",))
    return [(f, ROOT / pins["in_sample"]["dir"] / f) for f in files]


def solana_sources(suffix: str) -> list[tuple[str, Path]]:
    pins = json.loads((ROOT / "eval" / "solana-poc-v6" / "corpus.json").read_text(encoding="utf-8"))["corpora"]
    out = []
    for name, pin in sorted(pins.items()):
        d = ROOT / pin["dir"]
        if not d.is_dir():
            continue
        for p in d.rglob(f"*{suffix}"):
            if "_legacy" in p.parts or "node_modules" in p.parts or "target" in p.parts:
                continue
            out.append((f"solana-poc-v6/{name}/{p.relative_to(d).as_posix()}", p))
    return out


def move_sources() -> list[tuple[str, Path]]:
    out = []
    for base in ("tests/fixtures/good", "tests/fixtures/move/good"):
        d = ROOT / base
        if d.is_dir():
            out.extend((p.relative_to(ROOT).as_posix(), p) for p in d.rglob("*.move"))
    return out


def sources(lang: str) -> list[tuple[str, Path]]:
    if lang == "solidity":
        return solidity_sources()
    if lang == "rust":
        return solana_sources(".rs")
    if lang == "typescript":
        return [s for s in solana_sources(".ts") if not s[1].name.endswith(".d.ts")]
    if lang == "move":
        return move_sources()
    raise ValueError(lang)


def split_of(source_id: str) -> str:
    h = int(hashlib.sha256(f"{SEED}|{source_id}".encode()).hexdigest()[:8], 16) % 100
    return "tuning" if h <= TUNE_MAX else "held-out"


# ------------------------------------------------------------------- source edits


def _matching(text: str, open_at: int) -> int:
    """Index just past the delimiter that closes `text[open_at]`."""
    pairs = {"(": ")", "[": "]", "{": "}"}
    opener = text[open_at]
    closer = pairs[opener]
    depth = 0
    i = open_at
    in_str = None
    while i < len(text):
        c = text[i]
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == in_str:
                in_str = None
        elif c in "\"'`":
            in_str = c
        elif c == opener:
            depth += 1
        elif c == closer:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError("unbalanced delimiters")


def remove_calls(text: str, name_re: str) -> tuple[str, int]:
    """Remove every call whose name matches `name_re`, with its trailing `;`."""
    pattern = re.compile(r"(?<![\w.])(" + name_re + r")\s*[!(]")
    out = []
    pos = 0
    removed = 0
    for m in pattern.finditer(text):
        if m.start() < pos:
            continue
        bang = text[m.end() - 1] == "!"
        popen = m.end() if bang else m.end() - 1
        if text[popen] != "(":
            continue
        try:
            end = _matching(text, popen)
        except ValueError:
            continue
        # include the rest of the statement through `;` when the call is a
        # statement, and any leading whitespace on the line
        line_start = text.rfind("\n", 0, m.start()) + 1
        j = end
        while j < len(text) and text[j] in " \t":
            j += 1
        if not bang and j < len(text) and text[j] == ";":
            j += 1
        # a macro call `name!(..)` has no trailing semicolon requirement
        out.append(text[pos:line_start])
        pos = j
        removed += 1
    out.append(text[pos:])
    return "".join(out), removed


def split_args(inner: str) -> list[str]:
    args, depth, start, in_str = [], 0, 0, None
    i = 0
    while i < len(inner):
        c = inner[i]
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == in_str:
                in_str = None
        elif c in "\"'`":
            in_str = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == "," and depth == 0:
            args.append(inner[start:i])
            start = i + 1
        i += 1
    args.append(inner[start:])
    return args


def _call_span(text: str, m: re.Match) -> tuple[int, int, str]:
    popen = m.end() - 1 if text[m.end() - 1] == "(" else m.end()
    end = _matching(text, popen)
    return popen + 1, end - 1, text[popen + 1 : end - 1]


def _replace_second_arg(text: str, pattern: str) -> tuple[str, int]:
    """Replace the second top-level argument of every matching call with the
    first, e.g. `assertEq(a, b)` -> `assertEq(a, a)`."""
    pat = re.compile(pattern)
    pieces, pos, edits = [], 0, 0
    for m in pat.finditer(text):
        if m.start() < pos:
            continue
        try:
            a, b, inner = _call_span(text, m)
        except ValueError:
            continue
        args = split_args(inner)
        if len(args) < 2:
            continue
        rest = ("," + ",".join(args[2:])) if len(args) > 2 else ""
        pieces.append(text[pos:a])
        pieces.append(args[0] + ", " + args[0] + rest)
        pos = b
        edits += 1
    pieces.append(text[pos:])
    return "".join(pieces), edits


def _replace_first_arg(text: str, pattern: str, value: str) -> tuple[str, int]:
    """Replace the first top-level argument of every matching call with `value`."""
    pat = re.compile(pattern)
    pieces, pos, edits = [], 0, 0
    for m in pat.finditer(text):
        if m.start() < pos:
            continue
        try:
            a, b, inner = _call_span(text, m)
        except ValueError:
            continue
        args = split_args(inner)
        if not args:
            continue
        rest = ("," + ",".join(args[1:])) if len(args) > 1 else ""
        pieces.append(text[pos:a])
        pieces.append(value + rest)
        pos = b
        edits += 1
    pieces.append(text[pos:])
    return "".join(pieces), edits


def rg09_solidity(text: str) -> tuple[str, int] | None:
    out, edits = _replace_second_arg(text, r"\bassert(?:Eq|NotEq)\s*\(")
    more, n = _replace_first_arg(out, r"\bassertTrue\s*\(", "true")
    return (more, edits + n) if edits + n else None


def rg09_rust(text: str) -> tuple[str, int] | None:
    out, edits = _replace_second_arg(text, r"\bassert_(?:eq|ne)!\s*\(")
    more, n = _replace_first_arg(out, r"\bassert!\s*\(", "true")
    return (more, edits + n) if edits + n else None


def rg09_typescript(text: str) -> tuple[str, int] | None:
    out, edits = _replace_second_arg(text, r"\bassert\.(?:equal|deepEqual|strictEqual)\s*\(")
    more, n = _replace_first_arg(out, r"\bassert\.ok\s*\(", "true")
    return (more, edits + n) if edits + n else None


def rg10(text: str, lang: str) -> tuple[str, int] | None:
    """Delete the before-value read and put a literal in its place, keeping
    the asserted value a measurement read only after the attack.

    `uint profit = token.balanceOf(r) - before; assertGt(profit, X)` becomes
    `uint profit = token.balanceOf(r) - 0; assertGt(profit, X)` with the
    `before` declaration deleted."""
    decl = re.compile(
        r"(?m)^[ \t]*(?:uint(?:256)?|int(?:256)?|let|const)\s+([A-Za-z_]\w*)\s*(?::[^=]+)?=\s*([^;\n]+);"
    )
    declarations = list(decl.finditer(text))
    names = {m.group(1): m for m in declarations}
    # The value a directional assertion is about: the last declared local used
    # in a later assertion.
    for m in reversed(declarations):
        name = m.group(1)
        after = text[m.end() :]
        # The rule is about a directional claim ("more than", "less than").
        # An equality to a constant is a different assertion shape.
        directional = (
            r"\b(?:assert(?:Gt|Ge|Lt|Le)\w*|assertTrue|require)\s*\([^;]*\b"
            + re.escape(name)
            + r"\b"
            + r"|\bassert!?\s*\([^;)]*\b"
            + re.escape(name)
            + r"\b\s*(?:>|<|>=|<=)"
            + r"|expect\s*\(\s*"
            + re.escape(name)
            + r"\s*\)\s*\.to\.(?:be\.)?(?:gt|lt|gte|lte|greaterThan|lessThan)"
        )
        if not re.search(directional, after, re.S):
            continue
        value = m.group(2)
        # A before-value is a local declared earlier and read by this
        # declaration; prefer a name that says so.
        candidates = [
            n
            for n in re.findall(r"\b[A-Za-z_]\w*\b", value)
            if n in names and names[n].start() < m.start() and n != name
        ]
        if not candidates:
            continue
        candidates.sort(
            key=lambda n: (
                0 if re.search(r"(?i)before|start|initial|prev|old|snapshot", n) else 1,
                -names[n].start(),
            )
        )
        before = candidates[0]
        bm = names[before]
        mutated = text[: bm.start()] + text[bm.end() :]
        # Replace the use inside the asserted value's initializer only, so the
        # assertion still reads the measurement.
        offset = m.start() - (bm.end() - bm.start())
        decl_start = mutated.find(value, offset)
        if decl_start < 0:
            continue
        decl_end = decl_start + len(value)
        initializer = mutated[decl_start:decl_end]
        replaced = re.sub(r"\b" + re.escape(before) + r"\b", "0", initializer)
        if replaced == initializer:
            continue
        mutated = mutated[:decl_start] + replaced + mutated[decl_end:]
        return mutated, 1
    return None


def rg11_solidity(text: str) -> tuple[str, int] | None:
    pat = re.compile(r"createSelectFork\s*\(")
    pieces, pos, edits = [], 0, 0
    for m in pat.finditer(text):
        if m.start() < pos:
            continue
        try:
            a, b, inner = _call_span(text, m)
        except ValueError:
            continue
        args = split_args(inner)
        if len(args) < 2:
            continue
        pieces.append(text[pos:a])
        pieces.append(args[0])
        pos = b
        edits += 1
    pieces.append(text[pos:])
    return ("".join(pieces), edits) if edits else None


OPERATORS = {
    ("RG08", "solidity"): lambda t: remove_calls(t, r"assert\w*|require"),
    ("RG08", "rust"): lambda t: remove_calls(t, r"assert(?:_eq|_ne)?!"),
    ("RG08", "typescript"): lambda t: remove_calls(t, r"assert\.\w+|expect"),
    ("RG08", "move"): lambda t: remove_calls(t, r"assert!"),
    ("RG09", "solidity"): rg09_solidity,
    ("RG09", "rust"): rg09_rust,
    ("RG09", "typescript"): rg09_typescript,
    ("RG10", "solidity"): lambda t: rg10(t, "solidity"),
    ("RG10", "rust"): lambda t: rg10(t, "rust"),
    ("RG10", "typescript"): lambda t: rg10(t, "typescript"),
    ("RG11", "solidity"): rg11_solidity,
}


# ------------------------------------------------------------------- execution


_REPORT_CACHE: dict[tuple[str, str], dict] = {}


def check(binary: str, path: Path) -> dict:
    key = (binary, str(path))
    if key in _REPORT_CACHE:
        return _REPORT_CACHE[key]
    out = subprocess.run(
        [binary, "check", str(path), "--no-declaration", "--no-config", "--format", "json", "--fail-on", "never"],
        capture_output=True,
        cwd=path.parent,
    )
    try:
        rep = json.loads(out.stdout.decode())
    except Exception:  # noqa: BLE001
        rep = {"findings": [], "parse_errors": [out.stderr.decode(errors="replace")[:200]]}
    _REPORT_CACHE[key] = rep
    return rep


def rules_of(report: dict) -> set[str]:
    return {f["rule"] for f in report["findings"]}


def eligible_sources(binary: str, rule: str, lang: str) -> list[tuple[str, Path]]:
    out = []
    for source_id, path in sources(lang):
        if path.stat().st_size > 200_000:
            continue
        rep = check(binary, path)
        if rep.get("parse_errors"):
            continue
        if rule in rules_of(rep):
            continue
        out.append((source_id, path))
    out.sort(key=lambda s: hashlib.sha256(f"{SEED}:{s[0]}".encode()).hexdigest())
    return out


def wilson(k: int, n: int) -> list[float] | None:
    if n == 0:
        return None
    z = 1.959964
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [max(0.0, centre - half), min(1.0, centre + half)]


def run(binary: str, split: str, per_cell: int = 12) -> dict:
    cells = []
    tmp = Path(tempfile.mkdtemp(prefix="rg-v2-recall-"))
    for (rule, lang), operator in OPERATORS.items():
        total = {"rule": rule, "language": lang, "valid": 0, "detected": 0, "invalid": 0, "equivalent": 0}
        used = 0
        for source_id, path in eligible_sources(binary, rule, lang):
            if split != "all" and split_of(source_id) != split:
                continue
            if used >= per_cell:
                break
            text = path.read_text(encoding="utf-8", errors="replace")
            try:
                made = operator(text)
            except Exception:  # noqa: BLE001
                made = None
            if not made:
                continue
            mutated, _ = made
            if mutated == text:
                total["invalid"] += 1
                continue
            target = tmp / f"{rule}-{lang}-{used}{path.suffix}"
            target.write_text(mutated, encoding="utf-8", newline="\n")
            rep = check(binary, target)
            used += 1
            if rep.get("parse_errors"):
                total["invalid"] += 1
                continue
            total["valid"] += 1
            if rule in rules_of(rep):
                total["detected"] += 1
        total["wilson95"] = wilson(total["detected"], total["valid"])
        cells.append(total)
    return {"seed": SEED, "split": split, "cells": cells}


def markdown(result: dict) -> str:
    lines = [
        f"# v2 mutation recall ({result['split']})",
        "",
        f"Seed `{result['seed']}`. Detected / valid, Wilson 95%; a cell with fewer than 10 valid mutants is a count.",
        "",
        "| Rule | Language | detected / valid | invalid | Wilson 95% |",
        "|---|---|---:|---:|---|",
    ]
    for c in result["cells"]:
        w = c["wilson95"]
        wtxt = "—" if w is None else f"[{w[0]:.3f}, {w[1]:.3f}]"
        lines.append(
            f"| {c['rule']} | {c['language']} | {c['detected']} / {c['valid']} | {c['invalid']} | {wtxt} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    import argparse

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--binary", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--md", required=True)
    p.add_argument("--split", default="tuning", choices=("tuning", "held-out", "all"))
    p.add_argument("--check", action="store_true")
    args = p.parse_args(argv[1:])
    if args.check:
        committed = json.loads(Path(args.out).read_text(encoding="utf-8"))
        fresh = run(args.binary, committed["split"])
        if [(c["rule"], c["language"], c["valid"], c["detected"]) for c in committed["cells"]] != [
            (c["rule"], c["language"], c["valid"], c["detected"]) for c in fresh["cells"]
        ]:
            print("MISMATCH: recall counts differ", file=sys.stderr)
            return 1
        print("recall counts reproduce the committed result")
        return 0
    result = run(args.binary, args.split)
    Path(args.out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
    Path(args.md).write_text(markdown(result), encoding="utf-8", newline="\n")
    print(markdown(result))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
