#!/usr/bin/env python3
"""List the findings that differ between two realism-gate binaries over the
708 `.rs`/`.ts` files of solana-poc-v6, keyed by (file, rule, test), for the B3
blind label sheet. Writes added and removed findings to JSON.

Usage: python eval/corpus-delta.py <base-binary> <cand-binary> <out.json>
"""
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
CORPUS = ROOT / ".corpus" / "solana-poc-v6"


def excluded(parts):
    return any(
        p in ("node_modules", "target") or p.startswith("_legacy") or "disabled" in p.lower()
        for p in parts
    )


def files():
    out = []
    for p in CORPUS.rglob("*"):
        if not p.is_file() or p.suffix not in (".rs", ".ts") or p.name.endswith(".d.ts"):
            continue
        if excluded(p.relative_to(CORPUS).parts) or p.stat().st_size > 200_000:
            continue
        out.append(p)
    return sorted(out)


def findings(binary, fs):
    out = {}
    for f in fs:
        rel = str(f.relative_to(ROOT))
        p = subprocess.run(
            [binary, "check", rel, "--no-declaration", "--no-config",
             "--format", "json", "--fail-on", "never"],
            capture_output=True, cwd=ROOT,
        )
        if not p.stdout.strip():
            continue
        rep = json.loads(p.stdout)
        for fd in rep["findings"]:
            key = (fd["file"], fd["rule"], fd.get("tests", [""])[0] if fd.get("tests") else "")
            out[key] = {"line": fd["line"], "message": fd["message"], "rule": fd["rule"]}
    return out


def main():
    base, cand, outpath = sys.argv[1], sys.argv[2], sys.argv[3]
    fs = files()
    b = findings(base, fs)
    c = findings(cand, fs)
    added = [{"file": k[0], "rule": k[1], "test": k[2], **c[k]} for k in sorted(set(c) - set(b))]
    removed = [{"file": k[0], "rule": k[1], "test": k[2], **b[k]} for k in sorted(set(b) - set(c))]
    print(f"base={len(b)} cand={len(c)} added={len(added)} removed={len(removed)}")
    with open(outpath, "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"added": added, "removed": removed}, fh, indent=2)
        fh.write("\n")
    for a in added:
        print("+", a["rule"], a["file"], a["line"], "|", a["test"][:60])
    for r in removed:
        print("-", r["rule"], r["file"], r["line"], "|", r["test"][:60])


if __name__ == "__main__":
    main()
