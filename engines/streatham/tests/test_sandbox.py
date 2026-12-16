"""Sandbox argv, isolation levels, dry-run null backend and budget refusal."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham.budget import BudgetManager
from streatham.errors import BudgetExhausted, SandboxError
from streatham.sandbox import DockerProvider, Limits, SandboxManager
from streatham.scope import load_guard

from tests.helpers import authz_claim, engagement, poc_manifest


class DockerArgvTests(unittest.TestCase):
    def test_container_argv_has_the_hardening_flags(self):
        provider = DockerProvider(
            "python:3.12-slim", Limits(timeout_s=10, memory_mb=256, cpus=0.5, pids=32)
        )
        argv = provider.start_argv("streatham-test", Path("/tmp/work"))
        joined = " ".join(argv)
        self.assertEqual(argv[:2], ["docker", "run"])
        for flag in ("--network none", "--cap-drop ALL", "--security-opt no-new-privileges",
                     "--read-only", "--pids-limit 32", "--memory 256m", "--memory-swap 256m",
                     "--cpus 0.5", "--user 65534:65534", "/tmp/work:/work:rw", "-w /work"):
            with self.subTest(flag=flag):
                self.assertIn(flag, joined)
        self.assertNotIn("--privileged", joined)
        self.assertNotIn("--network host", joined)
        self.assertNotIn("docker.sock", joined)
        self.assertEqual(argv[-1], "3600")
        self.assertEqual(argv[-2], "sleep")

    def test_exec_argv_keeps_working_directory_and_home(self):
        provider = DockerProvider("img", Limits())
        argv = provider.exec_argv("c", ["python3", "poc.py"])
        self.assertEqual(argv[:6], ["docker", "exec", "-w", "/work", "-e", "HOME=/tmp"])
        self.assertEqual(argv[-2:], ["python3", "poc.py"])


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_null_backend_is_dry_run_only(self):
        guard = load_guard(engagement())
        with self.assertRaises(SandboxError):
            SandboxManager(self.root, guard, {"backend": "null"}, dry_run=False)

    def test_process_backend_may_not_confirm_unless_allowed(self):
        guard = load_guard(engagement())
        manager = SandboxManager(self.root, guard, {"backend": "process"}, dry_run=False)
        claim = authz_claim(id="C-0001")
        with self.assertRaises(SandboxError):
            manager.run_variant(claim, poc_manifest("C-0001"),
                                poc_manifest("C-0001")["variants"][0])

    def test_null_run_records_a_simulated_outcome(self):
        guard = load_guard(engagement(dry_run=True), dry_run=True)
        manager = SandboxManager(self.root, guard, {"backend": "null"}, dry_run=True)
        claim = authz_claim(id="C-0001")
        manager.outcomes["C-0001"] = {
            "v1": {"exit": 0, "stdout": "VULN-CONFIRMED\n", "simulated_seconds": 0.01}
        }
        manifest = poc_manifest("C-0001")
        outcome = manager.run_variant(claim, manifest, manifest["variants"][0])
        self.assertTrue(outcome.simulated)
        self.assertEqual(outcome.isolation_level, "null")
        self.assertTrue(outcome.clean_start)
        self.assertIn("VULN-CONFIRMED", outcome.stdout)
        self.assertTrue((Path(outcome.workspace) / "poc.py").exists())
        self.assertTrue((Path(outcome.workspace).parent / "run.json").exists())
        self.assertEqual(len(manager.snapshot()["allowed_binaries"]) > 0, True)

    def test_missing_scripted_outcome_is_a_sandbox_error(self):
        guard = load_guard(engagement(dry_run=True), dry_run=True)
        manager = SandboxManager(self.root, guard, {"backend": "null"}, dry_run=True)
        claim = authz_claim(id="C-0001")
        manifest = poc_manifest("C-0001")
        with self.assertRaises(SandboxError):
            manager.run_variant(claim, manifest, manifest["variants"][0])

    def test_zero_sandbox_budget_refuses_execution(self):
        guard = load_guard(engagement(dry_run=True), dry_run=True)
        budget = BudgetManager(self.root / "budget", {
            "engagement": {"wall_seconds": 10, "api_calls": 1, "sandbox_seconds": 0},
            "per_agent": {"default": {"wall_seconds": 10, "api_calls": 1, "sandbox_seconds": 0}},
        })
        manager = SandboxManager(self.root, guard, {"backend": "null"}, budget=budget,
                                 dry_run=True)
        claim = authz_claim(id="C-0001")
        manifest = poc_manifest("C-0001")
        with self.assertRaises(BudgetExhausted):
            manager.run_variant(claim, manifest, manifest["variants"][0])


if __name__ == "__main__":
    unittest.main()
