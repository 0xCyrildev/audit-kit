#!/usr/bin/env python3
"""Run a binary over the hand-built blind-spot cases (`cases.py`) and report
recall for the rule each case's label names, per kind (direct / blind) and
language. A case is detected when a finding with the labelled rule id is in
the report. Fixtures are written to `fixtures/` so the cases can be read and
re-run without this script.

  run.py --binary BIN --out results-<name>.json --md results-<name>.md
"""
import argparse, json, math, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from cases import CASES  # noqa: E402


def wilson(k, n):
    if n == 0:
        return None
    z = 1.959964
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0, c - h), 3), round(min(1, c + h), 3)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--binary", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--md", required=True)
    a = ap.parse_args()
    fx = HERE / "fixtures"
    fx.mkdir(exist_ok=True)
    rows = []
    for c in CASES:
        path = fx / f"{c['id']}{c['ext']}"
        with open(path, "w", encoding="utf-8", newline="") as fh:
            fh.write(c["source"])
        r = subprocess.run(
            [a.binary, "check", str(path), "--no-declaration", "--no-config", "--format", "json", "--fail-on", "never"],
            capture_output=True,
        )
        try:
            rep = json.loads(r.stdout)
        except json.JSONDecodeError:
            rep = {"findings": [], "parse_errors": [r.stderr.decode(errors="replace")[:200]], "summary": {"tests": 0}}
        rules = sorted({f["rule"] for f in rep["findings"]})
        rows.append(
            {
                "id": c["id"], "language": c["language"], "kind": c["kind"], "pair": c["pair"],
                "label": c["rule"], "defect": c["defect"], "detected": c["rule"] in rules,
                "rules_fired": rules, "tests_read": rep.get("summary", {}).get("tests", 0),
                "parse_errors": rep.get("parse_errors", []),
            }
        )
    agg = {}
    for kind in ("direct", "blind"):
        for lang in ("solidity", "rust", "typescript", "all"):
            sel = [r for r in rows if r["kind"] == kind and (lang == "all" or r["language"] == lang)]
            k = sum(r["detected"] for r in sel)
            agg[f"{kind}/{lang}"] = {"detected": k, "n": len(sel), "wilson95": wilson(k, len(sel))}
    # A pair is informative only when its direct twin is detected: otherwise
    # the fixture does not meet the rule's documented trigger and a blind miss
    # says nothing about helpers or aliases.
    by_pair = {}
    for r in rows:
        by_pair.setdefault(r["pair"], {})[r["kind"]] = r["detected"]
    informative = {p: v for p, v in by_pair.items() if v.get("direct")}
    pairs = {
        "pairs": len(by_pair),
        "informative": len(informative),
        "blind_missed_when_direct_hit": sorted(p for p, v in informative.items() if not v.get("blind")),
        "direct_missed": sorted(p for p, v in by_pair.items() if not v.get("direct")),
    }
    out = {"cases": rows, "aggregate": agg, "pairs": pairs}
    Path(a.out).write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="")
    md = ["# Blind-spot cases", "", "| Kind | Language | Detected / n | Wilson 95% |", "|---|---|---:|---|"]
    for k, v in agg.items():
        kind, lang = k.split("/")
        md.append(f"| {kind} | {lang} | {v['detected']}/{v['n']} | {v['wilson95']} |")
    md += ["", f"Pairs: {pairs['pairs']}; informative (direct twin detected): {pairs['informative']}; "
           f"blind missed where direct hit: {pairs['blind_missed_when_direct_hit'] or 'none'}; "
           f"direct twin missed (fixture does not meet the documented trigger, no blind-spot inference): {pairs['direct_missed']}."]
    md += ["", "| Case | Label | Detected | Rules fired | Tests read | Defect |", "|---|---|:-:|---|---:|---|"]
    for r in rows:
        md.append(f"| {r['id']} | {r['label']} | {'yes' if r['detected'] else '**no**'} | {','.join(r['rules_fired']) or '-'} | {r['tests_read']} | {r['defect']} |")
    Path(a.md).write_text("\n".join(md) + "\n", encoding="utf-8", newline="")
    print("\n".join(md[:12]))
    bad = [r["id"] for r in rows if r["parse_errors"]]
    if bad:
        print("PARSE ERRORS:", bad, file=sys.stderr)


main()
