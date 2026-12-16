"""CLI wrappers: init, sign-scope and validate use the real objects, with no gate of their own."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from streatham import claims as C
from streatham.cli import main
from streatham.scope import compute_scope_digest

from tests import helpers
from tests.helpers import REPO


def run(*argv) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class InitTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "engagement"

    def test_init_writes_a_valid_template(self):
        code, out, _ = run("init", str(self.root), "--id", "smoke", "--program", "smoke")
        self.assertEqual(code, 0)
        data = json.loads((self.root / "engagement.json").read_text(encoding="utf-8"))
        self.assertEqual(data["id"], "smoke")
        self.assertEqual(data["scope"]["assets"][0]["in_scope"], True)
        self.assertIn("sign-scope", out)

    def test_init_refuses_to_overwrite_without_force(self):
        run("init", str(self.root), "--id", "smoke")
        code, _out, err = run("init", str(self.root), "--id", "smoke")
        self.assertEqual(code, 2)
        self.assertIn("already exists", err)


class SignScopeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "engagement"
        run("init", str(self.root), "--id", "smoke")

    def test_prints_the_digest_and_notes_the_mismatch(self):
        code, out, err = run("sign-scope", "--engagement", str(self.root / "engagement.json"))
        self.assertEqual(code, 0)
        data = json.loads((self.root / "engagement.json").read_text(encoding="utf-8"))
        self.assertEqual(out.strip(), compute_scope_digest(data["scope"]))
        self.assertIn("does not match yet", err)

    def test_missing_file_is_a_clean_refusal(self):
        code, _out, err = run("sign-scope", "--engagement", str(self.root / "nope.json"))
        self.assertEqual(code, 2)
        self.assertIn("engagement must be a JSON object", err)
        self.assertNotIn("Traceback", err)

    def test_scope_without_assets_is_refused(self):
        path = self.root / "engagement.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["scope"]["assets"] = []
        path.write_text(json.dumps(data), encoding="utf-8")
        code, _out, err = run("sign-scope", "--engagement", str(path))
        self.assertEqual(code, 2)
        self.assertIn("scope.assets is required", err)


class PoCFreezeTests(unittest.TestCase):
    """A CLI engagement must be able to freeze the PoC before any challenge."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.engagement = self.root / "engagement.json"
        self.state = self.root / "state"
        data = helpers.engagement(dry_run=True)
        self.engagement.write_text(json.dumps(data), encoding="utf-8")
        code, _out, err = run(
            "preflight", "--engagement", str(self.engagement), "--home", str(REPO),
            "--state", str(self.state), "--dry-run",
        )
        self.assertEqual(code, 0, err)

    def _write(self, name: str, payload: dict) -> Path:
        path = self.root / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def _submit(self, claim: dict, manifest: dict | None = None):
        argv = ["submit", "--engagement", str(self.engagement), "--home", str(REPO),
                "--state", str(self.state), "--dry-run", "--role", claim["produced_by"],
                "--file", str(self._write("claim.json", claim))]
        if manifest is not None:
            argv += ["--manifest", str(self._write("manifest.json", manifest))]
        return run(*argv)

    def test_submit_freezes_the_manifest_hash(self):
        code, out, err = self._submit(helpers.authz_claim(),
                                      helpers.poc_manifest("placeholder"))
        self.assertEqual(code, 0, err)
        stored = json.loads(out)
        frozen = stored["flags"]["poc_manifest_sha256"]
        on_disk = C.manifest_hash(json.loads(
            (self.state / "pocs" / f"{stored['id']}.json").read_text(encoding="utf-8")
        ))
        self.assertEqual(frozen, on_disk)

    def test_attach_poc_freezes_after_submission(self):
        code, out, err = self._submit(helpers.authz_claim())
        self.assertEqual(code, 0, err)
        claim_id = json.loads(out)["id"]
        code, out, err = run(
            "attach-poc", "--engagement", str(self.engagement), "--home", str(REPO),
            "--state", str(self.state), "--dry-run", "--claim", claim_id,
            "--actor", "web2.authz",
            "--manifest", str(self._write("manifest.json", helpers.poc_manifest(claim_id))),
        )
        self.assertEqual(code, 0, err)
        self.assertIn("poc_manifest_sha256", json.loads(out)["flags"])


class ValidateTests(unittest.TestCase):
    def test_validate_after_signing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "engagement"
            run("init", str(root), "--id", "smoke", "--program", "smoke")
            path = root / "engagement.json"
            data = json.loads(path.read_text(encoding="utf-8"))
            data["authorization"]["scope_sha256"] = compute_scope_digest(data["scope"])
            path.write_text(json.dumps(data), encoding="utf-8")
            code, out, err = run(
                "validate", "--engagement", str(path), "--home", str(REPO)
            )
            self.assertEqual(code, 0, err)
            payload = json.loads(out)
            self.assertEqual(payload["status"], "valid")
            self.assertEqual(payload["scope_sha256"], data["authorization"]["scope_sha256"])


if __name__ == "__main__":
    unittest.main()


class CampaignCliTests(unittest.TestCase):
    """The property, enumeration and coverage commands wire to the real modules."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.target = base / "target"
        (self.target / "api").mkdir(parents=True)
        (self.target / "api" / "orders.py").write_text(
            "def get_order(order_id):\n    return db.get(order_id)\n", encoding="utf-8"
        )
        (self.target / "README.md").write_text(
            "# shop\n\nThe server must never return an order that belongs to another user.\n",
            encoding="utf-8",
        )
        self.engagement = base / "engagement" / "engagement.json"
        run("init", str(self.engagement.parent), "--id", "cli-smoke")
        data = json.loads(self.engagement.read_text(encoding="utf-8"))
        from streatham.scope import compute_scope_digest
        data["authorization"]["scope_sha256"] = compute_scope_digest(data["scope"])
        data["metadata"] = {"target_root": str(self.target)}
        data["agents"] = ["web2.authz"]
        self.engagement.write_text(json.dumps(data), encoding="utf-8")
        self.state = base / "state"
        self.common = ["--engagement", str(self.engagement), "--state", str(self.state),
                       "--home", str(REPO)]

    def test_property_enumerate_and_coverage(self):
        code, _out, err = run("property", *self.common, "init", "--auto")
        self.assertEqual(code, 0, err)
        for lens in ("property", "failure_mode", "code_location", "spec_statement"):
            code, out, err = run("enumerate", *self.common, "--list", lens)
            self.assertEqual(code, 0, err)
            self.assertGreaterEqual(json.loads(out)["stored"], 1)
        code, out, err = run("coverage", *self.common, "--batch")
        self.assertEqual(code, 0, err)
        batch = json.loads(out)
        self.assertGreaterEqual(len(batch), 1)
        self.assertEqual([row["label"] for row in batch][:3], ["A", "B", "C"][:len(batch)])
        code, out, err = run("coverage", *self.common, "--verify")
        self.assertEqual(code, 0, err)
        self.assertTrue(json.loads(out)["ok"])
