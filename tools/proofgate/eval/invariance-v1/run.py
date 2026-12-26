#!/usr/bin/env python3
"""Corpus-wide invariance (metamorphic) check, v1.

For a deterministic sample of every fetched corpus file, applies two relations
that must not change a finding except for shifted line numbers:

  comment  append `// appended` and a blank line at the end
  leading  prepend two blank lines (every finding line shifts by exactly 2)

A violation is a defect unless listed as a documented exception. This script
does not fetch; it reads whatever is under .corpus/. If nothing is fetched it
reports zero files, which is not a result.

The rename relations (locals, helpers, test titles, instruction setup words)
are covered for the committed fixtures by tests/metamorphic.rs and are not
re-run here.

Usage:
  run.py BINARY OUT.json OUT.md [--check]
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SEED = "rg-m1-invariance-2026-12-01"
SAMPLE_PER_CORPUS = 30
EXTS = (".sol", ".rs", ".ts", ".move")


def sample(files: list[Path]) -> list[Path]:
    ranked = sorted(files, key=lambda p: hashlib.sha256(f"{SEED}|{p.as_posix()}".encode()).hexdigest())
    return ranked[:SAMPLE_PER_CORPUS]


def all_files() -> list[Path]:
    out: list[Path] = []
    base = ROOT / ".corpus"
    if not base.is_dir():
        return out
    for p in base.rglob("*"):
        if p.is_file() and p.suffix in EXTS and ".git" not in p.parts:
            out.append(p)
    return out


def flags(binary: str, path: Path, text: str | None = None) -> tuple[int, list[dict]]:
    import tempfile

    if text is None:
        target = path
        tmp = None
    else:
        tmp = tempfile.NamedTemporaryFile("w", suffix=path.suffix, delete=False, encoding="utf-8", newline="\n")
        tmp.write(text)
        tmp.close()
        target = Path(tmp.name)
    out = subprocess.run(
        [binary, "check", str(target), "--no-declaration", "--no-config", "--format", "json", "--fail-on", "never"],
        capture_output=True,
    )
    if tmp is not None:
        Path(tmp.name).unlink(missing_ok=True)
    # Exit 2 is "nothing to check" (an interface file, say) or a parse error;
    # both relations must still produce the same outcome.
    if out.returncode not in (0, 1, 2):
        raise RuntimeError(f"{path}: exit {out.returncode}: {out.stderr.decode(errors='replace')[-300:]}")
    if out.returncode == 2:
        return 2, [], False
    report = json.loads(out.stdout.decode("utf-8"))
    rows = [
        {"rule": f["rule"], "line": f["line"], "column": f["column"], "severity": f["severity"]}
        for f in report["findings"]
        if "suppressed" not in f
    ]
    return out.returncode, rows, bool(report.get("fragment", False))


def norm(rows: list[dict], shift: int = 0) -> list[tuple]:
    return sorted((r["rule"], r["line"] + shift, r["column"], r["severity"]) for r in rows)


def main(argv: list[str]) -> int:
    if len(argv) not in (4, 5):
        print(__doc__, file=sys.stderr)
        return 2
    binary = str(Path(argv[1]).resolve())
    files = all_files()
    cases = []
    skipped_fragment = 0
    if files:
        # Group by corpus directory (the first component under .corpus).
        groups: dict[str, list[Path]] = {}
        for p in files:
            rel = p.relative_to(ROOT / ".corpus")
            groups.setdefault(rel.parts[0], []).append(p)
        for name, group in sorted(groups.items()):
            for path in sample(group):
                with open(path, encoding="utf-8", errors="replace", newline="") as fh:
                    base_text = fh.read()
                base_code, base, base_fragment = flags(binary, path)
                if base_fragment:
                    # A file passed explicitly with no top-level test is read as
                    # a fragment: the wrapper's lines are not the input's. That
                    # is the --fragment feature, not a PoC test; skip it and say
                    # how many were skipped.
                    skipped_fragment += 1
                    continue
                comment_code, comment, _ = flags(binary, path, base_text + "\n// appended\n")
                leading_code, leading, _ = flags(binary, path, "\n\n" + base_text)
                cases.append(
                    {
                        "corpus": name,
                        "file": path.relative_to(ROOT).as_posix(),
                        "findings": len(base),
                        "comment_ok": base_code == comment_code and norm(base) == norm(comment),
                        "leading_ok": base_code == leading_code and norm(base, 2) == norm(leading),
                    }
                )
    result = {
        "seed": SEED,
        "binary_sha256": hashlib.sha256(Path(binary).read_bytes()).hexdigest(),
        "sampled": len(cases),
        "skipped_fragment": skipped_fragment,
        "comment_violations": sum(0 if c["comment_ok"] else 1 for c in cases),
        "leading_violations": sum(0 if c["leading_ok"] else 1 for c in cases),
        "cases": cases,
    }
    text = json.dumps(result, indent=2) + "\n"
    if len(argv) == 5 and argv[4] == "--check":
        committed = json.loads(Path(argv[2]).read_text(encoding="utf-8"))
        for field in ("sampled", "skipped_fragment", "comment_violations", "leading_violations", "cases", "seed"):
            if result[field] != committed.get(field):
                print(f"MISMATCH {field}", file=sys.stderr)
                return 1
        print("invariance reproduces the committed result")
        return 0
    Path(argv[2]).write_text(text, encoding="utf-8", newline="\n")
    Path(argv[3]).write_text(md(result), encoding="utf-8", newline="\n")
    print(f"sampled {result['sampled']} (skipped {result['skipped_fragment']} fragment-mode files); "
          f"comment violations {result['comment_violations']}; leading violations {result['leading_violations']}")
    return 0


def md(result: dict) -> str:
    out = [
        "# Corpus-wide invariance v1",
        "",
        f"Seed `{result['seed']}`. Binary sha256 `{result['binary_sha256']}`.",
        f"Sampled {result['sampled']} files (up to {SAMPLE_PER_CORPUS} per corpus, hash-ordered); "
        f"{result.get('skipped_fragment', 0)} more were skipped because they are read as fragments "
        "(a file passed explicitly with no top-level test), not as PoC tests.",
        "",
        "| Relation | Violations |",
        "|---|---:|",
        f"| appended comment | {result['comment_violations']} |",
        f"| two leading blank lines (lines shift by 2) | {result['leading_violations']} |",
        "",
    ]
    bad = [c for c in result["cases"] if not (c["comment_ok"] and c["leading_ok"])]
    if bad:
        out += ["## Violations", "", "| File | comment ok | leading ok |", "|---|---|---|"]
        for c in bad:
            out.append(f"| {c['file']} | {c['comment_ok']} | {c['leading_ok']} |")
        out.append("")
    return "\n".join(out)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
