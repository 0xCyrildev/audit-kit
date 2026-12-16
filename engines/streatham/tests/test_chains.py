"""Chain proposals: cross-agent handoff, full confirmation and partial-chain handling."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham.chains import ChainEngine
from streatham.errors import ValidationError
from streatham.pairing import Pairing
from streatham.sandbox import SandboxManager
from streatham.triager import Triager
from streatham.verbosity import preset

from tests.helpers import (
    authz_claim,
    engagement,
    make_store,
    poc_manifest,
    triage_record,
)

SUCCESS = {"exit": 0, "stdout": "VULN-CONFIRMED\n", "simulated_seconds": 0.01}
FAIL = {"exit": 0, "stdout": "not vulnerable\n", "simulated_seconds": 0.01}
CLEAN = {"exit": 0, "stdout": "control clean\n", "simulated_seconds": 0.01}


def injection_claim() -> dict:
    return {
        "target_component": "api:/reports/filter",
        "asset_id": "app",
        "claim_type": "vulnerability",
        "attack_class": "injection_sql",
        "origin": "specialist",
        "technique": "error-based union",
        "hypothesis": (
            "The report sort parameter is concatenated into the ORDER BY clause, so a crafted sort "
            "expression unions the users table into the report response."
        ),
        "evidence": [{"kind": "code", "ref": "api/reports.py:63",
                      "note": "ORDER BY built by string concatenation"}],
        "self_doubt": (
            "If the sort parameter is mapped through an allowlist of column names before the query "
            "is built, the crafted expression is rejected and the union cannot reach the users "
            "table."
        ),
        "produced_by": "web2.injection",
    }


class ChainTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        base = Path(self._tmp.name)
        self.store, self.guard, self.reg = make_store(base / "state", engagement(dry_run=True))
        self.sandbox = SandboxManager(base / "sandbox", self.guard, {"backend": "null"},
                                      dry_run=True)
        self.triager = Triager(self.store, self.sandbox, preset("intense"))
        self.chains = ChainEngine(self.store, self.reg)
        self.pairing = Pairing(self.store.root, "test-001", self.reg, secret="<KV:1>")
        self.a = self.confirm(
            self.store.submit(authz_claim(), role=self.reg.get("web2.authz")),
            challenger="web2.api", severity="medium",
        )
        self.b = self.confirm(
            self.store.submit(injection_claim(), role=self.reg.get("web2.injection")),
            challenger="cross.fuzzing", severity="medium",
        )

    def confirm(self, stored, challenger: str, severity: str):
        cid = stored["id"]
        challenge = self.store.add_challenge(
            cid, challenger=challenger, attack_type="mitigation_exists",
            argument="A shared control sits on the only reachable path and may reject the input "
                     "before the vulnerable code is reached, so the precondition is unproven.",
            basis="reviewed the cited code and the request pipeline for this component",
        )
        self.store.respond(
            challenge["id"], responder=stored["produced_by"], outcome="rebut",
            argument="The shared control only covers the sibling route; the cited handler runs "
                     "before it and the input reaches the vulnerable operation unchanged.",
        )
        self.sandbox.outcomes[cid] = {"v1": SUCCESS, "v2": SUCCESS, "control": CLEAN}
        record = triage_record(cid, severity=severity)
        result = self.triager.triage(
            cid, manifest=poc_manifest(cid),
            severity=record["severity"],
            justification=record["justification"],
            trigger_preconditions=record["trigger_preconditions"],
            exploit_path=record["exploit_path"],
            root_cause=record["root_cause"],
            root_cause_fix=record["root_cause_fix"],
            impact={"summary": "The demonstrated impact crosses a tenant boundary.",
                    "quantified": False},
            similarity_review=record["similarity_review"],
        )
        self.assertEqual(result["verdict"], "confirmed")
        return self.store.get(cid)

    def interaction(self) -> str:
        record = self.chains.interact(
            self.a["id"], from_agent="web2.injection",
            question=(
                "Does your finding hold under the same authenticated session that the injection "
                "endpoint uses when it submits the crafted sort expression?"
            ),
        )
        self.chains.answer(
            record["id"], responder="web2.authz", verdict="confirms",
            answer=(
                "It does: the order endpoint accepts the same session cookie and the identifier "
                "is read from the request rather than derived from the tenant."
            ),
            basis="reproduced in the local container from a normal user session",
        )
        return record["id"]

    def propose(self, proposer: str, hypothesis: str, severity: str, boundary: str,
                interaction_id: str) -> dict:
        return self.chains.propose(
            proposer=proposer, links=[self.a["id"], self.b["id"]],
            contributions=[
                {"claim_id": self.a["id"], "contributes": "information"},
                {"claim_id": self.b["id"], "contributes": "precondition"},
            ],
            hypothesis=hypothesis,
            proposed_severity=severity,
            interaction_ids=[interaction_id],
            boundary=boundary,
            self_doubt=(
                f"If the identifier leak in {self.a['id']} exposes only public schema names and "
                f"the second finding's tenant read is already scoped by the session, the handoff "
                "adds no precondition and this chain is two independent findings on one asset."
            ),
        )

    def chain_manifest(self, claim_id: str, links: list) -> dict:
        manifest = poc_manifest(claim_id)
        for variant in manifest["variants"]:
            if variant.get("negative") is not True:
                variant["continuous"] = True
                variant["link_claims"] = links
        return manifest

    def challenge_and_rebut(self, chain: dict, challenger: str) -> None:
        challenge = self.store.add_challenge(
            chain["id"], challenger=challenger, attack_type="link_false",
            argument="The first link returns a tenant identifier but the second link's query is "
                     "already scoped by the session, so the handoff never crosses a boundary.",
            basis="reviewed both link claims and the session scoping in the cited handlers",
        )
        self.store.respond(
            challenge["id"], responder=chain["produced_by"], outcome="rebut",
            argument="The second handler reads the tenant from the request argument, not the "
                     "session, so the identifier from the first link is the one the query uses.",
        )

    def test_chain_requires_cross_agent_interaction(self):
        with self.assertRaises(ValidationError) as ctx:
            self.chains.propose(
                proposer="web2.logic", links=[self.a["id"], self.b["id"]],
                contributions=[{"claim_id": self.a["id"], "contributes": "information"},
                               {"claim_id": self.b["id"], "contributes": "precondition"}],
                hypothesis="The two confirmed claims compose into a cross-tenant read in one pass.",
                proposed_severity="high", interaction_ids=[], boundary="trust_boundary",
            )
        self.assertIn("interaction", str(ctx.exception))

    def test_confirmed_chain_runs_end_to_end(self):
        interaction = self.interaction()
        chain = self.propose(
            "web2.logic",
            "The schema leaked by the first finding supplies the tenant identifiers that the "
            "injected query needs, so the two findings compose into a cross-tenant read.",
            "high", "trust_boundary", interaction,
        )
        self.assertEqual(chain["status"], "unverified")
        self.challenge_and_rebut(chain, self.pairing.assign_chain(
            chain, [self.a, self.b])["challenger"])
        self.sandbox.outcomes[chain["id"]] = {"v1": SUCCESS, "v2": SUCCESS, "control": CLEAN}
        record = triage_record(chain["id"], severity="high")
        result = self.triager.triage(
            chain["id"], manifest=self.chain_manifest(chain["id"], [self.a["id"], self.b["id"]]),
            severity="high", justification=record["justification"],
            trigger_preconditions=record["trigger_preconditions"],
            exploit_path=record["exploit_path"], root_cause=record["root_cause"],
            root_cause_fix=record["root_cause_fix"],
            impact={"summary": "One continuous request reads another tenant's invoice.",
                    "quantified": False},
            similarity_review=record["similarity_review"],
        )
        self.assertEqual(result["verdict"], "confirmed")
        stored = self.store.get(chain["id"])
        self.assertEqual(stored["status"], "poc-confirmed")
        self.assertEqual(stored["severity"], "high")
        self.assertEqual([self.store.get(c)["status"] for c in stored["links"]],
                         ["poc-confirmed", "poc-confirmed"])

    def test_a_failed_end_to_end_run_leaves_a_partial_chain(self):
        interaction = self.interaction()
        chain = self.propose(
            "web2.client",
            "The first finding's identifier leak may replace the second finding's schema "
            "precondition, producing a cross-tenant read without a second privilege boundary.",
            "medium", "trust_boundary", interaction,
        )
        self.challenge_and_rebut(chain, self.pairing.assign_chain(
            chain, [self.a, self.b])["challenger"])
        self.sandbox.outcomes[chain["id"]] = {"v1": FAIL, "v2": FAIL, "control": CLEAN}
        record = triage_record(chain["id"], severity="medium")
        result = self.triager.triage(
            chain["id"], manifest=self.chain_manifest(chain["id"], [self.a["id"], self.b["id"]]),
            severity="medium", justification=record["justification"],
            trigger_preconditions=record["trigger_preconditions"],
            exploit_path=record["exploit_path"], root_cause=record["root_cause"],
            root_cause_fix=record["root_cause_fix"], impact=record["impact"],
            similarity_review=record["similarity_review"],
        )
        self.assertEqual(result["verdict"], "partial")
        stored = self.store.get(chain["id"])
        self.assertEqual(stored["status"], "partially-confirmed")
        self.assertIsNone(stored["severity"])
        self.assertTrue(stored["partial_reason"])
        self.assertIn("failed", stored["partial_reason"])
        self.store.verify()

    def test_critical_chain_without_a_strong_boundary_is_refused(self):
        interaction = self.interaction()
        with self.assertRaises(Exception):
            self.propose(
                "web2.logic",
                "The first finding leaks the tenant map and the second uses it to read an "
                "arbitrary tenant's invoice in one continuous attack.",
                "critical", "trust_boundary", interaction,
            )


if __name__ == "__main__":
    unittest.main()
