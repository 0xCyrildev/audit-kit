#!/usr/bin/env python3
"""P3 A2 paper predictions: for each candidate alarm rule, how many rank-1
rows of eval/benchmark/fa_features.json it would keep. Offline, no binary.

    python eval/benchmark/a2_predict.py

In-sample and rank-1 only: a real alarm fires if any of the top 5 passes the
rule, so "false alarms kept" is a lower bound on what the rule keeps.
"""
from __future__ import annotations

import json
from pathlib import Path

DOC = json.loads((Path(__file__).resolve().parent / "fa_features.json").read_text(encoding="utf-8"))
RULES = {
    "D1: >= 3 shared identifiers, or one is a path/file name":
        lambda r: r["n_shared"] >= 3 or r["path_like"],
    "D2: a shared identifier in the title or body prose (not only code)":
        lambda r: r["title_hit"] or r["loc_any"]["body"],
    "D3: >= 3 shared identifiers, or one in the title or body prose":
        lambda r: r["n_shared"] >= 3 or r["title_hit"] or r["loc_any"]["body"],
}

for name, keep in RULES.items():
    print(name)
    print("| corpus | false alarms kept | rank-1 true duplicates kept |")
    print("|---|---:|---:|")
    tf = tt = nf = nt = 0
    for c in DOC["corpora"]:
        fa = [r for r in c["rows"] if r["kind"] == "false_alarm"]
        td = [r for r in c["rows"] if r["kind"] == "true_dup_rank1"]
        kf, kt = sum(map(keep, fa)), sum(map(keep, td))
        tf, tt, nf, nt = tf + kf, tt + kt, nf + len(fa), nt + len(td)
        print(f"| {c['corpus']} | {kf}/{len(fa)} | {kt}/{len(td)} |")
    print(f"| pooled | {tf}/{nf} | {tt}/{nt} |")
    print()
