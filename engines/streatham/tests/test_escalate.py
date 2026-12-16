"""Escalation: a challenge is filed by one role and answered by the claim's author.

Nothing here confirms a finding. A rebuttal only returns the claim to `unverified`, which is
where the triager takes over; a concession rejects it. The tests drive the real pairing and
store, and inject a fake agent command so no process is launched.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from streatham import escalate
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

CHALLENGE = {
    "attack_type": "mitigation_exists",
    "argument": "The tenant middleware scopes the lookup before the handler runs.",
    "basis": "api/orders.py:42 sits behind tenantScope() in api/app.py:18",
}

REBUTTAL = {
    "outcome": "rebut",
    "argument": "tenantScope() is mounted after the orders router, so the lookup runs unscoped.",
    "evidence": [{"kind": "code", "ref": "api/orders.py:42", "note": "handler opens the query"}],
}

CONCESSION = {
    "outcome": "concede",
    "argument": "Re-reading api/app.py:18 shows the middleware mounted before the router.",
    "evidence": [],
}


class FakeCompleted:
    def __init__(self, stdout):
        self.stdout = stdout
        self.stderr = ""
        self.returncode = 0


class SequenceRunner:
    """Answer the challenge prompt first, then the response prompt."""

    def __init__(self, response: dict):
        self.response = response
        self.calls = []

    def __call__(self, command, **_kwargs):
        prompt = command[-1]
        self.calls.append(prompt)
        if "the author of claim" in prompt:
            return FakeCompleted(json.dumps(self.response))
        return FakeCompleted(json.dumps([CHALLENGE]))


class EscalateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.state = Path(self._tmp.name) / "state"
        self.orch = Orchestrator(engagement(dry_run=True), home=REPO, dry_run=True,
                                 state_root=self.state)
        self.orch.preflight()
        self.agents = {"fake": ["fake-agent", "{prompt}"]}
        self.claim = self.orch.store.submit(CLAIM, role=self.orch.roles.get("web2.authz"))
        pairing = self.orch.root / "pairing.jsonl"
        self.pairing_before = pairing.read_text(encoding="utf-8") if pairing.exists() else ""

    def test_plan_is_read_only(self):
        before = self.orch.store.get(self.claim["id"])["status"]
        planned = escalate.plan(self.orch, limit=5)
        self.assertEqual(len(planned["challenges"]), 1)
        self.assertEqual(planned["challenges"][0]["claim"], self.claim["id"])
        self.assertNotIn(planned["challenges"][0]["challenger"], {"web2.authz"})
        self.assertEqual(self.orch.store.get(self.claim["id"])["status"], before)
        pairing = self.orch.root / "pairing.jsonl"
        after = pairing.read_text(encoding="utf-8") if pairing.exists() else ""
        self.assertEqual(after, self.pairing_before)

    def test_dry_run_launches_and_files_nothing(self):
        result = escalate.run(self.orch, "fake", limit=1, run=False, agents=self.agents,
                              runner=lambda *a, **k: self.fail("runner called in a dry run"))
        self.assertFalse(result["ran"])
        self.assertEqual(result["stop"], "dry_run")
        self.assertEqual(self.orch.store.get(self.claim["id"])["status"], "unverified")

    def test_challenge_then_rebuttal(self):
        runner = SequenceRunner(REBUTTAL)
        result = escalate.run(self.orch, "fake", limit=1, run=True, agents=self.agents,
                              runner=runner)
        self.assertEqual(len(result["challenges"]), 1)
        filed = result["challenges"][0]["filed"]
        self.assertEqual(len(filed), 1)
        self.assertEqual(self.orch.store.get(self.claim["id"])["status"], "rebutted")
        self.assertEqual(len(result["responses"]), 1)
        answered = result["responses"][0]["responded"]
        self.assertIsNotNone(answered)
        self.assertEqual(answered["outcome"], "rebut")
        # A rebuttal is not a confirmation; the claim waits for the triager.
        self.assertEqual(answered["claim_status"], "rebutted")
        self.assertEqual(len(runner.calls), 2)
        self.assertTrue((self.orch.root / "pairing.jsonl").exists())

    def test_concession_rejects_the_claim(self):
        runner = SequenceRunner(CONCESSION)
        result = escalate.run(self.orch, "fake", limit=1, run=True, agents=self.agents,
                              runner=runner)
        answered = result["responses"][0]["responded"]
        self.assertEqual(answered["outcome"], "concede")
        self.assertEqual(answered["claim_status"], "rejected")

    def test_no_respond_leaves_the_challenge_open(self):
        result = escalate.run(self.orch, "fake", limit=1, run=True, respond=False,
                              agents=self.agents,
                              runner=lambda *a, **k: FakeCompleted(json.dumps([CHALLENGE])))
        self.assertEqual(len(result["challenges"]), 1)
        self.assertEqual(result["responses"], [])
        self.assertEqual(self.orch.store.get(self.claim["id"])["status"], "challenged")
        self.assertIsNotNone(self.orch.store.open_challenge(self.claim["id"]))

    def test_a_claim_already_challenged_is_not_challenged_twice(self):
        self.orch.store.add_challenge(self.claim["id"], challenger="web2.api",
                                      attack_type="mitigation_exists",
                                      argument=CHALLENGE["argument"], basis=CHALLENGE["basis"])
        planned = escalate.plan(self.orch, limit=5)
        self.assertEqual(planned["challenges"], [])
        self.assertEqual([row["claim"] for row in planned["responses"]], [self.claim["id"]])


if __name__ == "__main__":
    unittest.main()
