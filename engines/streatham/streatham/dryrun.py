"""Dry-run driver: the whole pipeline on one synthetic target, executing nothing.

The driver consumes a scenario JSON, submits the scripted claims through the real store, assigns real
rotating challenges, requires real rebuttals, and hands real manifests to the real triager. Only the
sandbox backend is replaced: `null` returns scripted outcomes. Every confirmation is marked
SIMULATED in the report and in the triage runs.

This is how the orchestration logic is tested before a live engagement: the scope gate, claim state
machine, pairing, adjustment gate, triage, correlation, guardrails, chains and report all run.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from .errors import ValidationError
from .util import ensure_dir, read_json, utc_now, write_json

GENERIC_OBSERVABLE = "VULN-CONFIRMED"
POC_SCRIPT = "# dry-run placeholder; the null sandbox never executes this\n"


class DryRunDriver:
    def __init__(self, scenario: dict):
        self.scenario = scenario
        self.script = scenario.get("script") or {}
        self.orch = None
        self.overrides = {}
        self.guardrail_specs = {}
        self.adjustment_ids = {}

    # ------------------------------------------------------------------ setup
    def preflight(self, orch):
        if not orch.dry_run:
            raise ValidationError("DryRunDriver requires Orchstrator(dry_run=True)")
        self.orch = orch
        for spec in self.script.get("adjustments") or []:
            if spec.get("before_pass") not in (1, 2, 3, 4):
                raise ValidationError("scenario adjustment before_pass must be a pass number")

    def before_pass(self, role_id, pass_no):
        for spec in self.script.get("adjustments") or []:
            if spec.get("agent_id") != role_id or int(spec.get("before_pass", 0)) != pass_no:
                continue
            rec = self.orch.adjustments.propose(
                agent_id=role_id,
                trigger_type=spec["trigger_type"],
                source_claim_ids=spec["source_claim_ids"],
                pattern_observed=spec["pattern_observed"],
                change=spec["change"],
                applies_from_pass=pass_no,
                assumptions_changed=spec.get("assumptions_changed"),
            )
            self.adjustment_ids[role_id] = rec["id"]

    def analyze(self, role_id, pass_no, brief):
        claims = []
        for item in self.script.get("passes") or []:
            if item.get("role") == role_id and int(item.get("pass", 1)) == pass_no:
                claims.extend(item.get("claims") or [])
        for raw in claims:
            claim = copy.deepcopy(raw)
            claim["produced_by"] = role_id
            if claim.get("adjustment_id") == "latest":
                aid = self.adjustment_ids.get(role_id)
                if aid:
                    claim["adjustment_id"] = aid
                else:
                    claim.pop("adjustment_id", None)
            self.orch.store.submit(claim, role=self.orch.roles.get(role_id))
        return 0

    # ------------------------------------------------------------------ challenge + triage
    def challenge_and_triage(self, orch, stage):
        claims = [
            c for c in orch.store.all()
            if c.get("claim_type") in {"vulnerability", "control_observation", "compound",
                                       "chain_proposal"}
            and c["status"] in {"unverified", "challenged", "rebutted"}
        ]
        for claim in claims:
            if claim["status"] == "unverified":
                self._challenge(claim)
        for claim in claims:
            fresh = orch.store.get(claim["id"])
            if fresh["status"] not in {"rebutted", "challenged"}:
                continue
            spec = self._spec(fresh)
            if spec:
                self._triage(fresh, spec)

    def _challenge(self, claim):
        spec = (self.script.get("challenges") or {}).get(claim["id"]) or {}
        if spec.get("challenger"):
            challenger = spec["challenger"]
        elif claim.get("claim_type") == "chain_proposal":
            links = [self.orch.store.get(c) for c in claim["links"]]
            challenger = self.orch.pairing.assign_chain(claim, links, round_no=1)["challenger"]
        else:
            challenger = self.orch.pairing.assign(claim, round_no=1)["challenger"]
        argument = spec.get("argument") or (
            f"The claim assumes {claim.get('attack_class') or claim.get('claim_type')} is reachable "
            f"from {claim.get('target_component')}, but does not establish that the cited precondition "
            "is not already blocked by a control on the same path. If that control holds, the claim "
            "fails before any impact."
        )
        basis = spec.get("basis") or (
            f"reviewed {claim.get('evidence', [{}])[0].get('ref', 'the cited evidence')} and the "
            "reachable entry points"
        )
        challenge = self.orch.store.add_challenge(
            claim["id"], challenger=challenger,
            attack_type=spec.get("attack_type", "wrong_precondition"),
            argument=argument, basis=basis, actor="pairing",
        )
        response_spec = (self.script.get("responses") or {}).get(claim["id"]) or {}
        response = response_spec.get("argument") or (
            f"The challenger's control does not cover this path: the evidence at "
            f"{claim.get('evidence', [{}])[0].get('ref', 'the cited location')} shows the entry point "
            "is reachable and the asserted mitigation is applied only to a sibling route. The "
            "precondition stands pending the triager's rerun."
        )
        self.orch.store.respond(
            challenge["id"], responder=claim["produced_by"], outcome="rebut",
            argument=response,
            evidence_added=[{"kind": "artifact", "ref": f"dryrun://{claim['id']}/rebuttal",
                             "note": "scripted rebuttal basis"}],
        )

    def _spec(self, claim):
        if claim["id"] in self.overrides:
            return self.overrides[claim["id"]]
        if claim["id"] in self.guardrail_specs:
            return self.guardrail_specs[claim["id"]]
        if claim.get("claim_type") == "compound" and self.script.get("compound_triage"):
            return self.script["compound_triage"]
        return (self.script.get("triage") or {}).get(claim["id"])

    def _triage(self, claim, spec):
        verdict = spec.get("verdict")
        if verdict == "theoretical":
            self.orch.triager.catalogue_theoretical(
                claim["id"], confidence=float(spec.get("confidence", 0.5)),
                reason=spec.get("reason", "No executable PoC was possible in the dry run."),
            )
            return
        if verdict not in {"confirmed", "rejected", "partial", "unclear", "insufficient"}:
            raise ValidationError(f"scenario triage verdict is invalid: {verdict}")
        manifest, outcomes = self._manifest(claim, spec)
        self.orch.sandbox.outcomes[claim["id"]] = outcomes
        severity = spec.get("severity") or ("medium" if verdict == "confirmed" else None)
        impact = spec.get("impact")
        if verdict == "confirmed" and severity in {"high", "critical"} and not impact:
            impact = {"summary": "The demonstrated impact is a cross-tenant privilege boundary violation.",
                      "quantified": False}
        result = self.orch.triager.triage(
            claim["id"], manifest=manifest, severity=severity,
            justification=spec.get("justification") or (
                "The triager reran two distinct exploit variants plus a negative control from clean "
                "simulated snapshots; the exploit observable was produced by both variants and not by "
                "the control."
            ),
            trigger_preconditions=spec.get("trigger_preconditions") or [
                f"The attacker can reach {claim.get('target_component')}",
                "The stated precondition holds without an unaccounted control",
            ],
            exploit_path=spec.get("exploit_path") or [
                f"Establish the precondition described in {claim['id']}.",
                "Execute the exploit against the target in the sandbox.",
                f"Observe {GENERIC_OBSERVABLE} in the sandbox output.",
            ],
            root_cause=spec.get("root_cause") or (
                "The control or authorization decision does not bind the protected object to the "
                "caller's authority on the demonstrated path."
            ),
            root_cause_fix=spec.get("root_cause_fix") or (
                "Enforce the authorization/control decision at the shared boundary where the object "
                "is selected, not only in the client or a sibling route."
            ),
            impact=impact,
            similarity_review=spec.get("similarity_review") or (
                "The rejection log was checked; the confirmed PoC exercises a distinct entry point "
                "and parameter from the structurally similar rejects, so their kill reasons do not "
                "apply to this claim."
            ),
            tested_by=f"dry-run scripted rerun for {claim['id']}",
        )
        if result["verdict"] != verdict and verdict in {"confirmed", "partial", "rejected"}:
            # A scripted scenario that expected a confirmation but the triager refused is a
            # test-harness failure, not a result to bury.
            raise ValidationError(
                f"dry-run triage mismatch for {claim['id']}: expected {verdict}, "
                f"triager returned {result['verdict']} ({result['triage'].get('reason')})"
            )

    def _manifest(self, claim, spec):
        if spec.get("manifest"):
            manifest = copy.deepcopy(spec["manifest"])
            manifest.setdefault("claim_id", claim["id"])
            manifest.setdefault("asset_id", claim["asset_id"])
            outcomes = copy.deepcopy(spec.get("outcomes") or {})
            return manifest, outcomes
        mode = spec.get("poc_mode")
        if not mode:
            mode = {"confirmed": "success", "partial": "fail", "rejected": "fail",
                    "unclear": "error", "insufficient": "error"}.get(spec.get("verdict"), "fail")
        chain = claim.get("claim_type") == "chain_proposal"
        links = claim.get("links") if chain else None
        def variant(vid, argc, expected):
            v = {"id": vid, "steps": [["python3", "poc.py", "--variant", argc]],
                 "expected": expected}
            if chain:
                v["continuous"] = True
                v["link_claims"] = links
            return v
        variants = [
            variant("v1", "1", {"kind": "stdout_contains", "value": GENERIC_OBSERVABLE}),
            variant("v2", "2", {"kind": "stdout_contains", "value": GENERIC_OBSERVABLE}),
            {"id": "control", "negative": True, "steps": [["python3", "poc.py", "--control"]],
             "expected": {"kind": "no_observable", "value": GENERIC_OBSERVABLE}},
        ]
        manifest = {
            "claim_id": claim["id"], "asset_id": claim["asset_id"],
            "files": {"poc.py": POC_SCRIPT}, "setup": [], "variants": variants,
        }
        outcomes = {}
        for vid in ("v1", "v2"):
            if mode == "success":
                outcomes[vid] = {"exit": 0, "stdout": GENERIC_OBSERVABLE + "\n", "simulated_seconds": 0.05}
            elif mode == "error":
                outcomes[vid] = {"exit": 1, "stderr": "simulated sandbox failure",
                                 "error": "simulated sandbox failure", "simulated_seconds": 0.05}
            else:
                outcomes[vid] = {"exit": 0, "stdout": "not vulnerable\n", "simulated_seconds": 0.05}
        outcomes["control"] = {"exit": 0, "stdout": "control clean\n", "simulated_seconds": 0.05}
        return manifest, outcomes

    # ------------------------------------------------------------------ engines
    def after_correlation(self, orch, report):
        return None

    def after_guardrails(self, orch, report):
        generated = report.get("generated") or []
        for spec in self.script.get("confirm_guardrails") or []:
            rows = [
                row for row in generated
                if row.get("control_id") == spec.get("control_id")
                and (not spec.get("bypass_class")
                     or row.get("bypass_class") == spec.get("bypass_class"))
                and row["claim_id"] not in self.guardrail_specs
            ]
            for row in rows[: int(spec.get("count", len(rows)))]:
                self.guardrail_specs[row["claim_id"]] = dict(
                    spec, verdict="confirmed", poc_mode="success"
                )
        for spec in self.script.get("reject_guardrails") or []:
            rows = [r for r in generated if r.get("control_id") == spec.get("control_id")
                    and r["claim_id"] not in self.guardrail_specs]
            for row in rows[: int(spec.get("count", 1))]:
                self.guardrail_specs[row["claim_id"]] = {
                    "verdict": "rejected", "poc_mode": "fail",
                    "tested_by": f"dry-run scripted rejection for control {spec.get('control_id')}",
                }

    def chains(self, orch):
        created = []
        for spec in self.script.get("chains") or []:
            interaction_ids = []
            for item in spec.get("interactions") or []:
                interaction = orch.chains.interact(
                    item["claim_id"], from_agent=spec["proposer"], question=item["question"],
                )
                owner = orch.store.get(item["claim_id"]).get("produced_by")
                orch.chains.answer(
                    interaction["id"], responder=owner,
                    verdict=item.get("verdict", "confirms"),
                    answer=item["answer"], basis=item.get("basis", "cited dry-run evidence"),
                )
                interaction_ids.append(interaction["id"])
            contributions = spec.get("contributions")
            if isinstance(contributions, list):
                contributions = [
                    {"claim_id": cid, "contributes": spec["contributions"][i]}
                    for i, cid in enumerate(spec["links"])
                ]
            stored = orch.chains.propose(
                proposer=spec["proposer"], links=spec["links"], contributions=contributions,
                hypothesis=spec["hypothesis"], proposed_severity=spec["proposed_severity"],
                interaction_ids=interaction_ids, boundary=spec.get("boundary"),
                self_doubt=spec.get("self_doubt"),
            )
            if spec.get("triage"):
                self.overrides[stored["id"]] = spec["triage"]
            created.append(stored["id"])
        return {"enabled": True, "proposed": created}


def run_scenario(scenario_path: Path, home: Path, out: Path | None = None,
                 sandbox_runner=None) -> dict:
    scenario = read_json(Path(scenario_path))
    if not isinstance(scenario, dict) or "engagement" not in scenario:
        raise ValidationError("scenario must contain an engagement object")
    engagement = copy.deepcopy(scenario["engagement"])
    engagement["dry_run"] = True
    engagement.setdefault("sandbox", {})
    if not isinstance(engagement["sandbox"], dict):
        raise ValidationError("scenario engagement.sandbox must be an object")
    engagement["sandbox"]["backend"] = "null"
    engagement["sandbox"].setdefault("dry_run_outcomes", {})
    engagement_id = engagement.get("id", "dryrun")
    state = Path(out) if out else Path(home) / "engagements" / engagement_id
    if (state / "claims.jsonl").exists() and (state / "claims.jsonl").stat().st_size > 0:
        raise ValidationError(
            f"engagement state already exists at {state}; use a fresh --out for a dry run"
        )
    from .orchestrator import Orchestrator
    orch = Orchestrator(engagement, home=Path(home), dry_run=True,
                        sandbox_runner=sandbox_runner, state_root=state)
    driver = DryRunDriver(scenario)
    status = orch.run(driver)
    if status.get("status") != "complete":
        raise ValidationError(
            f"dry run stopped before completion: {status.get('stopped') or status.get('status')}"
        )
    return {"status": status, "root": str(orch.root), "scenario": str(scenario_path)}
