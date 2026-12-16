"""Adversarial pairing with rotation.

Every claim above `unverified` is attacked by a specialist who did not produce it. The pairing is not
a fixed buddy system: it is deterministic per claim (reproducible), but weighted against repeating
the same challenger/producer pair, against using one challenger repeatedly, and against a challenger
from the exact same sub-discipline. The whole candidate list, weights and winner are logged, so a
human can see whether the rotation actually rotated.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

from .errors import RoleError
from .util import append_jsonl, read_jsonl, utc_now


class Pairing:
    def __init__(self, root: Path, engagement_id: str, registry, secret: str = ""):
        self.root = Path(root)
        self.path = self.root / "pairing.jsonl"
        self.engagement_id = engagement_id
        self.registry = registry
        self.secret = <KV:1> or engagement_id

    def _seed(self, claim_id: str, round_no: int) -> int:
        digest = hashlib.sha256(f"{self.secret}|{claim_id}|{round_no}".encode()).hexdigest()
        return int(digest[:16], 16)

    def _history(self) -> list:
        return read_jsonl(self.path)

    def assign(self, claim: dict, round_no: int = 1, exclude=(), chain_links=None,
               record: bool = True) -> dict:
        history = self._history()
        excluded = set(exclude)
        if claim.get("claim_type") == "chain_proposal":
            excluded.add(claim.get("produced_by"))
        candidates = self.registry.challenge_candidates(claim, exclude=excluded)
        candidates = [r for r in candidates if not r.is_triager and r.challenge_capable]
        if not candidates:
            raise RoleError(f"no eligible adversarial challenger for {claim.get('id')}")

        producer = claim.get("produced_by")
        last_for_producer = None
        for event in reversed(history):
            if event.get("producer") == producer:
                last_for_producer = event.get("challenger")
                break
        pair_counts = {}
        challenger_totals = {}
        recency = {}
        for idx, event in enumerate(history):
            key = (event.get("producer"), event.get("challenger"))
            pair_counts[key] = pair_counts.get(key, 0) + 1
            challenger_totals[event.get("challenger")] = challenger_totals.get(event.get("challenger"), 0) + 1
            recency[event.get("challenger")] = idx

        claim_domain = (claim.get("attack_class") or claim.get("claim_type") or "").split("_")[0]
        score = {}
        for role in candidates:
            pair = pair_counts.get((producer, role.id), 0)
            total = challenger_totals.get(role.id, 0)
            same_discipline = role.domain == producer.split(".")[0] if producer else False
            # Penalise repetition; reward a challenger who knows the class but is from a different
            # discipline, so the challenge attacks an assumption rather than restating it.
            value = -2.0 * pair - 0.35 * total
            if last_for_producer == role.id:
                value -= 3.0
            if same_discipline:
                value -= 0.4
            else:
                value += 0.5
            if claim.get("attack_class") in role.challenge_domains or "*" in role.challenge_domains:
                value += 0.6
            # Deterministic jitter breaks ties without making the choice a fixed order.
            jitter = (int(hashlib.sha256(
                f"{self.secret}|{claim.get('id')}|{round_no}|{role.id}".encode()
            ).hexdigest()[:8], 16) / 0xFFFFFFFF)
            value += jitter * 0.25
            score[role.id] = value

        weights = {rid: math.exp(val) for rid, val in score.items()}
        total_weight = sum(weights.values())
        pick = self._seed(str(claim.get("id")), round_no) / float(1 << 64)
        upto = 0.0
        selected = None
        for rid in sorted(weights):
            upto += weights[rid] / total_weight
            if pick <= upto:
                selected = rid
                break
        selected = selected or sorted(weights)[-1]

        assignment = {
            "event": "assignment", "engagement_id": self.engagement_id,
            "claim_id": claim.get("id"), "producer": producer, "challenger": selected,
            "round": round_no, "candidates": sorted(weights),
            "weights": {k: round(v, 4) for k, v in sorted(weights.items())},
            "last_for_producer": last_for_producer, "at": utc_now(),
        }
        if record:
            append_jsonl(self.path, assignment)
        return assignment

    def assign_chain(self, chain: dict, link_claims: list, round_no: int = 1) -> dict:
        exclude = {chain.get("produced_by")}
        for link in link_claims:
            exclude.add(link.get("produced_by"))
        return self.assign(chain, round_no=round_no, exclude=exclude)

    def rotation_report(self) -> dict:
        events = self._history()
        pairs = {}
        challengers = {}
        producers = {}
        for ev in events:
            key = f"{ev.get('producer')} -> {ev.get('challenger')}"
            pairs[key] = pairs.get(key, 0) + 1
            challengers[ev.get("challenger")] = challengers.get(ev.get("challenger"), 0) + 1
            producers[ev.get("producer")] = producers.get(ev.get("producer"), 0) + 1
        top_pair = max(pairs.values(), default=0)
        return {
            "assignments": len(events),
            "pairs": pairs,
            "challengers": challengers,
            "producers": producers,
            "most_repeated_pair": top_pair,
            "single_challenger_dominance": (
                max(challengers.values(), default=0) / len(events) if events else 0.0
            ),
        }
