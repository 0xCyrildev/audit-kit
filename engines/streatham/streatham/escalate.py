"""Escalate findings: challenge them, then let their author answer.

The coverage campaign ends with claims in the store, not with findings. This module moves those
claims through the adversarial edge the harness already enforces: a different role attacks an
unverified claim, and the claim's author answers the challenge. It does not confirm anything.
A rebutted claim still needs the triager; a concession is a rejection, not a pass.

The two dispatches are separate on purpose. The challenger and the author are different roles
with different prompts, and the harness checks both identities. A dry run computes the pairing
without writing an assignment or launching anything.
"""

from __future__ import annotations

from .errors import BudgetExhausted, RoleError, ValidationError
from .executor import dispatch
from .util import utc_now

CHALLENGE_TYPES = {"vulnerability", "control_observation", "recon_observation"}


def _not_dispatchable(orch) -> set:
    """Roles the engagement did not authorize for dispatch cannot be assigned work."""
    return {role_id for role_id in orch.roles.roles if role_id not in set(orch.agents)}


def _assignment(orch, claim: dict, record: bool) -> dict:
    try:
        return orch.pairing.assign(claim, exclude=_not_dispatchable(orch), record=record)
    except RoleError as exc:
        return {"error": str(exc)}


def plan(orch, limit: int = 5) -> dict:
    """What escalation would do now. Reads state; writes nothing."""
    claims = orch.store.all()
    challenges, responses, skipped = [], [], []
    for claim in claims:
        if len(challenges) >= max(0, int(limit)):
            break
        if claim.get("status") != "unverified" or claim.get("claim_type") not in CHALLENGE_TYPES:
            continue
        assignment = _assignment(orch, claim, record=False)
        if assignment.get("error"):
            skipped.append({"claim": claim["id"], "why": assignment["error"]})
            continue
        challenges.append({
            "claim": claim["id"],
            "producer": claim.get("produced_by"),
            "challenger": assignment["challenger"],
            "round": assignment.get("round"),
            "why": f"challenge {claim['id']} as {assignment['challenger']}",
        })
    for claim in claims:
        if claim.get("status") != "challenged":
            continue
        challenge = orch.store.open_challenge(claim["id"])
        if challenge is None:
            continue
        producer = claim.get("produced_by")
        if producer not in orch.agents:
            skipped.append({"claim": claim["id"], "challenge": challenge["id"],
                            "why": f"author {producer} is not in this engagement's dispatched agents"})
            continue
        responses.append({
            "claim": claim["id"],
            "challenge": challenge["id"],
            "responder": producer,
            "attack_type": challenge.get("attack_type"),
            "why": f"answer {challenge['id']} on {claim['id']} as {producer}",
        })
    return {
        "at": utc_now(),
        "challenges": challenges,
        "responses": responses,
        "skipped": skipped,
        "claims": len(claims),
    }


def run(orch, agent: str, limit: int = 5, run: bool = False, respond: bool = True,
        timeout: int = 900, runner=None, agents: dict | None = None) -> dict:
    """Dispatch the challenges, then the responses, stopping at the cap or the budget.

    A failed challenge dispatch leaves the claim unverified and the failure recorded. A failed
    response leaves the challenge open. Neither is retried inside this call: a repeated failure
    is a signal about the material, not a reason to spend the budget twice.
    """
    if run and not orch.agents:
        raise ValidationError("escalation needs at least one dispatched agent")
    planned = plan(orch, limit=limit)
    result = {
        "at": planned["at"],
        "ran": bool(run),
        "agent": agent,
        "planned": planned,
        "challenges": [],
        "responses": [],
        "skipped": list(planned["skipped"]),
        "stop": "dry_run" if not run else "cap",
    }
    if not run:
        return result

    for row in planned["challenges"]:
        role = row["challenger"]
        if not orch.budget.can_start(role):
            result["stop"] = "budget_exhausted"
            break
        try:
            # Record the pairing only when the challenge is actually attempted.
            assignment = _assignment(orch, orch.store.get(row["claim"]), record=True)
            if assignment.get("error"):
                result["skipped"].append({"claim": row["claim"], "why": assignment["error"]})
                continue
            record = dispatch(orch, role, 1, agent, run=True, submit=True,
                              timeout=timeout, runner=runner, agents=agents,
                              task="challenge", claim_id=row["claim"])
        except (BudgetExhausted, ValidationError, RoleError) as exc:
            result["skipped"].append({"claim": row["claim"], "why": str(exc)})
            result["stop"] = "budget_exhausted" if isinstance(exc, BudgetExhausted) else "dispatch_error"
            break
        result["challenges"].append({
            "claim": row["claim"], "challenger": role,
            "filed": record.get("filed") or [], "errors": record.get("errors") or [],
        })

    if respond:
        for claim in orch.store.all():
            if claim.get("status") != "challenged":
                continue
            challenge = orch.store.open_challenge(claim["id"])
            if challenge is None:
                continue
            producer = claim.get("produced_by")
            if producer not in orch.agents:
                result["skipped"].append({
                    "claim": claim["id"], "challenge": challenge["id"],
                    "why": f"author {producer} is not in this engagement's dispatched agents",
                })
                continue
            if not orch.budget.can_start(producer):
                result["stop"] = "budget_exhausted"
                break
            try:
                record = dispatch(orch, producer, 1, agent, run=True, submit=True,
                                  timeout=timeout, runner=runner, agents=agents,
                                  task="respond", claim_id=claim["id"],
                                  challenge_id=challenge["id"])
            except (BudgetExhausted, ValidationError, RoleError) as exc:
                result["skipped"].append({"claim": claim["id"], "challenge": challenge["id"],
                                          "why": str(exc)})
                result["stop"] = "budget_exhausted" if isinstance(exc, BudgetExhausted) else "dispatch_error"
                break
            result["responses"].append({
                "claim": claim["id"], "challenge": challenge["id"],
                "responder": producer, "responded": record.get("responded"),
                "errors": record.get("errors") or [],
            })
    return result
