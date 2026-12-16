"""Mid-engagement learning, made accountable.

Before a new pass, an agent checks its own rejections, relevant peer rejections, and peer-confirmed
techniques. If that surfaces a pattern, the orchestrator refuses the next pass until the agent logs a
concrete adjustment with source claim ids, a precise observed pattern, and a specific change. Vague
"try harder" records are auto-rejected. The triager reviews the records at the end: does the pattern
actually follow from the sources, and did the agent apply the change in later claims?
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from .errors import AdjustmentRequired, RoleError, ValidationError
from .util import (
    append_jsonl, component_class, read_jsonl, utc_now, write_json,
)

TRIGGER_TYPES = {"own_rejection_pattern", "peer_rejection_signal", "peer_confirmed_technique"}
GENERIC_PATTERNS = (
    "try harder", "be more careful", "my approach", "didn't work", "not working",
    "seems wrong", "need to improve", "more focus", "better results",
)
GENERIC_CHANGES = (
    "try harder", "be more careful", "do better", "improve my approach",
    "pivot to a completely different", "switch to a completely different", "give up",
    "look deeper", "think more",
)
PATTERN_MARKERS = ("because", "every", "all ", "same ", "consistent", "repeated", "pattern", "recurring")
CHANGE_MARKERS = (
    "assume", "assumption", "technique", "check", "scan", "test", "probe", "narrow",
    "widen", "drop", "borrow", "reverse", "constrain", "enumerate", "instrument",
)


class AdjustmentLedger:
    def __init__(self, store, roles):
        self.store = store
        self.roles = roles
        self.path = Path(store.root) / "adjustments.jsonl"
        self.propagation_path = Path(store.root) / "technique_propagation.jsonl"

    # ------------------------------------------------------------------ signals
    def signals(self, agent_id: str) -> list:
        role = self.roles.get(agent_id)
        if role.is_system or role.is_triager:
            return []
        claims = self.store.all()
        out = []
        own = [c for c in claims
               if c.get("produced_by") == agent_id and c["status"] == "rejected"]
        out.extend(self._rejection_groups(own, "own_rejection_pattern", agent_id, "own"))
        peers = [c for c in claims
                 if c.get("produced_by") != agent_id and c["status"] == "rejected"
                 and (c.get("attack_class") in role.attack_classes or "*" in role.attack_classes)]
        out.extend(self._rejection_groups(peers, "peer_rejection_signal", agent_id, "peer"))
        confirmed = [c for c in claims
                     if c.get("produced_by") != agent_id and c["status"] == "poc-confirmed"
                     and (c.get("attack_class") in role.attack_classes or "*" in role.attack_classes)]
        for claim in confirmed[:6]:
            technique = str(claim.get("technique") or "").strip()
            if not technique:
                continue
            role_techniques = set(role.raw.get("techniques") or [])
            if technique in role_techniques:
                continue
            out.append({
                "type": "peer_confirmed_technique",
                "source_claim_ids": [claim["id"]],
                "attack_class": claim.get("attack_class"),
                "technique": technique,
                "pattern_observed": (
                    f"{claim['produced_by']} confirmed the technique '{technique}' on "
                    f"{claim.get('target_component')} ({claim['id']}); the same technique is outside "
                    f"{agent_id}'s configured playbook, because it crossed a specialty boundary, and "
                    "that is a pattern worth borrowing rather than isolated noise."
                ),
            })
        return out

    def _rejection_groups(self, claims, trigger_type, agent_id, who):
        groups = defaultdict(list)
        for claim in claims:
            code = claim.get("rejection_code") or "other"
            groups[(claim.get("attack_class") or "unknown", code)].append(claim)
        out = []
        for (attack_class, code), group in sorted(groups.items(), key=lambda kv: str(kv[0])):
            if len(group) < 2:
                continue
            ids = [c["id"] for c in group]
            out.append({
                "type": trigger_type,
                "source_claim_ids": ids,
                "attack_class": attack_class,
                "rejection_code": code,
                "pattern_observed": (
                    f"{len(group)} {attack_class} claims from {who} were rejected with code {code} "
                    f"({', '.join(ids)}). This is a repeated assumption/precondition failure, not "
                    "one noisy rejection."
                ),
            })
        return out

    # ------------------------------------------------------------------ gate
    def gate(self, agent_id: str, pass_no: int) -> list:
        signals = self.signals(agent_id)
        if not signals:
            return []
        adjustments = self._latest()
        usable = [
            a for a in adjustments.values()
            if a.get("agent_id") == agent_id
            and a.get("status") in {"proposed", "accepted"}
            and int(a.get("applies_from_pass", 10**9)) <= pass_no
        ]
        covered = set()
        for adjustment in usable:
            covered |= set(adjustment.get("trigger", {}).get("source_claim_ids") or [])
        if covered:
            for signal in signals:
                if not (set(signal["source_claim_ids"]) & covered):
                    break
            else:
                return signals
        raise AdjustmentRequired(
            f"{agent_id} has learning signal before pass {pass_no} but no valid adjustment record "
            "covering it; log an adjustment before the next pass",
            signals=signals,
        )

    # ------------------------------------------------------------------ proposal
    def propose(self, agent_id: str, trigger_type: str, source_claim_ids: list,
                pattern_observed: str, change: str, applies_from_pass: int,
                assumptions_changed: str | None = None) -> dict:
        role = self.roles.get(agent_id)
        if role.is_system or role.is_triager:
            raise RoleError("system passes and the triager do not make specialist adjustments")
        if trigger_type not in TRIGGER_TYPES:
            raise ValidationError(f"trigger.type must be one of {sorted(TRIGGER_TYPES)}")
        if not isinstance(source_claim_ids, list) or not source_claim_ids:
            raise ValidationError("an adjustment needs source_claim_ids; without them it is an assertion")
        sources = []
        for cid in source_claim_ids:
            sources.append(self.store.get(cid))
        problem = self._trigger_problem(agent_id, trigger_type, sources)
        if problem:
            return self._store_proposed(agent_id, trigger_type, source_claim_ids,
                                        pattern_observed, change, applies_from_pass,
                                        rejected_reason=problem, assumptions_changed=assumptions_changed)
        pattern_problem = self._pattern_problem(agent_id, trigger_type, sources, pattern_observed)
        change_problem = self._change_problem(role, change)
        reason = pattern_problem or change_problem
        return self._store_proposed(agent_id, trigger_type, source_claim_ids, pattern_observed,
                                    change, applies_from_pass, rejected_reason=reason,
                                    assumptions_changed=assumptions_changed)

    def _trigger_problem(self, agent_id, trigger_type, sources):
        if trigger_type in {"own_rejection_pattern", "peer_rejection_signal"}:
            if len(sources) < 2:
                return "one rejection is noise; the bar is 2+ instances with the same rejection code"
            if any(s["status"] != "rejected" for s in sources):
                return "rejection-pattern sources must all be rejected claims"
            if trigger_type == "own_rejection_pattern" and any(s.get("produced_by") != agent_id for s in sources):
                return "own_rejection_pattern sources must be this agent's own claims"
            if trigger_type == "peer_rejection_signal" and any(s.get("produced_by") == agent_id for s in sources):
                return "peer_rejection_signal sources must come from other agents"
            codes = {(s.get("attack_class"), s.get("rejection_code")) for s in sources}
            if len(codes) != 1:
                return "the sources do not share attack class and rejection code; that is not a pattern"
        if trigger_type == "peer_confirmed_technique":
            if len(sources) < 1:
                return "a peer-confirmed technique needs its confirmed source claim"
            if any(s["status"] != "poc-confirmed" for s in sources):
                return "a peer-confirmed technique source must be poc-confirmed"
            if any(s.get("produced_by") == agent_id for s in sources):
                return "the technique source must belong to another agent"
            if not any(str(s.get("technique") or "").strip() for s in sources):
                return "the confirmed source names no technique to borrow"
        return None

    def _pattern_problem(self, agent_id, trigger_type, sources, pattern_observed):
        if not isinstance(pattern_observed, str) or len(pattern_observed.strip()) < 60:
            return ("pattern_observed must state the repeated pattern precisely (>=60 chars), "
                    "not restate a single rejection")
        low = pattern_observed.lower()
        if any(vague in low for vague in GENERIC_PATTERNS):
            return "pattern_observed is a generic mood, not a pattern"
        if not any(marker in low for marker in PATTERN_MARKERS):
            return "pattern_observed must explain the recurrence (because/every/same/consistent/pattern)"
        if trigger_type in {"own_rejection_pattern", "peer_rejection_signal"}:
            ids = {s["id"] for s in sources}
            if len(ids) < 2:
                return "a rejection pattern needs at least two source ids"
        return None

    def _change_problem(self, role, change):
        if not isinstance(change, str) or len(change.strip()) < 40:
            return "change must name the specific thing this agent will do differently (>=40 chars)"
        low = change.lower()
        if any(vague in low for vague in GENERIC_CHANGES):
            return "change is vague or is abandonment; name a technique, assumption, or target constraint"
        if not any(marker in low for marker in CHANGE_MARKERS):
            return "change does not name an actionable technique/assumption/scope adjustment"
        from .claims import policy_violation
        if policy_violation(change):
            return "change proposes touching scope/authorization or live exploitation; that is a policy violation"
        return None

    def _store_proposed(self, agent_id, trigger_type, source_ids, pattern, change,
                        applies_from_pass, rejected_reason=None, assumptions_changed=None):
        events = read_jsonl(self.path)
        n = sum(1 for e in events if e.get("event") == "proposed")
        record = {
            "event": "proposed", "id": f"ADJ-{n + 1:04d}", "agent_id": agent_id,
            "trigger": {
                "type": trigger_type, "source_claim_ids": list(source_ids),
                "pattern_observed": pattern,
            },
            "change": change,
            "assumptions_changed": assumptions_changed,
            "applies_from_pass": int(applies_from_pass),
            "status": "rejected" if rejected_reason else "proposed",
            "auto_rejected": bool(rejected_reason),
            "rejection_reason": rejected_reason,
            "at": utc_now(),
        }
        append_jsonl(self.path, record)
        if rejected_reason is None and trigger_type == "peer_confirmed_technique":
            for cid in source_ids:
                src = self.store.get(cid)
                append_jsonl(self.propagation_path, {
                    "event": "borrow", "adjustment_id": record["id"],
                    "source_claim_id": cid, "source_agent": src.get("produced_by"),
                    "borrower": agent_id, "technique": src.get("technique"),
                    "at": utc_now(),
                })
        return record

    # ------------------------------------------------------------------ review
    def review_all(self, reviewer: str = "triager") -> dict:
        role = self.roles.get(reviewer)
        if not role.is_triager:
            raise RoleError("only the triager reviews adjustments")
        latest = self._latest()
        claims = self.store.all()
        per_agent = defaultdict(lambda: {"proposed": 0, "accepted": 0, "rejected": 0,
                                         "credibility_marks": 0, "adjustments": []})
        for adj in latest.values():
            entry = per_agent[adj["agent_id"]]
            entry["proposed"] += 1
            entry["adjustments"].append(adj["id"])
            if adj["status"] != "proposed":
                entry[adj["status"]] += 1
                if adj["status"] == "rejected":
                    entry["credibility_marks"] += 1
                continue
            sources = []
            missing = []
            for cid in adj["trigger"]["source_claim_ids"]:
                claim = self.store.get(cid)
                if claim is None:
                    missing.append(cid)
                else:
                    sources.append(claim)
            problem = None
            if missing:
                problem = f"source claims no longer exist: {missing}"
            else:
                problem = self._trigger_problem(adj["agent_id"], adj["trigger"]["type"], sources)
            if problem is None:
                problem = self._pattern_problem(
                    adj["agent_id"], adj["trigger"]["type"], sources,
                    adj["trigger"]["pattern_observed"],
                )
            if problem is None:
                applied = [
                    c for c in claims
                    if c.get("produced_by") == adj["agent_id"]
                    and c.get("adjustment_id") == adj["id"]
                ]
                later = [
                    c for c in claims
                    if c.get("produced_by") == adj["agent_id"]
                    and int(c.get("pass", 0)) >= int(adj.get("applies_from_pass", 0))
                    and c.get("id") != adj["id"]
                ]
                if applied:
                    pass
                elif later:
                    problem = ("adjustment was logged but no subsequent claim from this agent records "
                               "adjustment_id; the stated change was not applied")
                else:
                    # No subsequent pass occurred; cannot judge application. Leave open, no mark.
                    self._record_review(adj, "proposed", "no subsequent pass to observe application",
                                        reviewer, credibility=False, applied=[])
                    continue
            if problem:
                self._record_review(adj, "rejected", problem, reviewer, credibility=True, applied=[])
                entry["rejected"] += 1
                entry["credibility_marks"] += 1
            else:
                applied_ids = [c["id"] for c in claims
                               if c.get("produced_by") == adj["agent_id"]
                               and c.get("adjustment_id") == adj["id"]]
                self._record_review(adj, "accepted", "pattern follows from sources and was applied",
                                    reviewer, credibility=False, applied=applied_ids)
                entry["accepted"] += 1
        review = {
            "engagement_id": self.store.engagement_id,
            "reviewer": reviewer, "at": utc_now(),
            "agents": dict(per_agent),
            "note": "A rejected adjustment marks credibility; accepted peer-technique borrows are "
                    "promotion signals for the post-engagement meta-review.",
        }
        write_json(Path(self.store.root) / "adjustment_review.json", review)
        return review

    def _record_review(self, adj, status, reason, reviewer, credibility, applied):
        append_jsonl(self.path, {
            "event": "review", "id": adj["id"], "status": status, "reason": reason,
            "reviewer": reviewer, "credibility_mark": credibility, "applied_claims": applied,
            "at": utc_now(),
        })
        if status == "accepted" and adj["trigger"]["type"] == "peer_confirmed_technique":
            for cid in adj["trigger"]["source_claim_ids"]:
                append_jsonl(self.propagation_path, {
                    "event": "promotion_candidate", "adjustment_id": adj["id"],
                    "source_claim_id": cid, "borrower": adj["agent_id"],
                    "status": "cross-specialty technique confirmed and applied", "at": utc_now(),
                })

    def _latest(self) -> dict:
        records = {}
        for event in read_jsonl(self.path):
            if event.get("event") == "proposed":
                records[event["id"]] = dict(event)
            elif event.get("event") == "review":
                base = records.get(event["id"])
                if base:
                    base["status"] = event["status"]
                    base["review_reason"] = event.get("reason")
                    base["credibility_mark"] = event.get("credibility_mark")
                    base["applied_claims"] = event.get("applied_claims")
        return records

    def all(self) -> list:
        return sorted(self._latest().values(), key=lambda a: a["id"])

    def credibility(self, agent_id: str) -> int:
        adm = self._latest()
        return sum(1 for a in adm.values()
                   if a.get("agent_id") == agent_id and a.get("credibility_mark"))

    def snapshot(self) -> dict:
        return {"adjustments": self.all(), "propagation": read_jsonl(self.propagation_path)}
