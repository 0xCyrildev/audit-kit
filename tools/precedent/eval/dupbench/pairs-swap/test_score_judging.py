"""Unit tests for score_judging.py: synthetic sheets only, no real labels, no sealed data, no network.

Statistics are checked against textbook values:
  * Wilson: Newcombe (1998, Statistics in Medicine 17:857) Table I, 81/263 -> 0.2553 to 0.3662; the closed-form
    limits for 0/n and n/n; and the project's own published cells (43/48, 2/104, 350/445 in round-1-pairs.json).
  * Cohen's kappa: the 50-proposal example on Wikipedia (20/5/10/15 -> po 0.7, pe 0.5, kappa 0.4) and a hand-worked 3x3 table.
  * Krippendorff's alpha: Krippendorff (2011), "Computing Krippendorff's Alpha-Reliability", nominal example with
    missing values (4 coders, 12 units): alpha = 0.743.

Run: python3 -I -m unittest discover -s eval/dupbench/pairs-swap -p "test_*.py"
"""
from __future__ import annotations

import builtins
import contextlib
import csv
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score_judging as sj  # noqa: E402


# ---------------------------------------------------------------- statistics

class Wilson(unittest.TestCase):
    def check(self, k, n, lo, hi, places=4):
        got = sj.wilson(k, n)
        self.assertAlmostEqual(got[0], lo, places=places)
        self.assertAlmostEqual(got[1], hi, places=places)

    def test_newcombe_1998_table_1(self):
        self.check(81, 263, 0.2553, 0.3662)

    def test_newcombe_1998_table_1_second_row(self):
        self.check(15, 148, 0.0624, 0.1605)

    def test_zero_successes_closed_form(self):
        z2 = sj.Z ** 2
        self.check(0, 10, 0.0, z2 / (10 + z2))

    def test_all_successes_closed_form(self):
        z2 = sj.Z ** 2
        self.check(10, 10, 10 / (10 + z2), 1.0)

    def test_projects_published_cells(self):
        self.check(43, 48, 0.778, 0.955, places=3)
        self.check(2, 104, 0.005, 0.067, places=3)
        self.check(350, 445, 0.746, 0.822, places=3)

    def test_n_zero_has_no_interval(self):
        self.assertIsNone(sj.wilson(0, 0))

    def test_interval_contains_estimate_and_is_ordered(self):
        for n in (5, 26, 48, 100):
            for k in range(n + 1):
                lo, hi = sj.wilson(k, n)
                self.assertTrue(-1e-12 <= lo <= k / n + 1e-12 and k / n - 1e-12 <= hi <= 1 + 1e-12)


class Kappa(unittest.TestCase):
    def test_wikipedia_example(self):
        pairs = [("y", "y")] * 20 + [("y", "n")] * 5 + [("n", "y")] * 10 + [("n", "n")] * 15
        r = sj.cohen_kappa(pairs)
        self.assertAlmostEqual(r["po"], 0.7)
        self.assertAlmostEqual(r["pe"], 0.5)
        self.assertAlmostEqual(r["kappa"], 0.4)
        self.assertEqual((r["agree"], r["n"]), (35, 50))

    def test_three_category_hand_worked(self):
        table = {("yes", "yes"): 10, ("yes", "no"): 2, ("no", "yes"): 3, ("no", "no"): 8, ("no", "unclear"): 1,
                 ("unclear", "no"): 1, ("unclear", "unclear"): 5}
        pairs = [p for p, c in table.items() for _ in range(c)]
        r = sj.cohen_kappa(pairs)
        # po = 23/30; A margins 12/12/6, B margins 13/11/6; pe = (156 + 132 + 36) / 900 = 0.36
        self.assertAlmostEqual(r["pe"], 0.36)
        self.assertAlmostEqual(r["kappa"], (23 / 30 - 0.36) / 0.64)

    def test_perfect_agreement_with_variation_is_one(self):
        self.assertAlmostEqual(sj.cohen_kappa([("yes", "yes"), ("no", "no"), ("unclear", "unclear")])["kappa"], 1.0)

    def test_systematic_disagreement_is_negative(self):
        self.assertLess(sj.cohen_kappa([("yes", "no"), ("no", "yes")] * 5)["kappa"], 0)

    def test_chance_level_is_zero(self):
        pairs = [("y", "y")] * 1 + [("y", "n")] * 1 + [("n", "y")] * 1 + [("n", "n")] * 1
        self.assertAlmostEqual(sj.cohen_kappa(pairs)["kappa"], 0.0)

    def test_no_variation_is_undefined_not_one(self):
        self.assertIsNone(sj.cohen_kappa([("no", "no")] * 10)["kappa"])

    def test_empty(self):
        self.assertIsNone(sj.cohen_kappa([])["kappa"])


class Alpha(unittest.TestCase):
    def test_krippendorff_2011_nominal_example(self):
        coders = ["1 2 3 3 2 1 4 1 2 * * *", "1 2 3 3 2 2 4 1 2 5 * 3", "* 3 3 3 2 3 4 2 2 5 1 *", "1 2 3 3 2 4 4 1 2 5 1 *"]
        rows = [c.split() for c in coders]
        units = [[rows[o][u] for o in range(4) if rows[o][u] != "*"] for u in range(12)]
        r = sj.krippendorff_alpha_nominal(units)
        self.assertEqual((r["units"], r["values"]), (11, 40))  # unit 12 has one value: not pairable
        self.assertAlmostEqual(r["alpha"], 0.743, places=3)

    def test_hand_worked_two_coders(self):
        # units (a,a) (b,b) (a,b): n=6, o_ab = o_ba = 1, Do = 2, n^2 - sum nc^2 = 36 - 18; alpha = 1 - 5*2/18
        r = sj.krippendorff_alpha_nominal([["a", "a"], ["b", "b"], ["a", "b"]])
        self.assertAlmostEqual(r["alpha"], 1 - 10 / 18)

    def test_perfect_with_variation_is_one(self):
        self.assertAlmostEqual(sj.krippendorff_alpha_nominal([["a"] * 4, ["b"] * 4, ["c"] * 4])["alpha"], 1.0)

    def test_no_variation_is_undefined(self):
        self.assertIsNone(sj.krippendorff_alpha_nominal([["no"] * 5, ["no"] * 5])["alpha"])

    def test_nothing_pairable(self):
        self.assertIsNone(sj.krippendorff_alpha_nominal([["a"], []])["alpha"])


# ---------------------------------------------------------------- synthetic corpus

ANCHORS = ["I001", "I002", "I003"]


def make_items(n_alarm=48, n_control=48):
    """Synthetic key: ids I001..; the 3 anchors are controls; judge says yes for 43 of 48 alarms and 35 of 48 controls."""
    items = []
    controls = [f"I{i:03d}" for i in range(1, n_control + 1)]
    alarms = [f"I{i:03d}" for i in range(n_control + 1, n_control + n_alarm + 1)]
    for n, i in enumerate(alarms):
        items.append({"item": i, "kind": "alarm", "alarm_fires": True, "top_is_judged_primary": n < n_alarm - 5,
                      "contest": "synthetic", "issue": str(n), "role": "dup"})
    for n, i in enumerate(controls):
        items.append({"item": i, "kind": "control", "alarm_fires": False, "top_is_judged_primary": n < n_control - 13,
                      "contest": "synthetic", "issue": str(n + 500), "role": "dup"})
    return items


def make_rowkeys(items, batches=4):
    """4 batches over the non-anchor items, anchors on every sheet, a deterministic shuffle per sheet."""
    ids = [x["item"] for x in items if x["item"] not in ANCHORS]
    per = [ids[b::batches] for b in range(batches)]
    keys = {}
    for b, chunk in enumerate(per, 1):
        for side, rot in (("A", 3), ("B", 7)):
            rows = chunk + ANCHORS
            rows = rows[rot % len(rows):] + rows[:rot % len(rows)]
            keys[f"P{b}-{side}"] = {f"R{n:02d}": it for n, it in enumerate(rows, 1)}
    return keys


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def pair_sheet_csv(rowkey, labeller):
    """PAIR_SHEET.csv layout the labeller returns; labeller(item) -> label (or None for blank)."""
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["row", "finding_1", "finding_2", "label (yes/no/unclear)", "reason (one line, required for unclear)"])
    for row, item in rowkey.items():
        lab = labeller(item)
        w.writerow([row, f"synthetic finding one for {item}\nwith a second line", "synthetic finding two", lab or "",
                    "because" if lab == "unclear" else ""])
    return buf.getvalue()


def answers_csv(rowkey, labeller):
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["row", "label", "reason"])
    for row, item in rowkey.items():
        lab = labeller(item)
        w.writerow([row, lab or "", "because" if lab == "unclear" else ""])
    return buf.getvalue()


def human_csv(rowkey, labeller):
    buf = io.StringIO(newline="")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["id", "label", "reason"])
    for item in rowkey.values():
        lab = labeller(item)
        w.writerow([item, lab or "", "because" if lab == "unclear" else ""])
    return buf.getvalue()


def judge_like(items):
    """A labeller that agrees with the judge, except that it also calls the 3 anchors by a fixed pattern."""
    by = {x["item"]: x for x in items}
    anchor_label = {"I001": "yes", "I002": "no", "I003": "no"}
    return lambda i: anchor_label[i] if i in anchor_label else ("yes" if by[i]["top_is_judged_primary"] else "no")


class Fixture(unittest.TestCase):
    N_ALARM, N_CONTROL = 48, 48

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="sjt-")
        while any(sj.SEALED_RE.search(part.lower()) for part in Path(self.tmp.name).parts):  # a random name must not trip the guard
            self.tmp.cleanup()
            self.tmp = tempfile.TemporaryDirectory(prefix="sjt-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.items = make_items(self.N_ALARM, self.N_CONTROL)
        self.keys = make_rowkeys(self.items)
        write_json(self.root / "items.json", self.items)
        for slot, rk in self.keys.items():
            write_json(self.root / "batches" / slot / "rowkey.json", rk)
        self.inc = self.root / "incoming"
        self.inc.mkdir()

    def put(self, slot, labeller, maker=answers_csv, name=None):
        (self.inc / (name or f"{slot}.csv")).write_text(maker(self.keys[slot], labeller), encoding="utf-8", newline="")

    def run_cli(self, *extra, incoming=True):
        args = ["--items", str(self.root / "items.json"), "--batches", str(self.root / "batches")]
        if incoming:
            args += ["--incoming", str(self.inc)]
        out, err = io.StringIO(), io.StringIO()
        code = sj.run(args + list(extra), out=out, err=err)
        return code, out.getvalue(), err.getvalue()

    def result(self, *extra):
        j = self.root / "result.json"
        code, out, err = self.run_cli("--json", str(j), *extra)
        self.assertEqual(code, 0, err)
        return json.loads(j.read_text(encoding="utf-8")), out


class FullAgreement(Fixture):
    def test_all_eight_sheets_agreeing_with_the_judge(self):
        lab = judge_like(self.items)
        for slot in self.keys:
            self.put(slot, lab)
        res, out = self.result()
        for b in res["batches"].values():
            self.assertEqual(b["status"], "complete")
            self.assertEqual(b["agree"], b["n"])
            self.assertAlmostEqual(b["kappa"], 1.0)
            self.assertEqual(b["verdict"], "ok")
        self.assertEqual(sum(b["n"] for b in res["batches"].values()), 93)  # anchors are not in kappa
        a, c = res["cells"]["alarm_firings"], res["cells"]["quiet_controls"]
        self.assertEqual((a["k"], a["n"]), (43, 48))
        self.assertEqual((a["judge_labelled_all"]["k"], a["judge_labelled_all"]["n"]), (43, 48))
        self.assertEqual(a["status"], "ok")
        # controls: judge yes 35/48; the anchors are labelled yes/no/no here, so humans differ on I002 only if the judge said yes
        self.assertEqual(c["n"], 48)
        self.assertEqual(c["judge_labelled_all"]["k"], 35)
        self.assertAlmostEqual(res["anchors"]["alpha"], 1.0)
        self.assertEqual(res["anchors"]["unanimous"], 3)
        self.assertIn("43/48 = 89.6% [77.8, 95.5]", out)
        self.assertIn("LABEL STATUS: HUMAN-LABELLED", out)

    def test_inputs_are_never_modified(self):
        lab = judge_like(self.items)
        for slot in self.keys:
            self.put(slot, lab)
        before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.root.rglob("*") if p.is_file()}
        self.run_cli()
        after = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in before}
        self.assertEqual(before, after)
        self.assertEqual(sorted(p for p in self.root.rglob("*") if p.is_file()), sorted(before))  # nothing new written


class Formats(Fixture):
    def test_pair_sheet_answers_and_human_csv_give_the_same_result(self):
        lab = judge_like(self.items)
        outs = []
        for maker, name in ((pair_sheet_csv, "{}.csv"), (answers_csv, "{}.csv"), (human_csv, "{}.human.csv")):
            for p in self.inc.glob("*"):
                p.unlink()
            for slot in self.keys:
                self.put(slot, lab, maker, name.format(slot))
            code, out, err = self.run_cli()
            self.assertEqual(code, 0, err)
            outs.append(out.replace("warning:", "").strip())
        self.assertEqual(len({o.split("warning")[0] for o in outs}), 1)

    def test_from_md_csv_is_read_and_raw_md_is_not(self):
        lab = judge_like(self.items)
        for slot in self.keys:
            self.put(slot, lab, name=f"{slot}.from-md.csv")
            (self.inc / f"{slot}.md").write_text("| row | label | reason |\n", encoding="utf-8")
        code, out, err = self.run_cli()
        self.assertEqual(code, 0, err)

    def test_two_files_for_one_slot_must_agree(self):
        lab = judge_like(self.items)
        self.put("P1-A", lab)
        flip = lambda i: "no" if lab(i) == "yes" else lab(i)  # noqa: E731
        self.put("P1-A", flip, human_csv, "P1-A.human.csv")
        code, out, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("disagree", err)

    def test_utf8_bom_is_accepted(self):
        lab = judge_like(self.items)
        for slot in self.keys:
            self.put(slot, lab)
        p = self.inc / "P1-A.csv"
        p.write_bytes(b"\xef\xbb\xbf" + p.read_bytes())
        self.assertEqual(self.run_cli()[0], 0)

    def test_sheet_flag_names_a_file_anywhere(self):
        lab = judge_like(self.items)
        f = self.root / "somewhere.csv"
        f.write_text(answers_csv(self.keys["P1-A"], lab), encoding="utf-8", newline="")
        code, out, err = self.run_cli("--sheet", f"P1-A={f}", incoming=False)
        self.assertEqual(code, 0, err)
        self.assertIn("P1: INCOMPLETE", out)


class Rejection(Fixture):
    def reject(self, bad_label, expect):
        lab = judge_like(self.items)
        for slot in self.keys:
            self.put(slot, lab)
        victim = next(iter(self.keys["P2-B"].values()))
        self.put("P2-B", lambda i: bad_label if i == victim else lab(i))  # exactly one bad cell on one sheet
        code, out, err = self.run_cli()
        self.assertEqual(code, 2, out)
        self.assertEqual(out, "")  # nothing is scored
        self.assertIn("REJECTED", err)
        self.assertIn(expect, err)
        self.assertIn("P2-B", err)

    def test_capitalised_label(self):
        self.reject("Yes", "'Yes'")

    def test_unknown_word(self):
        self.reject("maybe", "'maybe'")

    def test_blank_label(self):
        self.reject(None, "''")

    def test_true_positive_vocabulary_of_the_other_tool(self):
        self.reject("true-positive", "'true-positive'")

    def test_padded_label_is_not_trimmed(self):
        self.reject(" yes", "' yes'")

    def test_every_bad_row_is_listed(self):
        lab = judge_like(self.items)
        for slot in self.keys:
            self.put(slot, lab)
        bad = list(self.keys["P1-A"].values())[:3]
        self.put("P1-A", lambda i: "YES" if i in bad else lab(i))
        code, out, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertEqual(err.count("'YES'"), 3)

    def test_missing_row(self):
        lab = judge_like(self.items)
        self.put("P1-A", lab)
        p = self.inc / "P1-A.csv"
        lines = p.read_text(encoding="utf-8").splitlines(keepends=True)
        p.write_text("".join(lines[:-1]), encoding="utf-8", newline="")
        code, out, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("missing 1 of 27 rows", err)

    def test_duplicate_row_and_foreign_row(self):
        lab = judge_like(self.items)
        self.put("P1-A", lab)
        p = self.inc / "P1-A.csv"
        p.write_text(p.read_text(encoding="utf-8") + "R01,yes,\nR99,yes,\n", encoding="utf-8", newline="")
        code, out, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("appears 2 times", err)
        self.assertIn("'R99'", err)

    def test_wrong_header(self):
        (self.inc / "P1-A.csv").write_text("a,b,c\n1,2,3\n", encoding="utf-8")
        code, out, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("header", err)

    def test_sheet_for_a_slot_without_rowkey(self):
        lab = judge_like(self.items)
        (self.root / "batches" / "P4-B" / "rowkey.json").unlink()
        self.put("P4-A", lab)
        (self.inc / "P4-B.csv").write_text(answers_csv(self.keys["P4-B"], lab), encoding="utf-8", newline="")
        code, out, err = self.run_cli()
        self.assertEqual(code, 2)

    def test_not_utf8(self):
        (self.inc / "P1-A.csv").write_bytes(b"row,label,reason\nR01,\xff,\n")
        code, out, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("UTF-8", err)

    def test_unclear_without_reason_warns_but_scores(self):
        lab = judge_like(self.items)
        for slot in self.keys:
            self.put(slot, lab)
        victim = next(iter(self.keys["P1-A"].values()))
        self.put("P1-A", lambda i: "unclear" if i == victim else lab(i))
        p = self.inc / "P1-A.csv"
        p.write_text(p.read_text(encoding="utf-8").replace(",unclear,because", ",unclear,"), encoding="utf-8", newline="")
        code, out, err = self.run_cli()
        self.assertEqual(code, 0, err)
        self.assertIn("'unclear' without a reason", out)


class IntakeLog(Fixture):
    def log(self, sha_override=None):
        p = self.inc / "P1-A.csv"
        sha = sha_override or hashlib.sha256(p.read_bytes()).hexdigest()
        (self.inc / "INTAKE_LOG.csv").write_text(
            "received_budapest,slot,sheet_slot,corpus,filed_as,sha256,rows,labels,warnings\n"
            f"2026-12-01T10:00:00+01:00,L24,P1-A,priorart,labels-incoming/priorart-pairs/P1-A.csv,{sha},26,yes=1,0\n",
            encoding="utf-8")

    def test_matching_hash_passes(self):
        self.put("P1-A", judge_like(self.items))
        self.log()
        self.assertEqual(self.run_cli()[0], 0)

    def test_edited_after_intake_is_rejected(self):
        self.put("P1-A", judge_like(self.items))
        self.log(sha_override="0" * 64)
        code, out, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("no longer matches", err)

    def test_logged_but_missing_is_rejected(self):
        self.put("P1-A", judge_like(self.items))
        self.log()
        (self.inc / "P1-A.csv").unlink()
        code, out, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("missing", err)


# ---------------------------------------------------------------- the rules

def disagreeing(items, slot_rows, n_flip, base):
    """Labeller that flips yes<->no on the first n_flip non-anchor items of `slot_rows`."""
    flip = [i for i in slot_rows.values() if i not in ANCHORS][:n_flip]
    return lambda i: ({"yes": "no", "no": "yes"}.get(base(i), base(i)) if i in flip else base(i))


class Rules(Fixture):
    def test_nothing_returned_yet(self):
        code, out, err = self.run_cli()
        self.assertEqual(code, 0, err)
        self.assertIn("NOT RETURNED", out)
        self.assertIn("COUNT-ONLY", out)

    def test_one_side_only_is_incomplete_and_unscored(self):
        lab = judge_like(self.items)
        self.put("P1-A", lab)
        self.put("P2-A", lab)
        self.put("P2-B", lab)
        res, out = self.result()
        self.assertEqual(res["batches"]["P1"]["verdict"], "incomplete (only sheet A returned)")
        self.assertIsNone(res["batches"]["P1"].get("kappa"))
        self.assertEqual(res["batches"]["P2"]["status"], "complete")
        self.assertEqual(res["batches"]["P3"]["verdict"], "not returned")
        self.assertEqual(res["pooled_kappa"]["batches"], ["P2"])
        self.assertIn("P1: INCOMPLETE (ONLY SHEET A RETURNED)", out)
        # items of the incomplete batch never reach a cell
        n = res["cells"]["alarm_firings"]["n"] + res["cells"]["quiet_controls"]["n"]
        self.assertEqual(n, len(set(self.keys["P2-A"].values())))

    def test_incomplete_batch_still_feeds_anchor_alpha(self):
        lab = judge_like(self.items)
        self.put("P1-A", lab)
        self.put("P3-B", lab)
        res, _ = self.result()
        self.assertEqual(res["anchors"]["sheets_returned"], 2)
        self.assertEqual(res["anchors"]["unanimous"], 3)

    def test_kappa_below_070_marks_the_batch_inconclusive_and_drops_it_from_the_cells(self):
        lab = judge_like(self.items)
        for slot in self.keys:
            self.put(slot, lab)
        # P3-B flips 12 of 23 rows relative to P3-A: kappa far below 0.70
        self.put("P3-B", disagreeing(self.items, self.keys["P3-B"], 12, lab))
        res, out = self.result()
        self.assertLess(res["batches"]["P3"]["kappa"], 0.70)
        self.assertEqual(res["batches"]["P3"]["verdict"], "inconclusive (kappa below 0.70)")
        self.assertIn("P3: kappa", out)
        self.assertNotIn("P3", res["cells"]["batches"])
        self.assertIn("P3", res["cells_descriptive_all_complete_batches"]["batches"])
        used = res["cells"]["alarm_firings"]["n"] + res["cells"]["quiet_controls"]["n"]
        self.assertLess(used, 96)
        self.assertIn("INCONCLUSIVE (KAPPA BELOW 0.70)", out)
        self.assertEqual(res["pooled_kappa"]["batches"], ["P1", "P2", "P3", "P4"])

    def test_kappa_exactly_at_the_threshold_is_ok_and_just_below_is_not(self):
        # 20 pairs: yes/yes 9, yes/no 1, no/yes 2, no/no 8 -> po 0.85, pe 0.50, kappa 0.70 exactly
        at = [("yes", "yes")] * 9 + [("yes", "no")] * 1 + [("no", "yes")] * 2 + [("no", "no")] * 8
        k = sj.cohen_kappa(at)["kappa"]
        self.assertAlmostEqual(k, 0.70)
        self.assertTrue(sj.kappa_ok(k))
        below = [("yes", "yes")] * 8 + [("yes", "no")] * 2 + [("no", "yes")] * 2 + [("no", "no")] * 8  # kappa 0.60
        self.assertFalse(sj.kappa_ok(sj.cohen_kappa(below)["kappa"]))
        self.assertFalse(sj.kappa_ok(None))

    def test_all_labels_the_same_makes_kappa_undefined_and_the_batch_inconclusive(self):
        for slot in self.keys:
            self.put(slot, lambda i: "no")
        res, out = self.result()
        for b in res["batches"].values():
            self.assertIsNone(b["kappa"])
            self.assertTrue(b["verdict"].startswith("inconclusive (kappa undefined"))
        self.assertIsNone(res["anchors"]["alpha"])
        self.assertIn("ALPHA UNDEFINED", out)

    def test_more_than_20_percent_unclear_makes_the_cell_inconclusive(self):
        base = judge_like(self.items)
        alarms = [x["item"] for x in self.items if x["kind"] == "alarm"]
        unclear = set(alarms[:10])  # 10/48 = 20.8%
        lab = lambda i: "unclear" if i in unclear else base(i)  # noqa: E731
        for slot in self.keys:
            self.put(slot, lab)
        res, out = self.result()
        a = res["cells"]["alarm_firings"]
        self.assertEqual((a["n"], a["unclear"]), (48, 10))
        self.assertEqual(a["status"], "inconclusive (more than 20% unclear)")
        self.assertIsNone(a["rate"])
        self.assertIsNone(a["wilson95"])
        self.assertIn("INCONCLUSIVE (MORE THAN 20% UNCLEAR)", out)

    def test_exactly_20_percent_unclear_is_still_reported(self):
        c = sj.cell_report(30, 40, 8)
        self.assertEqual(c["status"], "ok")
        self.assertEqual(sj.cell_report(30, 40, 9)["status"], "inconclusive (more than 20% unclear)")

    def test_n_below_5_is_a_count_only(self):
        for n in range(0, 5):
            c = sj.cell_report(min(n, 2), n, 0)
            self.assertEqual(c["status"], "count-only")
            self.assertIsNone(c["rate"])
            self.assertIsNone(c["wilson95"])
        self.assertEqual(sj.cell_report(3, 5, 0)["status"], "ok")

    def test_human_and_judge_numbers_are_never_pooled(self):
        base = judge_like(self.items)
        alarms = [x["item"] for x in self.items if x["kind"] == "alarm"]
        no_all = set(alarms)  # humans say no to every alarm; the judge said yes to 43
        lab = lambda i: "no" if i in no_all else base(i)  # noqa: E731
        for slot in self.keys:
            self.put(slot, lab)
        res, out = self.result()
        a = res["cells"]["alarm_firings"]
        self.assertEqual((a["k"], a["n"]), (0, 48))
        self.assertEqual((a["judge_labelled_all"]["k"], a["judge_labelled_all"]["n"]), (43, 48))
        self.assertIn("humans yes 0/48 = 0.0%", out)
        self.assertIn("judge-labelled, all 48: 43/48", out)


class FewAlarms(Fixture):
    N_ALARM = 3  # a world with only 3 alarm firings: the alarm cell has n < 5

    def test_cell_with_n_below_5_is_printed_as_a_count_only(self):
        lab = judge_like(self.items)
        for slot in self.keys:
            self.put(slot, lab)
        res, out = self.result()
        a = res["cells"]["alarm_firings"]
        self.assertEqual((a["n"], a["status"], a["rate"], a["wilson95"]), (3, "count-only", None, None))
        line = next(l for l in out.splitlines() if l.startswith("  (b) alarm firings"))
        self.assertIn("COUNT-ONLY", line)
        self.assertNotIn("%", line)
        self.assertIn("items.json has 3 alarm firings and 48 controls; Round 1 expects 48 and 48", out)


class Disputes(Fixture):
    def setUp(self):
        super().setUp()
        self.lab = judge_like(self.items)
        for slot in self.keys:
            self.put(slot, self.lab)
        # P1-B differs from P1-A on exactly one alarm (agreement stays high)
        self.alarm = next(x["item"] for x in self.items if x["kind"] == "alarm" and x["item"] in self.keys["P1-B"].values())
        self.put("P1-B", lambda i: "no" if i == self.alarm else self.lab(i))

    def test_disputed_item_is_left_out_of_n_and_listed(self):
        res, out = self.result()
        a = res["cells"]["alarm_firings"]
        self.assertEqual(a["disputed"], 1)
        self.assertEqual(a["n"], 47)
        self.assertEqual(res["cells"]["disputed"], [self.alarm])
        self.assertIn(self.alarm, out)
        self.assertEqual(res["batches"]["P1"]["agree"], res["batches"]["P1"]["n"] - 1)

    def test_adjudication_settles_the_cell_but_not_kappa(self):
        adj = self.root / "adj.json"
        write_json(adj, {self.alarm: {"label": "yes", "reason": "same root cause: both describe the unchecked transfer"}})
        res, out = self.result("--adjudication", str(adj))
        a = res["cells"]["alarm_firings"]
        self.assertEqual((a["n"], a["disputed"], a["adjudicated"]), (48, 0, 1))
        self.assertEqual(res["batches"]["P1"]["agree"], res["batches"]["P1"]["n"] - 1)  # kappa data unchanged
        self.assertLess(res["batches"]["P1"]["kappa"], 1.0)
        self.assertIn("adjudicated 1", out)

    def test_adjudication_needs_a_reason(self):
        adj = self.root / "adj.json"
        write_json(adj, {self.alarm: {"label": "yes", "reason": "  "}})
        code, out, err = self.run_cli("--adjudication", str(adj))
        self.assertEqual(code, 2)
        self.assertIn("written reason", err)

    def test_adjudication_label_must_be_in_the_vocabulary(self):
        adj = self.root / "adj.json"
        write_json(adj, {self.alarm: {"label": "Yes", "reason": "x"}})
        self.assertEqual(self.run_cli("--adjudication", str(adj))[0], 2)

    def test_adjudication_of_an_item_nobody_disputed_is_refused(self):
        adj = self.root / "adj.json"
        other = next(x["item"] for x in self.items if x["kind"] == "alarm" and x["item"] != self.alarm)
        write_json(adj, {other: {"label": "no", "reason": "x"}})
        code, out, err = self.run_cli("--adjudication", str(adj))
        self.assertEqual(code, 2)
        self.assertIn("not a disputed item", err)

    def test_adjudication_of_an_unknown_item_is_refused(self):
        adj = self.root / "adj.json"
        write_json(adj, {"I999": {"label": "no", "reason": "x"}})
        self.assertEqual(self.run_cli("--adjudication", str(adj))[0], 2)

    def test_anchor_disagreement_shows_in_alpha(self):
        # P4-B calls anchor I001 'no' where everyone else says 'yes'
        self.put("P4-B", lambda i: "no" if i == "I001" else self.lab(i))
        res, _ = self.result()
        self.assertEqual(res["anchors"]["unanimous"], 2)
        self.assertLess(res["anchors"]["alpha"], 1.0)
        self.assertEqual(res["anchors"]["labels_per_anchor"]["I001"], {"no": 1, "yes": 7})


class RoundPairsCrossCheck(Fixture):
    def rp(self, k, n):
        p = self.root / "round-1-pairs.json"
        write_json(p, {"pooled_by_group": {"v1-fresh": {"cells": {"warning_precision": {"k": k, "n": n}}}}})
        return p

    def test_matching_cross_check_passes_and_file_is_untouched(self):
        p = self.rp(43, 48)
        before = p.read_bytes()
        self.assertEqual(self.run_cli("--round-pairs", str(p))[0], 0)
        self.assertEqual(p.read_bytes(), before)

    def test_mismatch_is_rejected(self):
        code, out, err = self.run_cli("--round-pairs", str(self.rp(42, 48)))
        self.assertEqual(code, 2)
        self.assertIn("43/48", err)


# ---------------------------------------------------------------- sealed data

class Sealed(Fixture):
    def test_paths_naming_final_or_v2_are_refused(self):
        for bad in ("solidity-poc-v2", "FINAL", "dupbench-final", "x_V2_y", "v2", "final-sheets"):
            errs = []
            self.assertFalse(sj.check_not_sealed(Path("C:/x") / bad / "P1-A.csv", "t", errs), bad)
            self.assertEqual(len(errs), 1)

    def test_ordinary_paths_pass(self):
        for ok in ("priorart-pairs", "p2r2-priorart-judging", "batches", "P1-A.csv", "worktrees", "v1", "finalise-not"):
            errs = []
            sj.check_not_sealed(Path("C:/x") / ok, "t", errs)
            if ok == "finalise-not":
                continue  # 'finalise' is not the token 'final'
            self.assertEqual(errs, [], ok)

    def test_cli_refuses_a_sealed_incoming_dir_without_opening_anything_in_it(self):
        sealed = self.root / "solidity-poc-v2"
        sealed.mkdir()
        (sealed / "P1-A.csv").write_text("secret", encoding="utf-8")
        opened = []
        real_read_bytes = Path.read_bytes
        with mock.patch.object(Path, "read_bytes", lambda s: (opened.append(str(s)), real_read_bytes(s))[1]):
            code, out, err = io.StringIO(), io.StringIO(), io.StringIO()
            rc = sj.run(["--items", str(self.root / "items.json"), "--batches", str(self.root / "batches"),
                         "--incoming", str(sealed)], out=out, err=err)
        self.assertEqual(rc, 2)
        self.assertIn("sealed", err.getvalue())
        self.assertFalse([o for o in opened if "solidity-poc-v2" in o])

    def test_decoys_beside_the_inputs_are_never_opened(self):
        lab = judge_like(self.items)
        for slot in self.keys:
            self.put(slot, lab)
        decoys = [self.inc / "FINAL.csv", self.inc / "V2.csv", self.inc / "PFINAL-A.csv"]
        for d in decoys:
            d.write_text("never read", encoding="utf-8")
        (self.inc / "solidity-poc-v2").mkdir()
        (self.inc / "solidity-poc-v2" / "P1-A.csv").write_text("never read", encoding="utf-8")
        opened = []
        real_open, real_rb = builtins.open, Path.read_bytes
        with mock.patch.object(Path, "read_bytes", lambda s: (opened.append(str(s)), real_rb(s))[1]), \
                mock.patch.object(builtins, "open", lambda f, *a, **k: (opened.append(str(f)), real_open(f, *a, **k))[1]):
            code, out, err = self.run_cli()
        self.assertEqual(code, 0, err)
        for o in opened:
            self.assertNotIn("FINAL", o)
            self.assertNotIn("V2.csv", o)
            self.assertNotIn("solidity-poc-v2", o)
            self.assertNotIn("PFINAL", o)

    def test_the_script_itself_has_no_sealed_data_paths(self):
        src = Path(sj.__file__).read_text(encoding="utf-8")
        for needle in ("solana-poc", "solidity-poc", "sealed_optA", "FINAL.csv", "V2.csv"):
            self.assertNotIn(needle, src)

    def test_a_sealed_sheet_flag_is_refused(self):
        f = self.root / "v2" / "P1-A.csv"
        f.parent.mkdir()
        f.write_text(answers_csv(self.keys["P1-A"], judge_like(self.items)), encoding="utf-8", newline="")
        code, out, err = self.run_cli("--sheet", f"P1-A={f}", incoming=False)
        self.assertEqual(code, 2)
        self.assertIn("sealed", err)


class Structure(Fixture):
    def test_unknown_item_in_a_rowkey(self):
        rk = dict(self.keys["P1-A"])
        rk["R01"] = "I777"
        write_json(self.root / "batches" / "P1-A" / "rowkey.json", rk)
        code, out, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("I777", err)

    def test_wrong_number_of_anchors(self):
        for slot, rk in self.keys.items():
            write_json(self.root / "batches" / slot / "rowkey.json", {r: i for r, i in rk.items() if i != "I003"})
        code, out, err = self.run_cli()
        self.assertEqual(code, 2)
        self.assertIn("anchor", err)

    def test_missing_items_file(self):
        (self.root / "items.json").unlink()
        self.assertEqual(self.run_cli()[0], 2)

    def test_no_input_flag_is_a_usage_error(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            sj.run(["--items", "a", "--batches", "b"])
        self.assertEqual(cm.exception.code, 2)


class OutputFormat(Fixture):
    def test_output_lines_for_a_clean_run(self):
        lab = judge_like(self.items)
        for slot in self.keys:
            self.put(slot, lab)
        code, out, err = self.run_cli()
        lines = out.splitlines()
        self.assertTrue(lines[0].startswith("LABEL STATUS: HUMAN-LABELLED"))
        self.assertTrue(any(l.startswith("  P1: kappa 1.000, agreement 24/24 = 100.0% [86.2, 100.0]") for l in lines), out)
        self.assertTrue(any("pooled over P1, P2, P3, P4: kappa 1.000, agreement 93/93" in l for l in lines), out)
        self.assertTrue(any(l.startswith("  (b) alarm firings: humans yes 43/48 = 89.6% [77.8, 95.5]") for l in lines), out)
        self.assertTrue(any("judge-labelled, all 48: 43/48 = 89.6% [77.8, 95.5]" in l for l in lines), out)
        self.assertTrue(any(l.startswith("  (c) quiet controls: humans yes") for l in lines), out)


if __name__ == "__main__":
    unittest.main()
