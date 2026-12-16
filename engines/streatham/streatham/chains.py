"""Chain proposals, cross-agent handoff questions, and severity-escalation ceilings.

A chain is not "two findings in the same area". Every link must name exactly what it contributes to
the next: a precondition met, a privilege gained, information leaked, or state reached. The proposal
must contain a structured Q&A with the owner of at least one link, and it cannot be self-assembled by
one agent. Severity ceilings are enforced at submission by `severity.py`; a Critical chain needs one
already-confirmed link before it may even be challenged.

The canonical record is still the claim store. `chain_proposals.jsonl` is an append-only projection
for the engagement; `partially_confirmed_chains.json` is regenerated from the store.
"""

from __future__ import annotations

from pathlib import Path

from . import severity as S
from .claims import CONTRIBUTIONS
from .errors import ValidationError
from .util import append_jsonl, read_jsonl, utc_now, write_json

VERDICTS = {"confirms", "denies", "qualifies"}
VAGUE_QUESTIONS = ("thoughts", "any update", "does this help", "looks good", "wdyt")


class ChainEngine:
    def __init__(self, store, roles):
        self.store = store
        self.roles = roles
        self.path = Path(store.root) / "chain_interactions.jsonl"

    # ------------------------------------------------------------------ interactions
    def interact(self, claim_id: str, from_agent: str, question: str) -> dict:
        claim = self.store.get(claim_id)
        if from_agent == claim.get("produced_by"):
            raise ValidationError("a link owner cannot be asked to confirm their own finding")
        if not isinstance(question, str) or len(question.strip()) < 40:
            raise ValidationError("the handoff question must be specific (>=40 chars)")
        if not any(marker in question.lower() for marker in ("under", "when", "if ", "does your")):
            raise ValidationError(
                "ask a conditional: 'does your finding X hold under precondition Y?'"
            )
        if any(vague in question.lower() for vague in VAGUE_QUESTIONS):
            raise ValidationError("question is a vague ping; name the precondition and the evidence")
        events = read_jsonl(self.path)
        n = sum(1 for e in events if e.get("event") == "interaction")
        record = {
            "event": "interaction", "id": f"CI-{n + 1:04d}", "claim_id": claim_id,
            "from_agent": from_agent, "to_agent": claim.get("produced_by"),
            "question": question.strip(), "at": utc_now(), "answered": False,
        }
        append_jsonl(self.path, record)
        return record

    def answer(self, interaction_id: str, responder: str, verdict: str, answer: str,
               basis: str) -> dict:
        if verdict not in VERDICTS:
            raise ValidationError(f"verdict must be one of {sorted(VERDICTS)}")
        if not isinstance(answer, str) or len(answer.strip()) < 20:
            raise ValidationError("answer must state what holds and any qualifying condition (>=20 chars)")
        if not isinstance(basis, str) or len(basis.strip()) < 5:
            raise ValidationError("answer must name the owner's evidence basis")
        events = read_jsonl(self.path)
        interaction = next((e for e in events if e.get("event") == "interaction" and e["id"] == interaction_id), None)
        if interaction is None:
            raise ValidationError(f"unknown interaction: {interaction_id}")
        if any(e.get("event") == "answer" and e.get("interaction_id") == interaction_id for e in events):
            raise ValidationError("interaction already answered")
        claim = self.store.get(interaction["claim_id"])
        if responder != claim.get("produced_by"):
            raise ValidationError("only the claim's producer may answer for it")
        record = {
            "event": "answer", "interaction_id": interaction_id, "responder": responder,
            "verdict": verdict, "answer": answer.strip(), "basis": basis.strip(), "at": utc_now(),
        }
        append_jsonl(self.path, record)
        return record

    def answered_interactions(self, interaction_ids=None) -> dict:
        events = read_jsonl(self.path)
        records = {}
        for ev in events:
            if ev.get("event") == "interaction":
                records[ev["id"]] = dict(ev, answered=False)
        for ev in events:
            if ev.get("event") == "answer":
                if ev.get("interaction_id") in records:
                    records[ev["interaction_id"]].update({
                        "answered": True, "verdict": ev["verdict"], "response": ev["answer"],
                        "responder": ev["responder"], "basis": ev["basis"],
                    })
        if interaction_ids:
            return {iid: records.get(iid) for iid in interaction_ids}
        return records

    # ------------------------------------------------------------------ proposal
    def propose(self, proposer: str, links: list, contributions, hypothesis: str,
                proposed_severity: str, interaction_ids: list, boundary: str | None = None,
                evidence=None, self_doubt: str | None = None, technique: str = "chain-composition") -> dict:
        role = self.roles.get(proposer)
        if role.is_system or role.is_triager:
            raise ValidationError("a chain is proposed by a specialist, not a system pass")
        if not isinstance(links, list) or len(links) < 2:
            raise ValidationError("a chain needs at least two links")
        claims = [self.store.get(cid) for cid in links]
        if len({c.get("asset_id") for c in claims}) != 1:
            raise ValidationError("a chain must stay on one target asset")
        producers = {c.get("produced_by") for c in claims}
        if producers == {proposer}:
            raise ValidationError(
                "a chain cannot be self-assembled: at least one link must be owned by another agent "
                "and confirmed by that agent's answer"
            )

        if isinstance(contributions, dict):
            contribution_list = [
                {"claim_id": cid, "contributes": contributions[cid]} for cid in links
            ]
        elif isinstance(contributions, list):
            contribution_list = list(contributions)
        else:
            raise ValidationError("contributions must map each link to one of the contribution roles")
        if [c.get("claim_id") for c in contribution_list] != links:
            raise ValidationError("contributions must follow link order")
        for item in contribution_list:
            if item.get("contributes") not in CONTRIBUTIONS:
                raise ValidationError(f"contributes must be one of {sorted(CONTRIBUTIONS)}")

        answers = self.answered_interactions(interaction_ids)
        if not answers or any(a is None or not a.get("answered") for a in answers.values()):
            raise ValidationError("every interaction id must exist and be answered")
        if any(a.get("verdict") == "denies" for a in answers.values()):
            raise ValidationError("a link owner denied the required precondition; the chain cannot stand")
        if not any(a.get("responder") != proposer for a in answers.values()):
            raise ValidationError("no other agent answered a link question")

        self_doubt = self_doubt or (
            f"If {links[0]} supplies only a narrower form of the required {contribution_list[0]['contributes']} "
            f"than {links[1]} consumes, or an ordering/cooldown control sits between them, the handoff "
            "fails and the chain is a test plan rather than an exploit."
        )
        ev = evidence or [{"kind": "claim", "ref": cid, "note": "chain link"} for cid in links]
        claim = {
            "target_component": f"chain:{claims[0].get('asset_id')}:{'->'.join(links)}",
            "asset_id": claims[0].get("asset_id"),
            "claim_type": "chain_proposal",
            "origin": "chain",
            "hypothesis": hypothesis,
            "evidence": ev,
            "self_doubt": self_doubt,
            "produced_by": proposer,
            "links": links,
            "role_of_each_link": contribution_list,
            "base_severities": {
                c["id"]: c.get("severity") if c["status"] == "poc-confirmed" else "unverified"
                for c in claims
            },
            "proposed_severity": proposed_severity,
            "boundary": boundary,
            "interaction_ids": interaction_ids,
            "technique": technique,
            "meta": {"component_class": f"chain:{claims[0].get('asset_id')}"},
        }
        stored = self.store.submit(claim, role=role)
        append_jsonl(Path(self.store.root) / "chain_proposals.jsonl", {
            "claim_id": stored["id"], "proposer": proposer, "links": links,
            "proposed_severity": proposed_severity, "status": stored["status"],
            "interaction_ids": interaction_ids, "at": utc_now(),
        })
        self.project()
        return stored

    # ------------------------------------------------------------------ projection
    def project(self) -> dict:
        chains = self.store.chains()
        partial = []
        for chain in chains:
            if chain["status"] == "partially-confirmed":
                partial.append({
                    "chain_id": chain["id"], "links": chain.get("links"),
                    "proposed_severity": chain.get("proposed_severity"),
                    "reason": chain.get("partial_reason"),
                    "link_severities": {
                        cid: self.store.get(cid).get("severity") for cid in chain.get("links", [])
                    },
                    "note": "The end-to-end handoff failed; the links are reported at their own verified severity.",
                })
        write_json(Path(self.store.root) / "partially_confirmed_chains.json", {
            "engagement_id": self.store.engagement_id, "chains": partial, "at": utc_now(),
        })
        return {"chains": len(chains), "partial": len(partial)}
