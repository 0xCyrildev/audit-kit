#!/usr/bin/env python3
"""benchmark - ground-truth validation of the hunt harness (scoreboard).

Decepticon validates itself against XBOW benchmarks and publishes a pass rate.
audit-kit validates against KNOWN-VULNERABLE fixture pairs: each fixture is a
minimal contract pair (Buggy.sol / Fixed.sol) written from the ROOT-CAUSE
descriptions in knowledge/ - never from the detectors' own grep patterns - so
the score measures GENERALIZATION, not self-agreement.

A (detector, fixture) pair scores:
    PASS  buggy flagged, fixed clean   (detector discriminates)
    MISS  buggy clean                  (detector blind to the class)
    FP    fixed flagged                (detector cannot discriminate)

Scoreboard: per-detector recall = PASS/(PASS+MISS), precision = PASS/(PASS+FP),
combined pass rate. Results -> benchmark/results.json.

Usage:
    python3 bin/benchmark.py [--fixtures benchmark/fixtures] [--json out.json]
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import blindspot_detector  # noqa: E402
import fingerprint  # noqa: E402

LADDER = ["PASS", "MISS", "FP"]


def _run_blindspot(pair_dir: Path) -> dict:
    """Run the blindspot detector on a fixture-pair dir; return its JSON."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        blindspot_detector.main([str(pair_dir)])
    raw = buf.getvalue()
    try:
        # raw_decode tolerates any trailing human-readable lines on stdout
        obj, _ = json.JSONDecoder().raw_decode(raw)
        return obj
    except (json.JSONDecodeError, ValueError):
        return {}


def _run_fingerprint(pair_dir: Path) -> dict:
    """Run the fingerprint engine on a fixture-pair dir; return fingerprint.json."""
    with tempfile.TemporaryDirectory() as td:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            fingerprint.main([str(pair_dir), "--engagement", td])
        fp = Path(td) / "fingerprint.json"
        if fp.is_file():
            try:
                return json.loads(fp.read_text())
            except json.JSONDecodeError:
                pass
    return {}


def _blindspot_flags(res: dict) -> tuple[bool, bool]:
    """(flags_buggy, flags_fixed) from blindspot results, attributed by filename."""
    buggy = fixed = False
    for bs in res.get("blindspots", []):
        for f in bs.get("hits", {}):
            if f.endswith("Buggy.sol"):
                buggy = True
            elif f.endswith("Fixed.sol"):
                fixed = True
    return buggy, fixed


def _fingerprint_flags(res: dict) -> tuple[bool, bool]:
    """(flags_buggy, flags_fixed) from fingerprint exploit paths, by filename."""
    buggy = fixed = False
    for p in res.get("exploit_paths", []):
        f = str(p.get("file", ""))
        if f.endswith("Buggy.sol"):
            buggy = True
        elif f.endswith("Fixed.sol"):
            fixed = True
    return buggy, fixed


def verdict(hit_buggy: bool, hit_fixed: bool) -> str:
    if hit_fixed:
        return "FP"        # flagged the fixed code: cannot discriminate
    if hit_buggy:
        return "PASS"      # discriminated
    return "MISS"          # blind to the class


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="benchmark", description=__doc__)
    ap.add_argument("--fixtures", default=None,
                    help="fixture root (default: <repo>/benchmark/fixtures)")
    ap.add_argument("--json", default=None, help="write full results here")
    args = ap.parse_args(argv)

    fixtures = (Path(args.fixtures).expanduser().resolve()
                if args.fixtures
                else Path(__file__).resolve().parents[2] / "benchmark" / "fixtures")
    if not fixtures.is_dir():
        print(f"no fixtures dir: {fixtures}", file=sys.stderr)
        return 2

    detectors = {
        "blindspot": _blindspot_flags,
        "fingerprint": _fingerprint_flags,
    }
    runners = {"blindspot": _run_blindspot, "fingerprint": _run_fingerprint}

    results = {"fixtures": str(fixtures), "rows": [], "by_detector": {}}
    counts = {d: {v: 0 for v in LADDER} for d in detectors}

    for pair_dir in sorted(p for p in fixtures.iterdir() if p.is_dir()):
        name = pair_dir.name
        buggy, fixed = pair_dir / "Buggy.sol", pair_dir / "Fixed.sol"
        if not (buggy.is_file() and fixed.is_file()):
            continue
        row = {"fixture": name, "verdicts": {}}
        for det, attr in detectors.items():
            res = runners[det](pair_dir)
            hb, hf = attr(res)
            v = verdict(hb, hf)
            row["verdicts"][det] = v
            counts[det][v] += 1
        results["rows"].append(row)

    for det, c in counts.items():
        p, m, f = c["PASS"], c["MISS"], c["FP"]
        total = p + m + f
        results["by_detector"][det] = {
            **c, "total": total,
            "recall": round(p / (p + m), 3) if (p + m) else 0.0,
            "precision": round(p / (p + f), 3) if (p + f) else 0.0,
            "pass_rate": round(p / total, 3) if total else 0.0,
        }

    # ---- scoreboard ----
    n_fix = len(results["rows"])
    print(f"=== audit-kit benchmark scoreboard ({n_fix} known-vuln fixture pairs) ===")
    print(f"{'fixture':<24}" + "".join(f"{d:>12}" for d in detectors))
    for row in results["rows"]:
        print(f"{row['fixture']:<24}" +
              "".join(f"{row['verdicts'][d]:>12}" for d in detectors))
    print("-" * (24 + 12 * len(detectors)))
    for det, s in results["by_detector"].items():
        print(f"{det:<16} PASS={s['PASS']} MISS={s['MISS']} FP={s['FP']}  "
              f"recall={s['recall']:.0%} precision={s['precision']:.0%} "
              f"pass_rate={s['pass_rate']:.0%}")

    # union coverage: does ANY detector discriminate this fixture?
    covered = sum(1 for r in results["rows"]
                  if "PASS" in r["verdicts"].values())
    results["union_pass_rate"] = round(covered / n_fix, 3) if n_fix else 0.0
    print(f"{'union (any detector)':<16} covered={covered}/{n_fix}  "
          f"pass_rate={results['union_pass_rate']:.0%}")

    out = (Path(args.json).expanduser().resolve() if args.json
           else fixtures.parent / "results.json")
    out.write_text(json.dumps(results, indent=2) + "\n")
    print(f"[benchmark] results -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
