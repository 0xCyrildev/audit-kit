#!/usr/bin/env python3
"""Generate the hand-read validity sample for `realism-gate mutate`.

The sample is the evidence that the operators produce the defect they claim,
before any recall number is reported (plan Workstream 2, item 5). One line per
mutant: the base's identity, the operator, a unified diff, and a verdict that a
reader sets by hand. This script only generates candidates; it never fills the
verdict.

R4 amendment: with `--frozen BIN` the sample draws **every miss** of the
measured binary plus `--per` detections per rule x language, so a number is
reportable only after every miss has a verdict (see `run.py --sample`). With
`--carry OLD.jsonl`, a row whose mutant is byte-identical (same
`mutant_sha256`) to a row that already has a verdict inherits that verdict and
note; every other row is left for a reader.

Usage:
  python eval/recall/generate_sample.py --binary target/debug/realism-gate[.exe] \
      --frozen <released binary> --out eval/recall/sample-r4-2026-12-02.jsonl \
      --per 10 [--carry eval/recall/sample-2026-12-02.jsonl]
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run as recall  # noqa: E402  (shares the corpus filter with the measurement)

LANGUAGES = {"solidity": (), "rust": (), "typescript": ()}
RULES = ("RG08", "RG09", "RG10", "RG11")


def sources(lang: str) -> list[Path]:
    return [p for _, p in recall.sources(lang)]


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()


def mutate(binary: str, path: Path, rule: str) -> list[dict] | None:
    try:
        out = subprocess.run(
            [binary, "mutate", str(path), "--rule", rule],
            capture_output=True,
            cwd=ROOT,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        return None
    if out.returncode != 0:
        return None
    try:
        return json.loads(out.stdout)["mutants"]
    except (json.JSONDecodeError, KeyError):
        return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--per", type=int, default=10)
    ap.add_argument("--frozen", help="the measured binary; its misses are all drawn")
    ap.add_argument("--carry", help="earlier sample whose verdicts carry over by mutant hash")
    ap.add_argument("--max-files", type=int, default=150)
    ap.add_argument("--rules", default=",".join(RULES))
    ap.add_argument("--langs", default=",".join(LANGUAGES))
    args = ap.parse_args()

    rules = [r for r in args.rules.split(",") if r]
    langs = [l for l in args.langs.split(",") if l]
    carried: dict[tuple[str, str, str], dict] = {}
    if args.carry:
        for line in Path(args.carry).read_text(encoding="utf-8").splitlines():
            if line.strip():
                old = json.loads(line)
                if old.get("verdict"):
                    carried[(old["rule"], old["source"], old["mutant_sha256"])] = old
    import tempfile

    rows: list[dict] = []
    with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as tmpdir:
        tmp = Path(tmpdir)
        for rule in rules:
            for lang in langs:
                detections = misses = 0
                for path in sources(lang)[: args.max_files]:
                    candidates = mutate(args.binary, path, rule)
                    if not candidates:
                        continue
                    for mutant in candidates:
                        if not mutant.get("valid") or not mutant.get("source"):
                            continue
                        detected = None
                        if args.frozen:
                            probe = tmp / f"probe{path.suffix}"
                            recall.write_exact(probe, mutant["source"])
                            report = recall.check(args.frozen, probe)
                            recall._REPORT_CACHE.clear()
                            detected = any(
                                f.get("rule") == rule for f in report.get("findings", [])
                            )
                        if detected is not False and detections >= args.per:
                            continue
                        base = recall.read_exact(path)
                        source_id = path.relative_to(ROOT).as_posix()
                        mutant_hash = sha(mutant["source"])
                        diff = "".join(
                            difflib.unified_diff(
                                base.splitlines(keepends=True),
                                mutant["source"].splitlines(keepends=True),
                                fromfile=f"a/{source_id}",
                                tofile=f"b/{source_id}",
                                n=3,
                            )
                        )
                        row = {
                            "rule": rule,
                            "operator": mutant["operator"],
                            "language": lang,
                            "source": source_id,
                            "base_sha256": sha(base),
                            "mutant_sha256": mutant_hash,
                            "test": mutant["test"],
                            "line": mutant["line"],
                            "tool_fires": mutant["tool_fires"],
                            "detected": detected,
                            "diff": diff,
                            "verdict": None,
                            "note": "",
                        }
                        old = carried.get((rule, source_id, mutant_hash))
                        if old:
                            row["verdict"] = old["verdict"]
                            row["note"] = old.get("note", "")
                            row["carried"] = True
                        rows.append(row)
                        if detected is False:
                            misses += 1
                        else:
                            detections += 1
                print(
                    f"{rule} {lang}: {detections} detections, {misses} misses",
                    file=sys.stderr,
                )

        # Synthetic bases (fixtures) are appended as they were in the first
        # sample: corpus rows cannot produce an RG10 defect without hitting
        # the funding exception, so the fixtures show operator and rule agree.
        fixtures = Path(__file__).resolve().parent / "fixtures"
        for path in sorted(fixtures.glob("rg10-*")):
            for mutant in mutate(args.binary, path, "RG10") or []:
                if not mutant.get("valid") or not mutant.get("source"):
                    continue
                base = recall.read_exact(path)
                source_id = path.relative_to(ROOT).as_posix()
                mutant_hash = sha(mutant["source"])
                detected = None
                if args.frozen:
                    probe = tmp / f"probe{path.suffix}"
                    recall.write_exact(probe, mutant["source"])
                    report = recall.check(args.frozen, probe)
                    recall._REPORT_CACHE.clear()
                    detected = any(f.get("rule") == "RG10" for f in report.get("findings", []))
                diff = "".join(
                    difflib.unified_diff(
                        base.splitlines(keepends=True),
                        mutant["source"].splitlines(keepends=True),
                        fromfile=f"a/{source_id}",
                        tofile=f"b/{source_id}",
                        n=3,
                    )
                )
                row = {
                    "rule": "RG10",
                    "operator": mutant["operator"],
                    "language": {".rs": "rust", ".ts": "typescript", ".sol": "solidity"}[path.suffix],
                    "source": source_id,
                    "base_sha256": sha(base),
                    "mutant_sha256": mutant_hash,
                    "test": mutant["test"],
                    "line": mutant["line"],
                    "tool_fires": mutant["tool_fires"],
                    "detected": detected,
                    "synthetic": True,
                    "diff": diff,
                    "verdict": None,
                    "note": "",
                }
                old = carried.get(("RG10", source_id, mutant_hash))
                if old:
                    row["verdict"] = old["verdict"]
                    row["note"] = old.get("note", "")
                    row["carried"] = True
                rows.append(row)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    recall.write_exact(
        out, "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    )
    print(f"wrote {len(rows)} rows to {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
