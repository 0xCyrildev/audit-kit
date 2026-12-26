#!/usr/bin/env python3
"""P3 M5a (eval/P3_AMENDMENT_1.md): mechanical features of in-sample false
alarms versus rank-1 true duplicates. Offline; needs the benchmark cache.

    python eval/benchmark/fa_features.py --bin target/release/priorart
    python eval/benchmark/fa_features.py --bin ... --check   # byte-identical JSON

Writes eval/benchmark/fa_features.json (ids, counts and identifier strings
only; never finding text) and prints the tables.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run  # noqa: E402
import yaml  # noqa: E402

OUT = HERE / "fa_features.json"
CORPORA = ["", "maia-c4", "panoptic-c4", "party-c4", "wildcat-c4", "pooltogether"]
LOCS = ("title", "code", "link", "recommendation", "body")
URL_RE = re.compile(r"https?://\S+")
CODE_RE = re.compile(r"```.*?```|`[^`\n]+`", re.S)
REC_RE = re.compile(r"(?im)^.*\b(recommend\w*|mitigation\w*|fix)\b.*$")
EXT_RE = re.compile(r"\.[a-z]{1,4}$")


def spans(regex: re.Pattern, text: str) -> list[tuple[int, int]]:
    return [m.span() for m in regex.finditer(text)]


def inside(pos: int, ranges: list[tuple[int, int]]) -> bool:
    return any(a <= pos < b for a, b in ranges)


def locations(ident: str, text: str) -> set[str]:
    low = text.lower()
    first = next((i for i, line in enumerate(low.splitlines()) if line.strip()), 0)
    lines = low.splitlines()
    title_end = sum(len(line) + 1 for line in lines[: first + 1])
    codes, urls = spans(CODE_RE, low), spans(URL_RE, low)
    rec = REC_RE.search(low)
    rec_start = rec.start() if rec else len(low) + 1
    found: set[str] = set()
    start = 0
    while True:
        at = low.find(ident, start)
        if at < 0:
            break
        if at < title_end:
            found.add("title")
        elif inside(at, urls):
            found.add("link")
        elif inside(at, codes):
            found.add("code")
        elif at >= rec_start:
            found.add("recommendation")
        else:
            found.add("body")
        start = at + max(1, len(ident))
    return found


def features(shared: list[str], text: str, df: dict[str, float]) -> dict:
    locs = {s: sorted(locations(s, text)) for s in shared}
    every = [l for ls in locs.values() for l in ls]
    dfs = [df.get(s, 0.0) for s in shared] or [0.0]
    return {
        "n_shared": len(shared),
        "shared": shared,
        "locations": locs,
        "loc_any": {l: any(l in ls for ls in locs.values()) for l in LOCS},
        "title_hit": any("title" in ls for ls in locs.values()),
        "boilerplate_only": bool(every) and all(l in ("link", "recommendation") for l in every),
        "not_found_in_query": sum(1 for ls in locs.values() if not ls),
        "path_like": any("/" in s or EXT_RE.search(s) for s in shared),
        "min_df": round(min(dfs), 4),
        "max_df": round(max(dfs), 4),
        "generic": min(dfs) > 0.20,
    }


def wilson_cell(k: int, n: int) -> str:
    if n < 5:
        return f"{k}/{n} (count)"
    lo, hi = run.wilson(k, n)
    return f"{k}/{n} = {100 * k / n:.1f}% [{100 * lo:.1f}-{100 * hi:.1f}]"


def corpus_rows(binary: str, name: str) -> dict:
    run.set_corpus(str(HERE / name) if name else str(HERE))
    label = name or "default"
    manifest = yaml.safe_load(run.MANIFEST.read_text(encoding="utf-8"))
    committed = json.loads(run.RESULTS.read_text(encoding="utf-8"))
    pq = committed["per_query"]
    want_fa = {q["id"] for q in pq if q["measure"] == "false_alarm_rate" and q.get("alarm")}
    fa_ids = {q["id"] for q in pq if q["measure"] == "false_alarm_rate"}
    want_hit = {q["id"] for q in pq if q["measure"] == "duplicate_recall" and q.get("hit")}
    dup_ids = {q["id"] for q in pq if q["measure"] == "duplicate_recall"}
    da, db = run.write_dossier_a(manifest), run.write_dossier_b(manifest)
    run.build_dossier(binary, da, run.BUILD / "dossier-a.dossier")
    run.build_dossier(binary, db, run.BUILD / "dossier-b.dossier")
    judged = run.CACHE / run.judging_source_id()
    texts = {}
    for r in manifest["findings"] + manifest["duplicates"]:
        texts[r["id"]] = (judged / r["pointer"]["path"]).read_text(encoding="utf-8", errors="replace")
    pool = [t.lower() for t in texts.values()]

    def df_of(ids: set[str]) -> dict[str, float]:
        return {s: sum(1 for t in pool if s in t) / len(pool) for s in ids}

    run.QUERIES.mkdir(parents=True, exist_ok=True)

    def ask(qid: str, dossier: Path) -> list[dict]:
        target = run.QUERIES / (qid.replace(":", "_").replace("/", "_") + ".md")
        target.write_text(texts[qid], encoding="utf-8", newline="\n")
        return run.check_one(binary, target, dossier).get("prior_art", [])

    alarms, got_fa = [], set()
    for r in sorted((r for r in manifest["findings"] if r["id"] in fa_ids), key=lambda r: r["id"]):
        got = ask(r["id"], run.BUILD / "dossier-a.dossier")
        if got:
            got_fa.add(r["id"])
            alarms.append((r["id"], got[0]))
    rank1, got_hit = [], set()
    for d in sorted((d for d in manifest["duplicates"] if d["id"] in dup_ids), key=lambda d: d["id"]):
        got = ask(d["id"], run.BUILD / "dossier-b.dossier")
        expected = {"locator": d["expected"]}
        if any(run.matches(expected, i) for i in got[: run.K]):
            got_hit.add(d["id"])
        if got and run.matches(expected, got[0]):
            rank1.append((d["id"], got[0]))
    reproduced = got_fa == want_fa and got_hit == want_hit
    out = {"corpus": label, "reproduced": reproduced,
           "false_alarms_expected": len(want_fa), "false_alarms_got": len(got_fa),
           "dup_hits_expected": len(want_hit), "dup_hits_got": len(got_hit),
           "rank1_available": len(rank1), "rows": []}
    if not reproduced:
        return out
    k = min(len(alarms), len(rank1))
    sample = random.Random("p3-a1:" + label).sample(rank1, k) if k < len(rank1) else rank1
    idents = {s for _, it in alarms + sample for s in it.get("shared_identifiers", [])}
    df = df_of(idents)
    for kind, rows in (("false_alarm", alarms), ("true_dup_rank1", sorted(sample))):
        for qid, item in rows:
            f = features(list(item.get("shared_identifiers", [])), texts[qid], df)
            out["rows"].append({"id": qid, "kind": kind, **f})
    return out


TABLE = [("title_hit", "a shared identifier is in the title"),
         ("boilerplate_only", "shared identifiers only in links/recommendation"),
         ("path_like", "a shared identifier is a path or file name"),
         ("generic", "every shared identifier is in > 20% of the corpus's findings"),
         ("loc_code", "a shared identifier is in code"),
         ("loc_body", "a shared identifier is in body prose"),
         ("two_shared", "exactly two shared identifiers (the minimum)")]


def flag(row: dict, key: str) -> bool:
    if key.startswith("loc_"):
        return row["loc_any"][key[4:]]
    if key == "two_shared":
        return row["n_shared"] == 2
    return bool(row[key])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    sha = hashlib.sha256(Path(a.bin).read_bytes()).hexdigest()
    corpora = [corpus_rows(a.bin, c) for c in CORPORA]
    doc = {"schema": "priorart.p3.fa-features/v1", "registered_in": "eval/P3_AMENDMENT_1.md",
           "binary_sha256": sha, "labels": "none (mechanical features, no reader)", "corpora": corpora}
    text = json.dumps(doc, indent=1, sort_keys=True) + "\n"
    if a.check:
        same = OUT.is_file() and OUT.read_text(encoding="utf-8") == text
        print("fa_features.json reproduces" if same else "fa_features.json DIFFERS")
        return 0 if same else 1
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"binary sha256 {sha}")
    for c in corpora:
        print(f"{c['corpus']}: reproduced={c['reproduced']} FA {c['false_alarms_got']}/{c['false_alarms_expected']} "
              f"dup hits {c['dup_hits_got']}/{c['dup_hits_expected']} rank-1 available {c['rank1_available']}")
    rows = [r for c in corpora for r in c["rows"]]
    fa_rows = [r for r in rows if r["kind"] == "false_alarm"]
    td_rows = [r for r in rows if r["kind"] == "true_dup_rank1"]
    print()
    print("| feature (pooled, in-sample) | false alarms | rank-1 true duplicates |")
    print("|---|---|---|")
    for key, desc in TABLE:
        print(f"| {desc} | {wilson_cell(sum(flag(r, key) for r in fa_rows), len(fa_rows))} | "
              f"{wilson_cell(sum(flag(r, key) for r in td_rows), len(td_rows))} |")
    print()
    print("| corpus | FA rows | TD rows | FA title_hit | TD title_hit | FA generic | TD generic | FA two_shared | TD two_shared |")
    print("|---|---:|---:|---|---|---|---|---|---|")
    for c in corpora:
        f = [r for r in c["rows"] if r["kind"] == "false_alarm"]
        t = [r for r in c["rows"] if r["kind"] == "true_dup_rank1"]
        cells = []
        for key in ("title_hit", "generic", "two_shared"):
            cells += [f"{sum(flag(r, key) for r in f)}/{len(f)}", f"{sum(flag(r, key) for r in t)}/{len(t)}"]
        print(f"| {c['corpus']} | {len(f)} | {len(t)} | " + " | ".join(cells) + " |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
