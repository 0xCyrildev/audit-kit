"""The property tree is the scope boundary, so its floors are enforced by code.

A paragraph that names a bug cannot scope the next one, and an item that names a file and line
has already become a hypothesis. These tests pin the floors, the append-only behaviour, and the
citation checks that keep a list item from pointing at code that is not there.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham import properties as P
from streatham.errors import ValidationError


def _tree(root: Path) -> None:
    (root / "api").mkdir(parents=True)
    (root / "api" / "orders.py").write_text(
        "def get_order(order_id):\n    return db.get(order_id)\n", encoding="utf-8"
    )
    (root / "README.md").write_text(
        "# shop\n\nThe server must never return an order that belongs to another user.\n",
        encoding="utf-8",
    )


class StatementTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        _tree(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_statement_round_trips_and_digest_is_stable(self):
        text = ("No caller may read another tenant's order, and no request may move value "
                "without the server deciding the amount.")
        written = P.write_statement(self.root, text, out_of_scope=["the marketing site"])
        self.assertEqual(written["words"], 12)
        self.assertEqual(P.read_statement(self.root), text)
        self.assertEqual(P.statement_digest(self.root), written["sha256"])
        self.assertIn("the marketing site", P.statement_path(self.root).read_text(encoding="utf-8"))

    def test_statement_refuses_a_bug_list(self):
        with self.assertRaises(ValidationError):
            P.write_statement(self.root, "api/orders.py:2 must check the tenant.")
        with self.assertRaises(ValidationError):
            P.write_statement(self.root, "The bug is that get_order trusts input.")

    def test_statement_needs_enough_content_and_refuses_overwrite(self):
        with self.assertRaises(ValidationError):
            P.write_statement(self.root, "must check things")
        first = ("No caller may read another tenant's order, and no request may move value "
                 "without the server deciding the amount.")
        P.write_statement(self.root, first)
        second = ("No caller may read another tenant's invoice, and no request may change "
                  "the amount the server recorded in the database for any invoice at any "
                  "time.")
        with self.assertRaises(ValidationError):
            P.write_statement(self.root, second)
        P.write_statement(self.root, second, replace=True)
        self.assertEqual(P.read_statement(self.root), second)

class AppendTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.target = self.root / "target"
        self.target.mkdir()
        _tree(self.target)

    def tearDown(self):
        self._tmp.cleanup()

    def test_property_floor_refuses_labels_and_paragraphs(self):
        with self.assertRaises(ValidationError):
            P.append(self.root, {"list": "property", "text": "authorization"})
        long_text = " ".join(f"word{i}" for i in range(60))
        with self.assertRaises(ValidationError):
            P.append(self.root, {"list": "property", "text": long_text})

    def test_failure_mode_floor_is_pattern_level(self):
        stored = P.append(self.root, {"list": "failure_mode", "text": "MEV sandwich attack",
                                      "attack_class": "price_manipulation"})
        self.assertEqual(stored["id"], "FM-0001")
        with self.assertRaises(ValidationError):
            P.append(self.root, {"list": "failure_mode", "text": "at api/orders.py:2"})

    def test_ids_are_per_list_and_append_only(self):
        first = P.append(self.root, {"list": "property",
                                     "text": "Tenant isolation: no request reads another tenant."})
        second = P.append(self.root, {"list": "property",
                                      "text": "Value flow: the server decides every amount."})
        mode = P.append(self.root, {"list": "failure_mode",
                                    "text": "Object identifier trusted without an ownership check"})
        self.assertEqual((first["id"], second["id"], mode["id"]),
                         ("P-0001", "P-0002", "FM-0001"))
        self.assertEqual(len(P.load(self.root)), 3)

    def test_near_duplicate_is_returned_and_not_stored_twice(self):
        text = "Object identifier trusted from the request without an ownership check"
        first = P.append(self.root, {"list": "failure_mode", "text": text})
        again = P.append(self.root, {"list": "failure_mode", "text": text})
        self.assertTrue(again.get("duplicate"))
        self.assertEqual(again["id"], first["id"])
        self.assertEqual(len(P.load(self.root)), 1)

    def test_code_location_must_resolve_and_name_a_real_symbol(self):
        stored = P.append(self.root, {
            "list": "code_location",
            "text": "function get_order - read its validation and callers",
            "path": "api/orders.py", "symbol": "get_order",
        }, target_root=self.target)
        self.assertEqual(stored["path"], "api/orders.py")
        with self.assertRaises(ValidationError):
            P.append(self.root, {"list": "code_location", "text": "missing module code",
                                 "path": "api/missing.py"}, target_root=self.target)
        with self.assertRaises(ValidationError):
            P.append(self.root, {"list": "code_location",
                                 "text": "function not_here - read it",
                                 "path": "api/orders.py", "symbol": "not_here"},
                     target_root=self.target)
        with self.assertRaises(ValidationError):
            P.append(self.root, {"list": "code_location", "text": "escape attempt",
                                 "path": "../outside.py"}, target_root=self.target)

    def test_spec_quote_must_be_verbatim(self):
        quote = "The server must never return an order that belongs to another user."
        stored = P.append(self.root, {
            "list": "spec_statement", "text": "server never returns another user's order",
            "quote": quote, "doc": "README.md",
        }, target_root=self.target)
        self.assertEqual(stored["quote"], quote)
        with self.assertRaises(ValidationError):
            P.append(self.root, {
                "list": "spec_statement", "text": "server may return any order",
                "quote": "The server may return any order to anyone.",
                "doc": "README.md",
            }, target_root=self.target)

    def test_tree_and_anchor(self):
        parent = P.append(self.root, {"list": "property",
                                      "text": "Tenant isolation: no request reads another tenant."})
        child = P.append(self.root, {"list": "property", "parent": parent["id"],
                                     "text": "Object ownership: an id never substitutes for a check."})
        tree = P.tree(P.load(self.root))
        self.assertEqual(len(tree), 1)
        self.assertEqual(tree[0]["id"], parent["id"])
        self.assertEqual(tree[0]["children"][0]["id"], child["id"])
        self.assertIsNone(P.anchor_problem(self.root, child["id"]))
        self.assertIn("does not exist", P.anchor_problem(self.root, "P-9999"))
        mode = P.append(self.root, {"list": "failure_mode",
                                    "text": "Identifier trusted without an ownership check"})
        self.assertIn("not a property", P.anchor_problem(self.root, mode["id"]))


if __name__ == "__main__":
    unittest.main()
