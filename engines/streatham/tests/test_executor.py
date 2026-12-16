"""The executor launches only registered agents, only when asked, and never nests.

The run path is tested with an injected fake agent command and an injected runner, so
nothing real is ever launched here.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streatham.executor import (
    AGENTS,
    ExecutorError,
    build_command,
    build_prompt,
    dispatch,
    extract_records,
)
from streatham.orchestrator import Orchestrator

from tests.helpers import REPO, engagement

CLAIM = {
    "target_component": "api:/orders/{id}",
    "asset_id": "app",
    "claim_type": "vulnerability",
    "attack_class": "authz_idor",
    "origin": "specialist",
    "technique": "object-id substitution",
    "hypothesis": "The order endpoint returns another tenant's invoice for a supplied id.",
    "evidence": [{"kind": "code", "ref": "api/orders.py:42", "note": "no tenant predicate"}],
    "self_doubt": "If the handler scopes the lookup by tenant, the substitution returns nothing.",
    "produced_by": "web2.authz",
}


class FakeCompleted:
    def __init__(self, stdout="", stderr="", returncode=0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


class ExtractTests(unittest.TestCase):
    def test_last_object_array_wins(self):
        text = ('Here is my first idea [1, 2]\n'
                + json.dumps([{"a": 1}])
                + "\nand finally\n"
                + json.dumps([{"b": 2}, {"c": 3}])
                + "\ntrailing prose")
        self.assertEqual(extract_records(text), [{"b": 2}, {"c": 3}])

    def test_no_array_is_empty(self):
        self.assertEqual(extract_records("no json here"), [])
        self.assertEqual(extract_records('{"not": "an array"}'), [])
        self.assertEqual(extract_records("[1, 2, 3]"), [])
        self.assertEqual(extract_records("[not json"), [])

    def test_broken_prefix_does_not_hide_a_later_array(self):
        text = "[oops " + json.dumps([{"ok": True}])
        self.assertEqual(extract_records(text), [{"ok": True}])


class CommandTests(unittest.TestCase):
    def test_every_registered_agent_formats(self):
        for agent in AGENTS:
            command = build_command(agent, "PROMPT")
            self.assertIn("PROMPT", command)

    def test_unknown_agent_is_refused(self):
        with self.assertRaises(ExecutorError):
            build_command("definitely-not-an-agent", "x")

    def test_prompt_names_the_brief_target_and_contract(self):
        prompt = build_prompt(Path("/state/briefs/web2_authz-p1.json"),
                              Path("/target"), "web2.authz")
        self.assertIn("/state/briefs/web2_authz-p1.json", prompt)
        self.assertIn("/target", prompt)
        self.assertIn("JSON array", prompt)
        self.assertIn('"produced_by": "web2.authz"', prompt)
        self.assertIn("Do not dispatch another agent", prompt)
        self.assertIn("/home/zeroxcyril/hunt", prompt)


CHALLENGE = {"attack_type": "mitigation_exists",
             "argument": "The tenant middleware scopes the lookup before the handler runs.",
             "basis": "read api/orders.py:42 and the middleware order"}


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.state = Path(self._tmp.name) / "state"
        self.orch = Orchestrator(engagement(dry_run=True), home=REPO, dry_run=True,
                                 state_root=self.state)
        self.orch.preflight()
        self.fake_agents = {"fake": ["fake-agent", "{prompt}"]}

    def tearDown(self):
        self._tmp.cleanup()

    def test_dry_run_launches_nothing(self):
        def runner(*_a, **_k):
            raise AssertionError("the runner must not be called in a dry run")

        record = dispatch(self.orch, "web2.authz", 1, "fake",
                          agents=self.fake_agents, runner=runner)
        self.assertFalse(record["ran"])
        self.assertEqual(record["command"][0], "fake-agent")
        self.assertIn("dry run", record["note"])

    def test_run_extracts_claims_and_writes_artifacts(self):
        stdout = "thinking...\n" + json.dumps([CLAIM]) + "\ndone"
        calls = {}

        def runner(command, **kwargs):
            calls["command"] = command
            calls["kwargs"] = kwargs
            return FakeCompleted(stdout=stdout)

        record = dispatch(self.orch, "web2.authz", 1, "fake", run=True,
                          agents=self.fake_agents, runner=runner)
        self.assertTrue(record["ran"])
        self.assertEqual(record["claims"], 1)
        self.assertEqual(calls["kwargs"]["env"]["STR_AGENT"], "1")
        self.assertTrue(record["context"].startswith("dispatch-"))
        self.assertEqual(calls["kwargs"]["env"]["STREATHAM_CONTEXT"], record["context"])
        self.assertEqual(Path(calls["kwargs"]["cwd"]), self.orch.root)
        self.assertTrue(Path(record["stdout"]).exists())
        self.assertEqual(json.loads(Path(record["claims_file"]).read_text()), [CLAIM])
        self.assertTrue((self.orch.root / "dispatch.jsonl").exists())
        # The subprocess is metered like a pass: one orchestrator wall charge.
        budget = (self.orch.root / "budget.jsonl").read_text()
        self.assertIn('"source":"orchestrator"', budget)
        self.assertIn('"kind":"wall_seconds"', budget)

    def test_submit_goes_through_the_store(self):
        stdout = json.dumps([CLAIM, {"broken": "claim"}])

        record = dispatch(self.orch, "web2.authz", 1, "fake", run=True, submit=True,
                          agents=self.fake_agents,
                          runner=lambda *a, **k: FakeCompleted(stdout=stdout))
        self.assertEqual(record["claims"], 2)
        self.assertEqual(len(record["submitted"]), 1)
        self.assertEqual(len(record["errors"]), 1)
        self.assertIsNotNone(self.orch.store.get(record["submitted"][0]["id"]))

    def test_challenge_prompt_carries_the_claim(self):
        prompt = build_prompt(Path("/state/briefs/x.json"), Path("/target"), "web2.api",
                              claim=CLAIM)
        self.assertIn("ATTACK the claim", prompt)
        self.assertIn(CLAIM["hypothesis"], prompt)
        self.assertIn("attack_type", prompt)
        self.assertIn('"produced_by"', prompt)

    def test_challenge_dispatch_can_file_a_challenge(self):
        stored = self.orch.store.submit(CLAIM, role=self.orch.roles.get("web2.authz"))
        record = dispatch(self.orch, "web2.api", 1, "fake", run=True, submit=True,
                          agents=self.fake_agents, task="challenge", claim_id=stored["id"],
                          runner=lambda *a, **k: FakeCompleted(stdout=json.dumps([CHALLENGE])))
        self.assertEqual(len(record["filed"]), 1)
        self.assertEqual(self.orch.store.get(stored["id"])["status"], "challenged")

    def test_challenge_dispatch_without_submit_files_nothing(self):
        stored = self.orch.store.submit(CLAIM, role=self.orch.roles.get("web2.authz"))
        record = dispatch(self.orch, "web2.api", 1, "fake", run=True,
                          agents=self.fake_agents, task="challenge", claim_id=stored["id"],
                          runner=lambda *a, **k: FakeCompleted(stdout=json.dumps([CHALLENGE])))
        self.assertEqual(record["filed"], [])
        self.assertEqual(self.orch.store.get(stored["id"])["status"], "unverified")

    def test_response_prompt_names_the_author_and_the_challenge(self):
        stored = self.orch.store.submit(CLAIM, role=self.orch.roles.get("web2.authz"))
        challenge = self.orch.store.add_challenge(stored["id"], challenger="web2.api",
                                                  attack_type="mitigation_exists",
                                                  argument=CHALLENGE["argument"],
                                                  basis=CHALLENGE["basis"])
        from streatham.executor import build_response_prompt
        prompt = build_response_prompt(Path("/state/briefs/x.json"), Path("/target"),
                                       "web2.authz", stored, challenge)
        self.assertIn(f"the author of claim {stored['id']}", prompt)
        self.assertIn(challenge["id"], prompt)
        self.assertIn("rebut|concede", prompt)

    def test_response_dispatch_answers_the_open_challenge(self):
        stored = self.orch.store.submit(CLAIM, role=self.orch.roles.get("web2.authz"))
        challenge = self.orch.store.add_challenge(stored["id"], challenger="web2.api",
                                                  attack_type="mitigation_exists",
                                                  argument=CHALLENGE["argument"],
                                                  basis=CHALLENGE["basis"])
        response = {"outcome": "rebut", "argument": "tenantScope is mounted after the router.",
                    "evidence": [{"kind": "code", "ref": "api/orders.py:42",
                                  "note": "handler opens the query"}]}
        record = dispatch(self.orch, "web2.authz", 1, "fake", run=True, submit=True,
                          agents=self.fake_agents, task="respond", claim_id=stored["id"],
                          challenge_id=challenge["id"],
                          runner=lambda *a, **k: FakeCompleted(stdout=json.dumps(response)))
        self.assertEqual(record["responded"]["outcome"], "rebut")
        self.assertEqual(self.orch.store.get(stored["id"])["status"], "rebutted")

    def test_response_dispatch_refuses_a_non_author(self):
        stored = self.orch.store.submit(CLAIM, role=self.orch.roles.get("web2.authz"))
        challenge = self.orch.store.add_challenge(stored["id"], challenger="web2.api",
                                                  attack_type="mitigation_exists",
                                                  argument=CHALLENGE["argument"],
                                                  basis=CHALLENGE["basis"])
        with self.assertRaises(ExecutorError):
            dispatch(self.orch, "web2.api", 1, "fake", run=True, agents=self.fake_agents,
                     task="respond", claim_id=stored["id"], challenge_id=challenge["id"])

    def test_challenge_dispatch_needs_a_claim(self):
        with self.assertRaises(ExecutorError):
            dispatch(self.orch, "web2.api", 1, "fake", task="challenge")

    def test_nested_dispatch_is_refused(self):
        with mock.patch.dict(os.environ, {"STR_AGENT": "1"}):
            with self.assertRaises(ExecutorError):
                dispatch(self.orch, "web2.authz", 1, "fake", run=True,
                         agents=self.fake_agents, runner=lambda *a, **k: FakeCompleted())

    def test_timeout_is_recorded_not_raised(self):
        def runner(*_a, **_k):
            raise subprocess.TimeoutExpired(cmd="fake-agent", timeout=5, output="partial")

        record = dispatch(self.orch, "web2.authz", 1, "fake", run=True,
                          agents=self.fake_agents, runner=runner)
        self.assertTrue(record["ran"])
        self.assertIn("timed out", record["error"])

    def test_unlaunchable_binary_is_recorded(self):
        def runner(*_a, **_k):
            raise FileNotFoundError("no such binary")

        record = dispatch(self.orch, "web2.authz", 1, "fake", run=True,
                          agents=self.fake_agents, runner=runner)
        self.assertFalse(record["ran"])
        self.assertIn("could not launch", record["error"])


if __name__ == "__main__":
    unittest.main()
