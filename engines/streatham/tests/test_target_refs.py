"""When a target tree is configured, evidence citations must resolve in it.

A claim may not point at a file that does not exist, at a line past the end of the file, or
at an absolute path outside the tree. Without a configured target root the old behaviour is
unchanged, so existing engagements are not silently reinterpreted.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham.errors import StoreError, ValidationError
from streatham.scope import load_guard
from streatham.store import ClaimStore

from tests.helpers import authz_claim, engagement, registry


def _store(tmp: Path, target: Path | None) -> ClaimStore:
    eng = engagement()
    guard = load_guard(eng, dry_run=False)
    return ClaimStore(tmp / "state", eng["id"], scope=guard, roles=registry(),
                      target_root=target)


class TargetEvidenceTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.target = self.tmp / "target"
        (self.target / "api").mkdir(parents=True)
        (self.target / "api" / "orders.py").write_text("\n".join(f"line {i}" for i in range(1, 51)) + "\n",
                                                      encoding="utf-8")

    def tearDown(self):
        self._tmp.cleanup()

    def _submit(self, store, ref):
        claim = authz_claim()
        claim["evidence"] = [{"kind": "code", "ref": ref, "note": "cited"}]
        return store.submit(claim, role=registry().get("web2.authz"))

    def test_resolving_ref_is_accepted(self):
        store = _store(self.tmp, self.target)
        stored = self._submit(store, "api/orders.py:42")
        self.assertEqual(stored["status"], "unverified")

    def test_missing_file_is_refused(self):
        store = _store(self.tmp, self.target)
        with self.assertRaises(ValidationError) as caught:
            self._submit(store, "api/missing.py:1")
        self.assertIn("does not resolve", str(caught.exception))

    def test_line_past_eof_is_refused(self):
        store = _store(self.tmp, self.target)
        with self.assertRaises(ValidationError) as caught:
            self._submit(store, "api/orders.py:999")
        self.assertIn("past the end", str(caught.exception))

    def test_absolute_ref_is_refused(self):
        store = _store(self.tmp, self.target)
        with self.assertRaises(ValidationError) as caught:
            self._submit(store, "/etc/passwd:1")
        self.assertIn("relative", str(caught.exception))

    def test_post_hoc_check_reports_a_ref_that_stopped_resolving(self):
        store = _store(self.tmp, self.target)
        stored = self._submit(store, "api/orders.py:42")
        self.assertTrue(store.check_evidence_refs()["ok"])
        (self.target / "api" / "orders.py").unlink()
        result = store.check_evidence_refs()
        self.assertFalse(result["ok"])
        self.assertEqual(result["checked"], len(stored["evidence"]))
        self.assertEqual(result["unresolved"][0]["claim"], stored["id"])

    def test_post_hoc_check_needs_a_target_root(self):
        store = _store(self.tmp, None)
        with self.assertRaises(StoreError):
            store.check_evidence_refs()

    def test_no_target_root_keeps_old_behaviour(self):
        store = _store(self.tmp, None)
        stored = self._submit(store, "api/anything.py:1")
        self.assertEqual(stored["status"], "unverified")


if __name__ == "__main__":
    unittest.main()
