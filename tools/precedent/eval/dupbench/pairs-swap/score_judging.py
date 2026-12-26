#!/usr/bin/env python3
"""Scores the HUMAN second-opinion labels on the priorart V1 pair-judging sheets (stdlib only).

Status of every number printed here: HUMAN-LABELLED. The V1 numbers in eval/rounds/round-1-pairs.json are
JUDGE-LABELLED (Code4rena judges). The two are shown side by side and never pooled; this script does not read
round-1-pairs.json except, optionally, to cross-check the judge-labelled 43/48 (`--round-pairs`), and it never
writes to it. Nothing is recomputed or changed there.

Design (eval/rounds, JUDGING_RUBRIC.md; handoff section 4 "priorart pairs"):
  96 items = 48 alarm firings + 48 quiet controls. Three anchor items (all controls) are on every sheet. The other
  93 items are split into 4 batches (P1..P4); each batch has two sheets, A and B, labelled by two different people.
  A sheet slot is `P<batch>-<A|B>` (P1-A ... P4-B). Each sheet shows rows R01.. in a per-sheet shuffled order; the
  private `rowkey.json` of each slot maps a row to an item id, and `items.json` holds the key (kind, judge label).

Reports (each proportion as k/n with a Wilson 95% interval):
  (a) agreement. Cohen's kappa between A and B of each batch, over the batch's non-anchor rows (the anchors are
      judged by everybody and are analysed separately), pooled over the complete batches; observed agreement k/n
      with its Wilson interval next to every kappa. Krippendorff's alpha (nominal) on the anchors across all
      returned sheets.
  (b) among the alarm firings, the share the humans labelled `yes`, next to the judge-labelled 43/48.
  (c) among the quiet controls, the share the humans labelled `yes` (judge-labelled shown for reference).

Rules, all enforced here:
  * Labels must be exactly `yes`, `no` or `unclear`. Anything else (blank, `Yes`, ` yes`, `maybe`) REJECTS the
    whole run, listing every offending row. Nothing is repaired or guessed.
  * A batch with kappa < 0.70 (or kappa undefined because nobody varied) is INCONCLUSIVE.
  * A batch with only one of its two sheets returned is INCOMPLETE (no kappa); a batch with none, NOT RETURNED.
  * A cell with more than 20% `unclear` is INCONCLUSIVE (k/n still shown as counts, no rate).
  * A cell with n < 5 is COUNT ONLY (k/n, no rate, no interval).
  * The (b)/(c) cells use only items from complete batches whose kappa is >= 0.70. A second, DESCRIPTIVE line
    uses every complete batch (inconclusive ones included) and is marked as such.
  * An item's human label is the label every usable sheet agrees on. If the sheets disagree, the item is DISPUTED
    and stays out of n until `--adjudication` gives a written reason for it (label and reason per item). An
    adjudication replaces the label for the cell only, never for kappa or alpha.
  * Sealed data: FINAL and V2 are never read. Any input path with a `final` or `v2` component is refused, and the
    incoming directory is only listed for P<n>-<A|B> files, never walked.

Inputs:
  --items      items.json                     (judging_sheet.py output; the key)
  --batches    DIR with <slot>/rowkey.json    (judging_sheet.py output; PAIR_SHEET.csv may sit beside them)
  --incoming   labels-incoming/priorart-pairs (files written by tools/labeller_intake.py), or
  --sheet SLOT=FILE                           (repeatable; any returned file of that slot)
Accepted returned formats, all with exact labels:
  PAIR_SHEET.csv      row, finding_1, finding_2, "label (yes/no/unclear)", "reason ..."
  answers / from-md   row, label, reason                  (<slot>.csv, <slot>.from-md.csv)
  .human.csv          id, label, reason                   (id = item id, e.g. I017)
If a slot has several files they must agree exactly, or the run is rejected. When `INTAKE_LOG.csv` sits in the
incoming directory, every logged raw file must still hash to the logged sha256.

Usage:
  python -I eval/dupbench/pairs-swap/score_judging.py --items I --batches B --incoming D [--adjudication A.json]
         [--round-pairs eval/rounds/round-1-pairs.json] [--json OUT.json]
Exit codes: 0 scored (or nothing returned yet), 2 rejected input (nothing is scored), 1 usage error.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

VOCAB = ("yes", "no", "unclear")
Z = 1.959963984540054
KAPPA_MIN = 0.70
UNCLEAR_MAX = 0.20
COUNT_ONLY_BELOW = 5
ANCHORS_EXPECTED = 3
SLOT_RE = re.compile(r"^P(\d+)-([AB])$")
FILE_RE = re.compile(r"^(P\d+-[AB])(\.from-md|\.human)?\.(csv|md)$")
SEALED_RE = re.compile(r"(?<![a-z0-9])(final|v2)(?![a-z0-9])")


class Rejected(Exception):
    def __init__(self, errors):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


# ------------------------------------------------------------------ statistics

def wilson(k: int, n: int):
    """Wilson score interval (95%), as [lo, hi] fractions, or None when n == 0."""
    if n <= 0:
        return None
    p = k / n
    denom = 1 + Z * Z / n
    centre = (p + Z * Z / (2 * n)) / denom
    half = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / denom
    return [max(0.0, centre - half), min(1.0, centre + half)]


def cohen_kappa(pairs):
    """Cohen's kappa for a list of (rater_a_label, rater_b_label). kappa is None when chance agreement is 1."""
    n = len(pairs)
    if n == 0:
        return {"n": 0, "agree": 0, "po": None, "pe": None, "kappa": None}
    agree = sum(1 for a, b in pairs if a == b)
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    po = agree / n
    pe = sum((ca[c] / n) * (cb[c] / n) for c in set(ca) | set(cb))
    kappa = None if abs(1 - pe) < 1e-12 else (po - pe) / (1 - pe)
    return {"n": n, "agree": agree, "po": po, "pe": pe, "kappa": kappa}


def krippendorff_alpha_nominal(units):
    """Krippendorff's alpha for nominal data. `units` is a list of lists of values (missing values omitted).
    Units with fewer than two values are not pairable and are dropped. alpha is None when the expected
    disagreement is 0 (everyone used one label), where alpha is undefined."""
    o = Counter()
    used = values = 0
    for vals in units:
        m = len(vals)
        if m < 2:
            continue
        used += 1
        values += m
        for i in range(m):
            for j in range(m):
                if i != j and vals[i] != vals[j]:
                    o[(vals[i], vals[j])] += 1.0 / (m - 1)
    nc = Counter()
    for vals in units:
        m = len(vals)
        if m < 2:
            continue
        for v in vals:
            nc[v] += 1
    n = sum(nc.values())
    sum_nc2 = sum(c * c for c in nc.values())
    de_den = n * n - sum_nc2
    if used == 0 or de_den <= 0:
        return {"units": used, "values": values, "alpha": None}
    do = sum(o.values())
    return {"units": used, "values": values, "alpha": 1.0 - (n - 1) * do / de_den}


def kappa_ok(kappa):
    """True when kappa is defined and at least 0.70 (1e-9 absorbs float noise at exactly 0.70)."""
    return kappa is not None and kappa + 1e-9 >= KAPPA_MIN


# ------------------------------------------------------------------ guards and loading

def check_not_sealed(path: Path, what: str, errors: list):
    for part in Path(path).parts:
        if SEALED_RE.search(part.lower()):
            errors.append(f"{what}: refusing {path}: a path component {part!r} names FINAL or V2, which are sealed and never read")
            return False
    return True


def read_text(path: Path, what: str, errors: list):
    if not check_not_sealed(path, what, errors):
        return None
    try:
        return Path(path).read_bytes().decode("utf-8-sig")
    except OSError as e:
        errors.append(f"{what}: cannot read {path}: {e}")
    except UnicodeDecodeError:
        errors.append(f"{what}: {path} is not UTF-8 (ask for 'CSV UTF-8')")
    return None


def load_json(path: Path, what: str, errors: list):
    text = read_text(path, what, errors)
    if text is None:
        return None
    try:
        return json.loads(text)
    except ValueError as e:
        errors.append(f"{what}: {path} is not valid JSON: {e}")
        return None


def load_items(path: Path, errors: list):
    data = load_json(path, "items", errors)
    if data is None:
        return {}
    out = {}
    if not isinstance(data, list):
        errors.append("items: expected a JSON list")
        return {}
    for x in data:
        try:
            iid, kind = x["item"], x["kind"]
            fires, judged = x["alarm_fires"], x["top_is_judged_primary"]
        except (KeyError, TypeError):
            errors.append(f"items: an entry lacks item/kind/alarm_fires/top_is_judged_primary: {str(x)[:80]}")
            continue
        if kind not in ("alarm", "control") or not isinstance(fires, bool) or not isinstance(judged, bool):
            errors.append(f"items: {iid}: bad kind/alarm_fires/top_is_judged_primary")
            continue
        if (kind == "alarm") != fires:
            errors.append(f"items: {iid}: kind {kind!r} but alarm_fires {fires}")
            continue
        if iid in out:
            errors.append(f"items: {iid} appears twice")
            continue
        out[iid] = {"kind": kind, "judge_yes": judged}
    return out


def load_rowkeys(batches_dir: Path, errors: list):
    """-> {slot: {row: item}} for every <slot>/rowkey.json directly under batches_dir (listed, not walked)."""
    out = {}
    if not check_not_sealed(batches_dir, "batches", errors):
        return out
    try:
        entries = sorted(p for p in Path(batches_dir).iterdir() if p.is_dir() and SLOT_RE.match(p.name))
    except OSError as e:
        errors.append(f"batches: cannot list {batches_dir}: {e}")
        return out
    for d in entries:
        data = load_json(d / "rowkey.json", f"rowkey {d.name}", errors)
        if data is None:
            continue
        if not isinstance(data, dict) or not data or not all(isinstance(v, str) for v in data.values()):
            errors.append(f"rowkey {d.name}: expected an object row -> item id")
            continue
        if len(set(data.values())) != len(data):
            errors.append(f"rowkey {d.name}: an item appears in two rows")
            continue
        out[d.name] = data
    if not out:
        errors.append(f"batches: no <slot>/rowkey.json found under {batches_dir}")
    return out


def structure(items, rowkeys, errors):
    """Validates the plan implied by the row keys; -> (anchors, batches{n: {'A': slot, 'B': slot}}, nonanchor{slot: set})."""
    for slot, rk in rowkeys.items():
        for item in rk.values():
            if item not in items:
                errors.append(f"rowkey {slot}: item {item} is not in items.json")
    common = set.intersection(*(set(rk.values()) for rk in rowkeys.values())) if rowkeys else set()
    if len(common) != ANCHORS_EXPECTED:
        errors.append(f"rowkeys: expected {ANCHORS_EXPECTED} anchor items on every sheet, found {len(common)}")
    batches = {}
    for slot in rowkeys:
        n, side = SLOT_RE.match(slot).groups()
        batches.setdefault(int(n), {})[side] = slot
    nonanchor = {slot: set(rk.values()) - common for slot, rk in rowkeys.items()}
    for n, sides in sorted(batches.items()):
        if set(sides) != {"A", "B"}:
            errors.append(f"batch P{n}: has a rowkey for {sorted(sides)} only; needs A and B")
        elif nonanchor[sides["A"]] != nonanchor[sides["B"]]:
            errors.append(f"batch P{n}: sheets A and B do not hold the same non-anchor items")
    seen = {}
    for n, sides in batches.items():
        for slot in sides.values():
            for item in nonanchor[slot]:
                if item in seen and seen[item] != n:
                    errors.append(f"item {item} is in batches P{seen[item]} and P{n}")
                seen[item] = n
    return common, batches, nonanchor


def parse_sheet(text: str, slot: str, rowkey: dict, source: str, errors: list, warns: list):
    """-> {item: (label, reason)} for one returned file, or None after adding errors."""
    try:
        rows = list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error as e:
        errors.append(f"{source}: not a readable CSV: {e}")
        return None
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        errors.append(f"{source}: empty file")
        return None
    header = [h.strip() for h in rows[0]]
    key_cols = [i for i, h in enumerate(header) if h in ("row", "id")]
    lab_cols = [i for i, h in enumerate(header) if h == "label" or h.startswith("label ")]
    why_cols = [i for i, h in enumerate(header) if h == "reason" or h.startswith("reason ")]
    if len(key_cols) != 1 or len(lab_cols) != 1 or len(why_cols) != 1:
        errors.append(f"{source}: header {header} needs exactly one of row/id, one label and one reason column")
        return None
    kc, lc, wc = key_cols[0], lab_cols[0], why_cols[0]
    by_row = header[kc] == "row"
    expected = set(rowkey) if by_row else set(rowkey.values())
    out, seen, bad = {}, Counter(), 0
    for ln, r in enumerate(rows[1:], 2):
        r = r + [""] * (len(header) - len(r))
        k, lab, why = r[kc].strip(), r[lc], r[wc].strip()
        seen[k] += 1
        if k not in expected:
            errors.append(f"{source} line {ln}: {header[kc]} {k!r} is not on sheet {slot}")
            bad += 1
            continue
        if lab not in VOCAB:
            errors.append(f"{source} {k}: label {lab!r} is not exactly one of {list(VOCAB)} (not repaired; ask the labeller to fix it)")
            bad += 1
            continue
        if lab == "unclear" and not why:
            warns.append(f"{source} {k}: 'unclear' without a reason")
        out[k if not by_row else rowkey[k]] = (lab, why)
    for k, c in seen.items():
        if c > 1 and k in expected:
            errors.append(f"{source}: {header[kc]} {k!r} appears {c} times")
            bad += 1
    missing = sorted(expected - set(seen))
    if missing:
        errors.append(f"{source}: missing {len(missing)} of {len(expected)} rows: {', '.join(missing[:8])}{' ...' if len(missing) > 8 else ''}")
        bad += 1
    return None if bad else out


def discover(incoming: Path, errors: list, warns: list):
    """-> {slot: [Path, ...]} from the top level of the incoming dir only; verifies INTAKE_LOG.csv hashes."""
    found = {}
    if not check_not_sealed(incoming, "incoming", errors):
        return found
    try:
        names = sorted(p for p in Path(incoming).iterdir() if p.is_file())
    except OSError as e:
        errors.append(f"incoming: cannot list {incoming}: {e}")
        return found
    log = None
    for p in names:
        if p.name == "INTAKE_LOG.csv":
            log = p
            continue
        m = FILE_RE.match(p.name)
        if not m:
            if p.name.startswith("P"):
                warns.append(f"incoming: ignoring {p.name} (not a P<n>-<A|B> file)")
            continue
        slot, kind, ext = m.groups()
        if ext == "md" and not kind:
            found.setdefault(slot, [])  # raw packet; its parsed copy is <slot>.from-md.csv
            continue
        found.setdefault(slot, []).append(p)
    if log is not None:
        text = read_text(log, "INTAKE_LOG.csv", errors)
        if text:
            for r in csv.DictReader(io.StringIO(text, newline="")):
                if r.get("corpus") != "priorart":
                    continue
                slot, filed, sha = r.get("sheet_slot", ""), r.get("filed_as", ""), (r.get("sha256") or "").lower()
                raw = Path(incoming) / Path(filed.replace("\\", "/")).name
                if not raw.is_file():
                    errors.append(f"INTAKE_LOG.csv: {slot} was filed as {raw.name} but the file is missing")
                elif hashlib.sha256(raw.read_bytes()).hexdigest() != sha:
                    errors.append(f"INTAKE_LOG.csv: {raw.name} no longer matches the sha256 logged at intake (edited after intake?)")
        logged = set()
        if text:
            logged = {r.get("sheet_slot") for r in csv.DictReader(io.StringIO(text, newline="")) if r.get("corpus") == "priorart"}
        for slot, files in found.items():
            if files and slot not in logged:
                warns.append(f"incoming: {slot} is not in INTAKE_LOG.csv (not taken in with labeller_intake)")
    return found


def load_labels(rowkeys, found, extra_sheets, errors, warns):
    """-> {slot: {item: (label, reason)}} for slots whose files all parsed and agree."""
    labels = {}
    sources = {slot: list(files) for slot, files in found.items() if files}
    for slot, path in extra_sheets:
        sources.setdefault(slot, []).append(Path(path))
    for slot in sorted(sources):
        if slot not in rowkeys:
            errors.append(f"{slot}: a file was supplied but there is no rowkey.json for it")
            continue
        parsed = []
        for path in sources[slot]:
            text = read_text(path, str(path.name), errors)
            if text is None:
                continue
            got = parse_sheet(text, slot, rowkeys[slot], f"{slot} ({path.name})", errors, warns)
            if got is not None:
                parsed.append((path.name, got))
        if not parsed:
            continue
        first_name, first = parsed[0]
        for name, got in parsed[1:]:
            diff = sorted(i for i in first if first[i][0] != got[i][0])
            if diff:
                errors.append(f"{slot}: {first_name} and {name} disagree on {len(diff)} item(s): {', '.join(diff[:8])}")
        labels[slot] = first
    return labels


def load_adjudication(path: Path, items, errors):
    data = load_json(path, "adjudication", errors)
    out = {}
    if data is None:
        return out
    if not isinstance(data, dict):
        errors.append("adjudication: expected an object item -> {label, reason}")
        return out
    for iid, v in data.items():
        if iid not in items:
            errors.append(f"adjudication: {iid} is not an item")
        elif not isinstance(v, dict) or v.get("label") not in VOCAB:
            errors.append(f"adjudication {iid}: label must be exactly one of {list(VOCAB)}")
        elif not str(v.get("reason", "")).strip():
            errors.append(f"adjudication {iid}: a written reason is required")
        else:
            out[iid] = (v["label"], str(v["reason"]).strip())
    return out


# ------------------------------------------------------------------ analysis

def cell_report(k: int, n: int, unclear: int):
    """Status and display for one proportion cell."""
    if n < COUNT_ONLY_BELOW:
        return {"k": k, "n": n, "unclear": unclear, "status": "count-only", "rate": None, "wilson95": None}
    if unclear / n > UNCLEAR_MAX:
        return {"k": k, "n": n, "unclear": unclear, "status": "inconclusive (more than 20% unclear)", "rate": None, "wilson95": None}
    return {"k": k, "n": n, "unclear": unclear, "status": "ok", "rate": k / n, "wilson95": wilson(k, n)}


def resolve_items(items, item_labels, adjud):
    """item_labels: {item: [labels]} -> resolved {item: (label, how)}, disputed [item]; adjudication only fills disputes."""
    resolved, disputed, used_adj = {}, [], set()
    for iid, labs in item_labels.items():
        if not labs:
            continue
        if len(set(labs)) == 1:
            resolved[iid] = (labs[0], "agreed")
        elif iid in adjud:
            resolved[iid] = (adjud[iid][0], "adjudicated")
            used_adj.add(iid)
        else:
            disputed.append(iid)
    return resolved, sorted(disputed), used_adj


def kind_cell(items, kind, resolved, disputed, universe):
    pool = sorted(i for i in universe if items[i]["kind"] == kind)
    got = {i: resolved[i][0] for i in pool if i in resolved}
    k = sum(1 for v in got.values() if v == "yes")
    unclear = sum(1 for v in got.values() if v == "unclear")
    rep = cell_report(k, len(got), unclear)
    judge_all = sum(1 for i in pool if items[i]["judge_yes"])
    judge_same = sum(1 for i in got if items[i]["judge_yes"])
    rep.update({
        "population": len(pool),
        "no": sum(1 for v in got.values() if v == "no"),
        "adjudicated": sum(1 for i in got if resolved[i][1] == "adjudicated"),
        "disputed": sum(1 for i in pool if i in disputed),
        "not_labelled": sum(1 for i in pool if i not in resolved and i not in disputed),
        "judge_labelled_all": {"k": judge_all, "n": len(pool), "wilson95": wilson(judge_all, len(pool))},
        "judge_labelled_same_items": {"k": judge_same, "n": len(got), "wilson95": wilson(judge_same, len(got))},
    })
    return rep


def analyse(items, rowkeys, labels, adjud=None):
    adjud = adjud or {}
    errors = []
    anchors, batches, nonanchor = structure(items, rowkeys, errors)
    if errors:
        raise Rejected(errors)
    unknown = sorted(set(adjud) - set(items))
    if unknown:
        raise Rejected([f"adjudication: {i} is not an item" for i in unknown])

    out_batches, complete, usable = {}, [], []
    pooled_pairs = []
    for n, sides in sorted(batches.items()):
        a, b = sides["A"], sides["B"]
        got = [s for s in (a, b) if s in labels]
        rec = {"batch": f"P{n}", "sheets": {"A": a in labels, "B": b in labels}}
        if len(got) == 2:
            pairs = [(labels[a][i][0], labels[b][i][0]) for i in sorted(nonanchor[a])]
            ck = cohen_kappa(pairs)
            rec.update({"status": "complete", "n": ck["n"], "agree": ck["agree"], "wilson95_agreement": wilson(ck["agree"], ck["n"]),
                        "kappa": ck["kappa"]})
            complete.append(n)
            pooled_pairs += pairs
            if ck["kappa"] is None:
                rec["verdict"] = "inconclusive (kappa undefined: no variation in the labels)"
            elif not kappa_ok(ck["kappa"]):
                rec["verdict"] = "inconclusive (kappa below 0.70)"
            else:
                rec["verdict"] = "ok"
                usable.append(n)
        elif len(got) == 1:
            rec.update({"status": "incomplete", "verdict": f"incomplete (only sheet {'A' if a in labels else 'B'} returned)"})
        else:
            rec.update({"status": "not returned", "verdict": "not returned"})
        out_batches[f"P{n}"] = rec

    pooled = cohen_kappa(pooled_pairs)
    pooled_rec = {"batches": [f"P{n}" for n in complete], "n": pooled["n"], "agree": pooled["agree"],
                  "wilson95_agreement": wilson(pooled["agree"], pooled["n"]), "kappa": pooled["kappa"]}
    if not complete:
        pooled_rec["verdict"] = "no complete batch yet"
    elif pooled["kappa"] is None:
        pooled_rec["verdict"] = "inconclusive (kappa undefined: no variation in the labels)"
    else:
        pooled_rec["verdict"] = "ok" if kappa_ok(pooled["kappa"]) else "inconclusive (kappa below 0.70)"

    # anchors: every returned sheet, whatever the batch status
    anchor_units, per_anchor = [], {}
    for iid in sorted(anchors):
        vals = []
        for slot, lab in sorted(labels.items()):
            for item, (l, _) in lab.items():
                if item == iid:
                    vals.append(l)
        anchor_units.append(vals)
        per_anchor[iid] = dict(sorted(Counter(vals).items()))
    ka = krippendorff_alpha_nominal(anchor_units)
    unanimous = sum(1 for v in anchor_units if len(v) >= 2 and len(set(v)) == 1)
    pairable = sum(1 for v in anchor_units if len(v) >= 2)
    if ka["alpha"] is None:
        a_verdict = "alpha undefined" + (" (no variation in the anchor labels)" if pairable else " (fewer than two sheets returned)")
    elif not kappa_ok(ka["alpha"]):
        a_verdict = "below 0.70"
    else:
        a_verdict = "at or above 0.70"
    anchor_rec = {"anchors": sorted(anchors), "sheets_returned": len(labels), "units_pairable": pairable,
                  "unanimous": unanimous, "alpha": ka["alpha"], "verdict": a_verdict,
                  "note": f"{len(anchors)} anchor units is below {COUNT_ONLY_BELOW}: counts only, no interval; alpha is descriptive",
                  "labels_per_anchor": per_anchor}

    def cells_for(batch_numbers, adj):
        slots = [s for n in batch_numbers for s in batches[n].values()]
        item_labels = {}
        for slot in slots:
            for item, (lab, _) in labels[slot].items():
                item_labels.setdefault(item, []).append(lab)
        universe = set(item_labels)
        resolved, disputed, used = resolve_items(items, item_labels, adj)
        return {"batches": [f"P{n}" for n in batch_numbers],
                "alarm_firings": kind_cell(items, "alarm", resolved, disputed, set(items)),
                "quiet_controls": kind_cell(items, "control", resolved, disputed, set(items)),
                "adjudications_used": sorted(used), "disputed": disputed}, universe, used

    main, _, used_main = cells_for(usable, adjud)
    desc, _, used_desc = cells_for(complete, adjud)
    unused = sorted(set(adjud) - used_main - used_desc)
    if unused:
        raise Rejected([f"adjudication: {i} is not a disputed item (adjudication only settles disagreements)" for i in unused])
    return {"label_status": "HUMAN-LABELLED second opinion; judge-labelled numbers shown beside, never pooled",
            "batches": out_batches, "pooled_kappa": pooled_rec, "anchors": anchor_rec,
            "cells": main, "cells_descriptive_all_complete_batches": desc}


# ------------------------------------------------------------------ output

def pct(x):
    return f"{100 * x:.1f}%"


def fmt_ci(ci):
    return f"[{100 * ci[0]:.1f}, {100 * ci[1]:.1f}]"


def fmt_prop(k, n, ci=True):
    if n == 0:
        return f"{k}/{n}"
    s = f"{k}/{n} = {pct(k / n)}"
    return s + (f" {fmt_ci(wilson(k, n))}" if ci else "")


def fmt_kappa(k):
    return "undefined" if k is None else f"{k:.3f}"


def fmt_cell(label, c):
    head = f"  {label}: humans yes {c['k']}/{c['n']}"
    if c["status"] == "ok":
        head += f" = {pct(c['rate'])} {fmt_ci(c['wilson95'])}"
    else:
        head += f"  [{c['status'].upper()}: no rate shown]"
    head += f"  (no {c['no']}, unclear {c['unclear']}"
    if c["adjudicated"]:
        head += f", adjudicated {c['adjudicated']}"
    head += ")"
    jl, js = c["judge_labelled_all"], c["judge_labelled_same_items"]
    lines = [head,
             f"      judge-labelled, all {jl['n']}: {fmt_prop(jl['k'], jl['n'])}   judge-labelled, same {js['n']} items: {fmt_prop(js['k'], js['n'])}   (never pooled with the humans)",
             f"      population {c['population']}; disputed {c['disputed']} (out of n until adjudicated); not yet labelled {c['not_labelled']}"]
    return lines


def render(res, warns):
    L = [f"LABEL STATUS: {res['label_status']}", ""]
    L.append("(a) AGREEMENT between the two labellers of each batch (non-anchor rows; Cohen's kappa, observed agreement k/n with Wilson 95%)")
    for name, b in res["batches"].items():
        if b["status"] == "complete":
            L.append(f"  {name}: kappa {fmt_kappa(b['kappa'])}, agreement {fmt_prop(b['agree'], b['n'])}  -> {b['verdict'].upper()}")
        else:
            L.append(f"  {name}: {b['verdict'].upper()}")
    p = res["pooled_kappa"]
    if p["n"]:
        L.append(f"  pooled over {', '.join(p['batches'])}: kappa {fmt_kappa(p['kappa'])}, agreement {fmt_prop(p['agree'], p['n'])}  -> {p['verdict'].upper()}")
    else:
        L.append(f"  pooled: {p['verdict'].upper()}")
    a = res["anchors"]
    alpha = "n/a" if a["alpha"] is None else f"{a['alpha']:.3f}"
    L.append(f"  anchors ({', '.join(a['anchors'])}) across {a['sheets_returned']} returned sheet(s): Krippendorff alpha {alpha}; "
             f"unanimous {a['unanimous']}/{a['units_pairable']} anchors (count only)  -> {a['verdict'].upper()}")
    L.append("")
    c = res["cells"]
    L.append(f"(b) ALARM FIRINGS and (c) QUIET CONTROLS, from batches complete with kappa >= 0.70: {', '.join(c['batches']) or 'none yet'}")
    L += fmt_cell("(b) alarm firings", c["alarm_firings"]) + fmt_cell("(c) quiet controls", c["quiet_controls"])
    if c["disputed"]:
        L.append(f"  disputed items awaiting a written adjudication: {', '.join(c['disputed'])}")
    d = res["cells_descriptive_all_complete_batches"]
    L.append("")
    L.append(f"DESCRIPTIVE ONLY (every complete batch, inconclusive ones included; not for any claim): {', '.join(d['batches']) or 'none yet'}")
    for label, key in (("(b) alarm firings", "alarm_firings"), ("(c) quiet controls", "quiet_controls")):
        x = d[key]
        L.append(f"  {label}: humans yes {x['k']}/{x['n']} (unclear {x['unclear']}, disputed {x['disputed']})")
    if warns:
        L.append("")
        L += [f"warning: {w}" for w in warns]
    return "\n".join(L)


# ------------------------------------------------------------------ cli

def check_round_pairs(path: Path, items, errors):
    data = load_json(path, "round-pairs", errors)
    if data is None:
        return
    try:
        cell = data["pooled_by_group"]["v1-fresh"]["cells"]["warning_precision"]
        k, n = cell["k"], cell["n"]
    except (KeyError, TypeError):
        errors.append("round-pairs: pooled_by_group.v1-fresh.cells.warning_precision.k/n not found")
        return
    jk = sum(1 for x in items.values() if x["kind"] == "alarm" and x["judge_yes"])
    jn = sum(1 for x in items.values() if x["kind"] == "alarm")
    if (jk, jn) != (k, n):
        errors.append(f"round-pairs: judge-labelled warning precision is {k}/{n} there but items.json gives {jk}/{jn}")


def run(argv, out=None, err=None):
    out, err = out or sys.stdout, err or sys.stderr
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--items", required=True)
    ap.add_argument("--batches", required=True)
    ap.add_argument("--incoming")
    ap.add_argument("--sheet", action="append", default=[], metavar="SLOT=FILE")
    ap.add_argument("--adjudication")
    ap.add_argument("--round-pairs", help="optional: cross-check the judge-labelled 43/48 (read only)")
    ap.add_argument("--json", help="also write the result as JSON")
    a = ap.parse_args(argv)
    if not a.incoming and not a.sheet:
        ap.error("give --incoming and/or --sheet")
    errors, warns = [], []
    extra = []
    for s in a.sheet:
        slot, _, path = s.partition("=")
        if not SLOT_RE.match(slot) or not path:
            ap.error(f"--sheet wants SLOT=FILE with SLOT like P1-A, got {s!r}")
        extra.append((slot, path))
    items = load_items(Path(a.items), errors)
    rowkeys = load_rowkeys(Path(a.batches), errors)
    found = discover(Path(a.incoming), errors, warns) if a.incoming else {}
    if a.round_pairs and items:
        check_round_pairs(Path(a.round_pairs), items, errors)
    adjud = load_adjudication(Path(a.adjudication), items, errors) if a.adjudication else {}
    labels = load_labels(rowkeys, found, extra, errors, warns) if rowkeys else {}
    res = None
    if not errors:
        try:
            res = analyse(items, rowkeys, labels, adjud)
        except Rejected as e:
            errors += e.errors
    if errors:
        print("REJECTED. Nothing was scored. Nothing was repaired. Fix these and run again:", file=err)
        for e in errors:
            print(f"  - {e}", file=err)
        return 2
    n_alarm = sum(1 for x in items.values() if x["kind"] == "alarm")
    n_ctrl = len(items) - n_alarm
    if (n_alarm, n_ctrl) != (48, 48):
        warns.append(f"items.json has {n_alarm} alarm firings and {n_ctrl} controls; Round 1 expects 48 and 48")
    print(render(res, warns), file=out)
    if a.json:
        Path(a.json).write_text(json.dumps(res, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="")
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
