"""The claim store: append-only events, derived status, gates that refuse.

The store is the only place a claim's state changes. Agents append *events*; status is never written
by an agent, and never written directly by a caller either. `create` starts a claim at `unverified`;
every later state is the result of a `transition` event whose kind is the only legal gate for that
edge. `verify()` replays the log and refuses a history that could not have happened.

The rules encoded here, not merely documented:

* no confirmation without adversarial challenge: `poc-confirmed` requires a challenge by somebody
  other than the producer and a rebuttal by the producer;
* rotation: the same challenger may not challenge the same claim twice;
* the three-run rule: a confirmation needs at least two distinct exploit variants that succeeded and
  one negative control that stayed clean, all from clean snapshots;
* compounds and chains: every constituent/link must be independently `poc-confirmed` before the
  composite may be confirmed;
* missing self-doubt, an out-of-mandate claim, a chain with no cross-agent interaction and a
  self-assembled chain are not dropped: they are stored as rejected hypotheses, so the kill is
  auditable;
* scope is consulted before a claim is stored. An out-of-scope asset raises; it is not a rejection.

This module deliberately contains no network code and no sandbox code. It records what happened.
"""

from __future__ import annotations

import re
from contextlib import contextmanager
from pathlib import Path

from . import claims as C
from . import severity as S
from .errors import RoleError, ScopeError, StoreError, TransitionError, ValidationError
from .util import (
    append_jsonl,
    clamp,
    component_class,
    ensure_dir,
    file_lock,
    jaccard,
    normalize_component,
    read_json,
    read_jsonl,
    sha256_text,
    tokens,
    utc_now,
    write_json,
)

CLAIM_ID_RE = re.compile(r"^C-\d{4,}$")
CHALLENGE_ID_RE = re.compile(r"^CH-\d{4,}$")
TRIAGE_ID_RE = re.compile(r"^TR-\d{4,}$")

EVENT_TYPES = {"create", "transition", "evidence", "patch", "flag"}

# The only legal edges, and the gate kind that permits each one. A transition event that
# claims any other edge is refused when the log is folded and again by verify().
TRANSITIONS = {
    ("unverified", "challenged"): "challenge",
    ("unverified", "rejected"): "reject",
    ("unverified", "unconfirmed-theoretical"): "theoretical",
    ("challenged", "rebutted"): "rebuttal",
    ("challenged", "rejected"): "concede",
    ("rebutted", "challenged"): "challenge",
    ("rebutted", "poc-confirmed"): "triage",
    ("rebutted", "statically-confirmed"): "triage",
    ("rebutted", "partially-confirmed"): "triage",
    ("rebutted", "rejected"): "triage",
    ("rebutted", "unconfirmed-theoretical"): "theoretical",
    ("unconfirmed-theoretical", "challenged"): "challenge",
    ("unconfirmed-theoretical", "rejected"): "reject",
    ("partially-confirmed", "poc-confirmed"): "triage",
    ("partially-confirmed", "rejected"): "triage",
}

# Two confirmation tracks, never merged: executed (poc-confirmed) and source-proof
# (statically-confirmed). A static finding is real as a code defect but was never run.
FINDING_STATUSES = {"poc-confirmed", "partially-confirmed", "statically-confirmed"}

CHALLENGE_ATTACKS = {
    "wrong_precondition",
    "missing_evidence",
    "mitigation_exists",
    "impact_overstated",
    "alternative_explanation",
    "not_reachable",
    "control_blocks",
    "link_false",
    "harness_flaw",
}

TRIAGE_VERDICTS = {"confirmed", "static-confirmed", "rejected", "partial", "theoretical",
                   "unclear", "insufficient"}

GENERIC_REVIEW = (
    "i disagree",
    "not convincing",
    "needs more work",
    "seems wrong",
    "no evidence",
    "tbd",
    "looks good",
    "lgtm",
)

PATCHABLE = {"hypothesis", "self_doubt", "technique", "meta", "provides", "requires"}

REQUIRED_TRIAGE_TEXT = (
    "justification",
    "trigger_preconditions",
    "exploit_path",
    "root_cause",
    "root_cause_fix",
)


def _require(condition, message):
    if not condition:
        raise ValidationError(message)


def _now() -> str:
    return utc_now()


def _next_id(records, prefix: str, width: int = 4) -> str:
    top = 0
    for record in records:
        rid = str(record.get("id", ""))
        if rid.startswith(prefix + "-"):
            try:
                top = max(top, int(rid.split("-", 1)[1]))
            except ValueError as exc:
                raise StoreError(f"malformed id in store: {rid}") from exc
    return f"{prefix}-{top + 1:0{width}d}"


def _assessment(text: str, label: str) -> None:
    _require(isinstance(text, str) and text.strip(), f"{label} is required")
    _require(len(text.strip()) >= 40, f"{label} must state the mechanism (>=40 chars)")
    low = text.lower()
    for phrase in GENERIC_REVIEW:
        if phrase in low:
            raise ValidationError(f"{label} is generic ('{phrase}')")


class ClaimStore:
    def __init__(self, root, engagement_id: str = "engagement", scope=None, roles=None,
                 knowledge=None, allowed_binaries=None, target_root=None):
        self.root = Path(root)
        self.engagement_id = engagement_id
        self.scope = scope
        self.roles = roles
        self.knowledge = knowledge
        self.target_root = Path(target_root) if target_root else None
        # The same allowlist the sandbox will enforce. A manifest accepted here must not be
        # refused at triage time (or vice versa) because two modules kept different defaults.
        self.allowed_binaries = set(allowed_binaries) if allowed_binaries is not None else None
        ensure_dir(self.root)
        try:
            self.root.chmod(0o700)
        except OSError:
            pass
        self.claims_path = self.root / "claims.jsonl"
        self.challenges_path = self.root / "challenges.jsonl"
        self.triages_path = self.root / "triage.jsonl"
        self.legacy_triages_path = self.root / "triages.jsonl"
        self.chain_interactions_path = self.root / "chain_interactions.jsonl"
        self.lock_path = self.root / ".lock"
        # (log signature, events, folded claims). Reading is the hot path for the
        # engines, which call get() in loops; the log is append-only, so a fold is
        # reusable until the file changes on disk or this process appends.
        self._cache = None

    # ---------------------------------------------------------------- reading
    @contextmanager
    def _locked(self):
        with file_lock(self.lock_path):
            yield

    def _signature(self):
        try:
            stat = self.claims_path.stat()
        except OSError:
            return None
        return (stat.st_size, stat.st_mtime_ns)

    def _read_events(self) -> list:
        try:
            rows = read_jsonl(self.claims_path)
        except ValueError as exc:
            raise StoreError(f"corrupt claims log: {exc}") from exc
        for index, row in enumerate(rows, 1):
            if not isinstance(row, dict) or row.get("event") not in EVENT_TYPES:
                raise StoreError(f"claims.jsonl:{index}: not a recognised store event")
        return rows

    def _snapshot(self):
        """(events, folded claims), cached until the log changes."""
        signature = self._signature()
        cache = self._cache
        if signature is not None and cache is not None and cache[0] == signature:
            return cache[1], cache[2]
        events = self._read_events()
        claims = self._fold(events)
        self._cache = (signature, events, claims)
        return events, claims

    def _events(self) -> list:
        return self._snapshot()[0]

    def revisions(self, claim_id: str | None = None) -> list:
        return [e for e in self._events()
                if claim_id is None or e.get("claim_id") == claim_id]

    def _fold(self, events=None) -> dict:
        if events is None:
            return self._snapshot()[1]
        claims: dict = {}
        for index, event in enumerate(events, 1):
            cid = event.get("claim_id")
            kind = event.get("event")
            if not isinstance(cid, str) or not CLAIM_ID_RE.match(cid):
                raise StoreError(f"claims.jsonl:{index}: bad claim id {cid!r}")
            if kind == "create":
                if cid in claims:
                    raise StoreError(f"claims.jsonl:{index}: {cid} created twice")
                body = event.get("claim")
                if not isinstance(body, dict):
                    raise StoreError(f"claims.jsonl:{index}: {cid} create without claim body")
                claim = dict(body)
                claim.update({
                    "id": cid,
                    "context": event.get("context"),
                    "status": "unverified",
                    "severity": None,
                    "created_at": event.get("at"),
                    "updated_at": event.get("at"),
                    "challengers": [],
                    "flags": {},
                    "evidence": list(body.get("evidence") or []),
                })
                claims[cid] = claim
                continue
            if cid not in claims:
                raise StoreError(f"claims.jsonl:{index}: {kind} before create for {cid}")
            claim = claims[cid]
            if kind == "transition":
                source = event.get("from")
                target = event.get("to")
                if source != claim["status"]:
                    raise StoreError(
                        f"claims.jsonl:{index}: {cid} transition says from {source!r} "
                        f"but status is {claim['status']!r}"
                    )
                expected = TRANSITIONS.get((source, target))
                if expected is None:
                    raise StoreError(f"claims.jsonl:{index}: {cid} illegal {source} -> {target}")
                if event.get("kind") != expected:
                    raise StoreError(
                        f"claims.jsonl:{index}: {cid} {source}->{target} lacks its {expected} gate"
                    )
                if target == "challenged":
                    challenger = event.get("challenger")
                    if not challenger or challenger == claim.get("produced_by"):
                        raise StoreError(f"claims.jsonl:{index}: {cid} challenged by its author")
                    claim["challengers"] = list(claim.get("challengers") or [])
                    if challenger in claim["challengers"]:
                        raise StoreError(
                            f"claims.jsonl:{index}: {cid} challenged twice by {challenger}"
                        )
                    claim["challengers"].append(challenger)
                claim["status"] = target
                claim["updated_at"] = event.get("at")
                claim["severity"] = event.get("severity")
                for field in ("rejection_code", "rejection_reason", "triage_id", "partial_reason",
                              "catalog_reason", "confidence", "justification", "auto_rejected"):
                    if field in event:
                        claim[field] = event[field]
                if "flags" in event:
                    claim["flags"] = dict(event["flags"])
                continue
            if kind == "evidence":
                items = event.get("items")
                if not isinstance(items, list) or not items:
                    raise StoreError(f"claims.jsonl:{index}: {cid} evidence event with no items")
                claim["evidence"] = list(claim.get("evidence") or []) + list(items)
                claim["updated_at"] = event.get("at")
                continue
            if kind == "patch":
                changes = event.get("changes")
                if not isinstance(changes, dict) or not changes:
                    raise StoreError(f"claims.jsonl:{index}: {cid} empty patch")
                bad = set(changes) - PATCHABLE
                if bad:
                    raise StoreError(f"claims.jsonl:{index}: {cid} patch of non-patchable fields {sorted(bad)}")
                claim.update(changes)
                claim["updated_at"] = event.get("at")
                continue
            if kind == "flag":
                flags = event.get("flags")
                if not isinstance(flags, dict) or not flags:
                    raise StoreError(f"claims.jsonl:{index}: {cid} empty flag event")
                merged = dict(claim.get("flags") or {})
                merged.update(flags)
                claim["flags"] = merged
                claim["updated_at"] = event.get("at")
        return claims

    def get(self, claim_id: str) -> dict | None:
        return self._fold().get(claim_id)

    def all(self, status: str | None = None, claim_type: str | None = None) -> list:
        claims = list(self._fold().values())
        if status:
            claims = [c for c in claims if c.get("status") == status]
        if claim_type:
            claims = [c for c in claims if c.get("claim_type") == claim_type]
        return sorted(claims, key=lambda c: c["id"])

    def verified_claim(self, claim_id: str) -> dict:
        claim = self.get(claim_id)
        if claim is None:
            raise StoreError(f"unknown claim: {claim_id}")
        return claim

    def compounds(self) -> list:
        return [c for c in self.all(claim_type="compound")]

    def chains(self) -> list:
        return [c for c in self.all(claim_type="chain_proposal")]

    # ---------------------------------------------------------------- challenges
    def _challenge_rows(self) -> list:
        try:
            return read_jsonl(self.challenges_path)
        except ValueError as exc:
            raise StoreError(f"corrupt challenge log: {exc}") from exc

    def challenges(self, claim_id: str | None = None) -> list:
        rows = self._challenge_rows()
        if claim_id is None:
            return rows
        return [r for r in rows if r.get("claim_id") == claim_id]

    def challenge(self, challenge_id: str) -> dict:
        for row in self._challenge_rows():
            if row.get("event") == "challenge" and row.get("id") == challenge_id:
                return row
        raise StoreError(f"unknown challenge: {challenge_id}")

    def open_challenge(self, claim_id: str) -> dict | None:
        rows = self.challenges(claim_id)
        answered = {r.get("challenge_id") for r in rows if r.get("event") == "response"}
        opened = [r for r in rows if r.get("event") == "challenge" and r["id"] not in answered]
        return opened[-1] if opened else None

    def add_challenge(self, claim_id: str, challenger: str, attack_type: str, argument: str,
                      basis: str, actor: str = "pairing",
                      max_rounds: int = 3) -> dict:
        _require(attack_type in CHALLENGE_ATTACKS,
                 f"attack_type must be one of {sorted(CHALLENGE_ATTACKS)}")
        _assessment(argument, "challenge")
        _require(isinstance(basis, str) and len(basis.strip()) >= 20,
                 "challenge basis must name the evidence it reviewed (>=20 chars)")
        _require(isinstance(challenger, str) and challenger.strip(), "challenger is required")
        with self._locked():
            claim = self.verified_claim(claim_id)
            _require(challenger != claim.get("produced_by"),
                     "an author may not challenge its own claim")
            _require(challenger not in (claim.get("challengers") or []),
                     "rotation: this challenger has already challenged this claim")
            kind = TRANSITIONS.get((claim["status"], "challenged"))
            if kind != "challenge":
                raise TransitionError(f"cannot challenge a claim in status {claim['status']}")
            previous = [r for r in self.challenges(claim_id) if r.get("event") == "challenge"]
            _require(len(previous) < max_rounds,
                     f"challenge round cap reached ({max_rounds}); escalate to the triager")
            if self.roles is not None and challenger in self.roles.roles:
                role = self.roles.get(challenger)
                _require(role.challenge_capable,
                         f"{challenger} is not challenge-capable under its role config")
            rows = self._challenge_rows()
            record = {
                "event": "challenge",
                "id": _next_id(rows, "CH"),
                "claim_id": claim_id,
                "challenger": challenger,
                "actor": actor,
                "attack_type": attack_type,
                "argument": argument.strip(),
                "basis": basis.strip(),
                "round": len(previous) + 1,
                "at": _now(),
            }
            append_jsonl(self.challenges_path, record)
            self._transition(claim, "challenged", "challenge", actor,
                             challenger=challenger, challenge_id=record["id"])
            return record

    def respond(self, challenge_id: str, responder: str, outcome: str, argument: str,
                evidence_added=None) -> dict:
        _require(outcome in {"rebut", "concede"}, "outcome must be 'rebut' or 'concede'")
        _assessment(argument, "response")
        evidence_added = evidence_added or []
        if evidence_added:
            C.validate_evidence(evidence_added)
        with self._locked():
            rows = self._challenge_rows()
            challenge = next((r for r in rows if r.get("event") == "challenge"
                              and r.get("id") == challenge_id), None)
            if challenge is None:
                raise StoreError(f"unknown challenge: {challenge_id}")
            if any(r.get("event") == "response" and r.get("challenge_id") == challenge_id
                   for r in rows):
                raise TransitionError("challenge already answered")
            claim = self.verified_claim(challenge["claim_id"])
            _require(claim["status"] == "challenged", "there is no open challenge to answer")
            _require(responder == claim.get("produced_by"), "only the author may answer")
            open_challenge = self.open_challenge(claim["id"])
            _require(open_challenge is not None and open_challenge["id"] == challenge_id,
                     f"the open challenge is {open_challenge['id'] if open_challenge else None}")
            response = {
                "event": "response",
                "id": _next_id([r for r in rows if r.get("event") == "challenge"], "CH"),
                "challenge_id": challenge_id,
                "claim_id": claim["id"],
                "responder": responder,
                "outcome": outcome,
                "argument": argument.strip(),
                "evidence": evidence_added,
                "at": _now(),
            }
            append_jsonl(self.challenges_path, response)
            if outcome == "rebut":
                self._transition(claim, "rebutted", "rebuttal", responder,
                                 challenge_id=challenge_id, response_id=response["id"])
                if evidence_added:
                    self._append_evidence(claim["id"], responder, evidence_added,
                                          note=f"rebuttal to {challenge_id}")
            else:
                self._transition(claim, "rejected", "concede", responder,
                                 rejection_code="precondition_false",
                                 rejection_reason=argument.strip(),
                                 challenge_id=challenge_id, response_id=response["id"])
            return response

    def unresolved_challenge(self, claim_id: str) -> bool:
        rows = self.challenges(claim_id)
        answered = {r.get("challenge_id") for r in rows if r.get("event") == "response"}
        return any(r.get("event") == "challenge" and r["id"] not in answered for r in rows)

    # ---------------------------------------------------------------- submission
    def submit(self, claim: dict, role=None, actor: str | None = None,
               manifest: dict | None = None, context: str | None = None) -> dict:
        """Validate and append a claim. Failing the self-doubt/mandate/interaction gates is
        recorded as a rejection, not silently discarded."""
        _require(isinstance(claim, dict), "claim must be an object")
        claim = dict(claim)
        if role is not None:
            actor = getattr(role, "id", None) or str(role)
        actor = actor or claim.get("produced_by")
        _require(isinstance(actor, str) and actor.strip(), "actor is required")
        _require(claim.get("produced_by") == actor,
                 "produced_by must be the submitting role")
        bad = C.RESERVED_FIELDS & set(claim)
        _require(not bad, f"agents may not set store-owned fields: {sorted(bad)}")
        if self.scope is not None:
            # A hard boundary: out of scope is refused, never recorded as a rejection.
            self.scope.require_asset(claim.get("asset_id") or "", None)
        if self.roles is not None:
            self.roles.get(actor)  # unknown actors are a configuration error

        self._normalize(claim)
        reason = None
        code = None
        self_doubt_error = None
        try:
            C.validate_self_doubt(claim.get("self_doubt", ""), claim["hypothesis"],
                                  claim.get("attack_class", ""))
        except ValidationError as exc:
            self_doubt_error = exc
        if self_doubt_error is not None:
            code, reason = "missing_self_doubt", str(self_doubt_error)

        role_error = None
        if role is not None and self.roles is not None:
            try:
                self.roles.validate_submission(claim, role)
            except (RoleError, ValidationError) as exc:
                role_error = exc
                if code is None:
                    code, reason = "out_of_mandate", str(exc)

        interactions_missing = (claim.get("claim_type") == "chain_proposal"
                                and not claim.get("interaction_ids"))
        if interactions_missing and code is None:
            code = "no_cross_agent_interaction"
            reason = ("a chain proposal must cite at least one answered cross-agent interaction; "
                      "this one carries none")
        self_assembled = (claim.get("claim_type") == "chain_proposal"
                          and role_error is None and self._self_assembled(claim))
        if self_assembled and code is None:
            code = "self_assembled_chain"
            reason = ("every chain link belongs to the proposer and no other agent answered a "
                      "handoff question; a chain may not be self-assembled")
        try:
            C.validate_claim(
                claim,
                require_self_doubt=self_doubt_error is None,
                require_chain_interactions=not interactions_missing,
            )
        except ValidationError as exc:
            if role_error is not None:
                pass  # the mandate kill already stands; structure was checked partly above
            else:
                raise
        self._check_references(claim)
        if self.target_root is not None:
            self._check_evidence_refs(claim.get("evidence") or [])
        if self.knowledge is not None:
            # A citation is a reference to the corpus, so an unknown one is a malformed
            # submission, not a rejection: it would make coverage accounting a lie.
            self.knowledge.validate_refs(claim)
        if claim.get("claim_type") == "chain_proposal" and not interactions_missing:
            self._check_chain_interactions(claim)

        with self._locked():
            events = self._events()
            current = self._fold(events)
            self._refuse_duplicate(current, claim)
            cid = _next_id([{"id": e.get("claim_id")} for e in events if e.get("event") == "create"],
                           "C")
            now = _now()
            prepared = None
            if manifest is not None:
                # Validate before the create event: a refused manifest must not leave a
                # half-created claim behind or burn an id.
                prepared = dict(manifest)
                prepared["claim_id"] = cid
                prepared["asset_id"] = claim["asset_id"]
                C.validate_manifest(prepared, {**claim, "id": cid},
                                    allowed_binaries=self.allowed_binaries)
            body = {k: v for k, v in claim.items() if k not in C.RESERVED_FIELDS}
            self._cache = None
            append_jsonl(self.claims_path, {
                "event": "create", "claim_id": cid, "actor": actor,
                "context": context, "at": now, "claim": body,
            })
            if self.scope is not None and getattr(self.scope, "dry_run", False):
                self._append_event(cid, {
                    "event": "flag", "claim_id": cid, "actor": actor, "at": now,
                    "flags": {"dry_run": True},
                })
            if prepared is not None:
                ensure_dir(self.root / "pocs")
                write_json(self.root / "pocs" / f"{cid}.json", prepared)
                self._append_event(cid, {
                    "event": "flag", "claim_id": cid, "actor": actor, "at": now,
                    "flags": {"poc_manifest_sha256": C.manifest_hash(prepared),
                              "poc_attached_at": now},
                })
            if code is not None:
                self._append_event(cid, {
                    "event": "transition", "claim_id": cid,
                    "from": "unverified", "to": "rejected", "kind": "reject",
                    "actor": "store", "at": now,
                    "rejection_code": code, "rejection_reason": reason or "auto-rejected",
                    "auto_rejected": True,
                })
            return self.get(cid)

    def _normalize(self, claim: dict) -> None:
        _require(claim.get("claim_type") in C.CLAIM_TYPES,
                 f"claim_type must be one of {sorted(C.CLAIM_TYPES)}")
        for field in ("target_component", "hypothesis", "produced_by", "asset_id"):
            _require(isinstance(claim.get(field), str) and claim[field].strip(),
                     f"{field} is required")
        _require(isinstance(claim.get("evidence"), list), "evidence must be a list")
        C.validate_hypothesis(claim["hypothesis"])
        claim.setdefault("origin", "specialist")
        _require(claim["origin"] in C.ORIGINS, f"origin must be one of {sorted(C.ORIGINS)}")
        claim.setdefault("self_doubt", "")
        claim.setdefault("meta", {})
        if claim["claim_type"] == "vulnerability":
            _require(claim.get("attack_class") in C.ATTACK_CLASSES,
                     "attack_class must be from the controlled vocabulary")

    def _self_assembled(self, claim: dict) -> bool:
        producers = {self.get(cid).get("produced_by") for cid in claim.get("links") or []
                     if self.get(cid)}
        return len(producers) == 1 and claim.get("produced_by") in producers

    EVIDENCE_PATH_KINDS = {"code", "config", "doc", "test", "log"}

    def _evidence_ref_problem(self, ref: str) -> str | None:
        """Why ``ref`` does not resolve under the target root, or None when it does."""
        if not ref or "://" in ref:
            return None
        path_part, _, line_part = ref.partition(":")
        if path_part.startswith("/"):
            return f"evidence refs must be relative to the target root: {ref}"
        path_part = path_part.lstrip("./")
        if not path_part:
            return None
        path = self.target_root / path_part
        if not path.exists():
            return f"evidence ref does not resolve under the target root: {ref}"
        if line_part.isdigit() and path.is_file():
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as fh:
                    lines = sum(1 for _ in fh)
            except OSError:
                return None
            if int(line_part) > lines:
                return (f"evidence ref line is past the end of {path_part} "
                        f"({line_part} > {lines}): {ref}")
        return None

    def _check_evidence_refs(self, items: list) -> None:
        """When a target tree is configured, every path evidence ref must resolve in it.

        A citation that points at a file which does not exist (or a line past its end) is a
        fabricated reference, not a finding: it is refused as malformed, before any challenge.
        """
        for item in items:
            if not isinstance(item, dict) or item.get("kind") not in self.EVIDENCE_PATH_KINDS:
                continue
            problem = self._evidence_ref_problem(str(item.get("ref") or "").strip())
            if problem:
                raise ValidationError(problem)

    def check_evidence_refs(self) -> dict:
        """Re-check every stored evidence ref against the configured target root.

        Submission checks only what is submitted while a target is configured. This audits
        the whole log afterwards - e.g. after a claim was filed before the target root was
        set, or after the target moved.
        """
        if self.target_root is None:
            raise StoreError("no target root is configured for this store")
        checked = 0
        unresolved = []
        for claim in self.all():
            for item in claim.get("evidence") or []:
                if not isinstance(item, dict) or item.get("kind") not in self.EVIDENCE_PATH_KINDS:
                    continue
                checked += 1
                problem = self._evidence_ref_problem(str(item.get("ref") or "").strip())
                if problem:
                    unresolved.append({"claim": claim["id"], "ref": item.get("ref"),
                                       "problem": problem})
        return {"checked": checked, "unresolved": unresolved, "ok": not unresolved}

    def _check_references(self, claim: dict) -> None:
        ctype = claim.get("claim_type")
        if ctype == "compound":
            for cid in claim.get("constituents") or []:
                other = self.get(cid)
                _require(other is not None, f"compound names unknown constituent {cid}")
                _require(other.get("asset_id") == claim.get("asset_id"),
                         "a compound must stay on one target asset")
                _require(other.get("claim_type") != "compound",
                         "a compound of compounds is refused; validate the constituents instead")
        if ctype == "chain_proposal":
            statuses = []
            for cid in claim.get("links") or []:
                other = self.get(cid)
                _require(other is not None, f"chain names unknown link {cid}")
                _require(other.get("asset_id") == claim.get("asset_id"),
                         "a chain must stay on one target asset")
                statuses.append(other.get("status"))
            bases = claim.get("base_severities") or {}
            actual = [v for v in bases.values() if v != "unverified"]
            proposed = claim.get("proposed_severity")
            S.validate_severity(proposed)
            if proposed == "critical":
                _require(S.critical_chain_allowed(list(bases.values()), statuses),
                         "a Critical chain needs at least one link already confirmed on its own")
                if actual:
                    _require(S.rank(proposed) <= S.rank(S.chain_ceiling(actual, claim.get("boundary"))),
                             "proposed chain severity exceeds the escalation ceiling of its "
                             "confirmed links")
            elif actual:
                S.validate_chain_severity(proposed, actual, claim.get("boundary"))

    def _check_chain_interactions(self, claim: dict) -> None:
        rows = read_jsonl(self.chain_interactions_path)
        interactions = {r["id"]: r for r in rows if r.get("event") == "interaction"}
        answers = {r["interaction_id"]: r for r in rows if r.get("event") == "answer"}
        links = set(claim.get("links") or [])
        for iid in claim.get("interaction_ids") or []:
            _require(iid in interactions, f"chain cites unknown interaction {iid}")
            _require(iid in answers, f"chain interaction {iid} is not answered")
            interaction = interactions[iid]
            _require(interaction.get("claim_id") in links,
                     f"interaction {iid} concerns a claim that is not a link")
            _require(answers[iid].get("verdict") != "denies",
                     f"interaction {iid} denied the proposed handoff")
        external = [answers[i] for i in claim["interaction_ids"]
                    if answers[i].get("responder") != claim.get("produced_by")]
        _require(external, "no other agent answered a link question")

    def _refuse_duplicate(self, current: dict, claim: dict) -> None:
        key = (claim.get("asset_id"), normalize_component(claim.get("target_component", "")),
               claim.get("attack_class") or claim.get("claim_type"),
               _norm(claim.get("hypothesis", "")))
        for other in current.values():
            other_key = (other.get("asset_id"), normalize_component(other.get("target_component", "")),
                         other.get("attack_class") or other.get("claim_type"),
                         _norm(other.get("hypothesis", "")))
            if key == other_key:
                raise StoreError(f"duplicate claim: already stored as {other['id']}")

    def attach_poc(self, claim_id: str, actor: str, manifest: dict) -> dict:
        """Freeze the PoC manifest before a claim is challenged. A later swap is refused."""
        with self._locked():
            claim = self.verified_claim(claim_id)
            _require(claim.get("produced_by") == actor, "only the author may attach the PoC")
            _require(claim["status"] == "unverified", "the PoC is frozen once challenged")
            _require(not (claim.get("flags") or {}).get("poc_manifest_sha256"),
                     "a PoC manifest is already attached")
            manifest = dict(manifest)
            manifest["claim_id"] = claim_id
            manifest["asset_id"] = claim["asset_id"]
            C.validate_manifest(manifest, claim, allowed_binaries=self.allowed_binaries)
            digest = C.manifest_hash(manifest)
            self._append_event(claim_id, {
                "event": "flag", "claim_id": claim_id, "actor": actor, "at": _now(),
                "flags": {"poc_manifest_sha256": digest, "poc_attached_at": _now()},
            })
            ensure_dir(self.root / "pocs")
            write_json(self.root / "pocs" / f"{claim_id}.json", manifest)
            return self.verified_claim(claim_id)

    def load_poc(self, claim_id: str) -> dict | None:
        return read_json(self.root / "pocs" / f"{claim_id}.json")

    # ---------------------------------------------------------------- evidence / patch
    def _append_evidence(self, claim_id: str, actor: str, items: list, note: str = "") -> None:
        self._append_event(claim_id, {
            "event": "evidence", "claim_id": claim_id, "actor": actor, "at": _now(),
            "items": items, "note": note,
        })

    def add_evidence(self, claim_id: str, actor: str, items: list) -> dict:
        C.validate_evidence(items)
        with self._locked():
            claim = self.verified_claim(claim_id)
            _require(claim["status"] not in {"rejected", "poc-confirmed", "partially-confirmed",
                                             "statically-confirmed"},
                     "evidence may not be added after the claim is final")
            self._append_evidence(claim_id, actor, items)
            return self.verified_claim(claim_id)

    def patch(self, claim_id: str, actor: str, changes: dict) -> dict:
        _require(isinstance(changes, dict) and changes, "patch changes are required")
        bad = set(changes) - PATCHABLE
        _require(not bad, f"only {sorted(PATCHABLE)} may be patched")
        with self._locked():
            claim = self.verified_claim(claim_id)
            _require(claim.get("produced_by") == actor, "only the author may patch")
            _require(claim["status"] in {"unverified", "challenged", "rebutted"},
                     "a final claim may not be patched")
            if "hypothesis" in changes:
                C.validate_hypothesis(changes["hypothesis"])
            if "self_doubt" in changes:
                C.validate_self_doubt(changes["self_doubt"], claim["hypothesis"],
                                      claim.get("attack_class", ""))
            self._append_event(claim_id, {
                "event": "patch", "claim_id": claim_id, "actor": actor, "at": _now(),
                "changes": changes,
            })
            return self.verified_claim(claim_id)

    # ---------------------------------------------------------------- triage
    def triage(self, record: dict) -> dict:
        _require(isinstance(record, dict), "triage record must be an object")
        _require(record.get("claim_id") in (None, "") or CLAIM_ID_RE.match(record["claim_id"]),
                 "triage.claim_id is required")
        record = dict(record)
        claim_id = record.get("claim_id")
        actor = record.get("actor")
        _require(isinstance(actor, str) and actor.strip(), "triage.actor is required")
        verdict = record.get("verdict")
        _require(verdict in TRIAGE_VERDICTS, f"verdict must be one of {sorted(TRIAGE_VERDICTS)}")
        with self._locked():
            claim = self.verified_claim(claim_id)
            _require(actor != claim.get("produced_by"), "the author may not triage its own claim")
            if self.roles is not None and actor in self.roles.roles:
                _require(self.roles.get(actor).is_triager,
                         "only the configured triager may issue a triage verdict")
            if verdict in {"unclear", "insufficient"}:
                self._append_event(claim_id, {
                    "event": "flag", "claim_id": claim_id, "actor": actor, "at": _now(),
                    "flags": {"manual_review": True,
                              "last_triage_reason": record.get("reason", "unclear")},
                })
                triage_id = self._record_triage(record)
                self._append_event(claim_id, {
                    "event": "flag", "claim_id": claim_id, "actor": actor, "at": _now(),
                    "flags": {"last_triage_id": triage_id},
                })
                return self.verified_claim(claim_id)

            if claim["status"] not in {"rebutted", "partially-confirmed"}:
                raise TransitionError(
                    f"{claim_id} is {claim['status']}; confirmation requires 'rebutted' after a "
                    "survived adversarial challenge"
                )
            _require(claim.get("challengers"),
                     "no confirmation before adversarial challenge")
            _require(not self.unresolved_challenge(claim_id),
                     "the open challenge has not been answered")
            frozen = (claim.get("flags") or {}).get("poc_manifest_sha256")
            supplied = record.get("poc_manifest_sha256") or record.get("manifest_hash")
            if frozen:
                _require(supplied == frozen,
                         "the manifest the triager ran is not the manifest frozen at submission")
            if verdict in {"confirmed", "partial"}:
                _require(isinstance(supplied, str) and supplied,
                         "a confirmation must record the hash of the manifest that was run")
            if verdict == "confirmed":
                self._validate_confirmation(claim, record)
            elif verdict == "static-confirmed":
                self._validate_static_confirmation(claim, record)
            elif verdict == "partial":
                _require(claim.get("claim_type") == "chain_proposal",
                         "only a chain may be partially confirmed")
                _require(claim["status"] == "rebutted",
                         "a chain is partially confirmed once, then upgraded or invalidated")
                _require(isinstance(record.get("reason"), str) and len(record["reason"].strip()) >= 20,
                         "a partial chain needs the reason the end-to-end handoff failed")
                _require(isinstance(record.get("runs"), list) and record["runs"],
                         "a partial chain still needs the triager's runs")
            elif verdict == "rejected":
                _require(record.get("rejection_code") in C.REJECTION_CODES,
                         "a rejected triage needs a documented rejection code")
                _require(isinstance(record.get("reason"), str) and len(record["reason"].strip()) >= 20,
                         "a rejected triage needs a concrete reason")
                _require(not record.get("severity"), "a rejected claim is not assigned a severity")
            elif verdict == "theoretical":
                _require(claim["status"] == "rebutted",
                         "theoretical cataloguing follows a survived challenge")
                _require(isinstance(record.get("reason"), str) and len(record["reason"].strip()) >= 60,
                         "name why no local PoC can be built (>=60 chars)")

            triage_id = self._record_triage(record)
            target = {"confirmed": "poc-confirmed", "static-confirmed": "statically-confirmed",
                      "partial": "partially-confirmed",
                      "rejected": "rejected", "theoretical": "unconfirmed-theoretical"}[verdict]
            event = {
                "event": "transition", "claim_id": claim_id,
                "from": claim["status"], "to": target, "kind": TRANSITIONS[(claim["status"], target)],
                "actor": actor, "at": _now(), "triage_id": triage_id,
            }
            if verdict in {"confirmed", "static-confirmed"}:
                event["severity"] = record["severity"]
                event["justification"] = record.get("justification")
                event["track"] = "executed" if verdict == "confirmed" else "static"
            if verdict == "rejected":
                event["rejection_code"] = record["rejection_code"]
                event["rejection_reason"] = record["reason"]
            if verdict == "partial":
                event["partial_reason"] = record.get("reason") or record.get("why_failed")
            if verdict == "theoretical":
                event["catalog_reason"] = record["reason"]
                event["confidence"] = float(record.get("confidence") or 0.0)
            self._append_event(claim_id, event)
            return self.verified_claim(claim_id)

    def _validate_static_confirmation(self, claim: dict, record: dict) -> None:
        """A source-proof confirmation: no execution, an independently re-read path.

        This track exists for engagements where running the target is impossible or
        forbidden. It is deliberately weaker in what it can claim: it may never report
        sandbox runs, it must cite every line it re-read, and it must record what the
        triager tried in order to falsify the hypothesis. The report keeps it apart from
        poc-confirmed findings.
        """
        _require(claim["status"] == "rebutted",
                 "a static confirmation requires a survived challenge")
        _require(claim.get("claim_type") in {"vulnerability", "control_observation"},
                 "the static track confirms single claims only; a chain needs an executed run")
        severity = record.get("severity")
        _require(severity in C.SEVERITIES, "a confirmed finding needs a severity")
        _require(not record.get("rejection_code"),
                 "a confirmed finding may not carry a rejection code")
        _require(record.get("execution") == "none",
                 "a static confirmation must state execution: none")
        _require(not record.get("runs"),
                 "a static confirmation may not report sandbox runs; use the executed track")
        producer_context = claim.get("context")
        reviewer_context = record.get("reviewer_context")
        _require(not (producer_context and reviewer_context
                      and producer_context == reviewer_context),
                 f"the reviewer context {reviewer_context!r} produced this claim; "
                 "a source proof needs an independent context")
        for field in REQUIRED_TRIAGE_TEXT:
            _require(record.get(field), f"confirmation requires triage.{field}")
        _assessment(record.get("justification", ""), "triage.justification")
        _assessment(record.get("root_cause", ""), "triage.root_cause")
        _assessment(record.get("root_cause_fix", ""), "triage.root_cause_fix")
        _assessment(record.get("static_argument", ""), "triage.static_argument")
        _assessment(record.get("falsification", ""), "triage.falsification")
        _require(isinstance(record.get("trigger_preconditions"), list)
                 and record["trigger_preconditions"],
                 "confirmation requires trigger_preconditions")
        _require(isinstance(record.get("exploit_path"), list) and len(record["exploit_path"]) >= 2,
                 "confirmation requires a step-by-step exploit_path")
        S.validate_impact(record.get("impact"), severity)
        _require(severity not in {"high", "critical"} or record.get("boundary"),
                 "a high/critical source proof must name the trust boundary it crosses")

        reviewed = record.get("reviewed_refs")
        _require(isinstance(reviewed, list) and reviewed
                 and all(isinstance(r, str) and r.strip() for r in reviewed),
                 "a static confirmation must list the refs the triager re-read")
        if self.target_root is not None:
            for ref in reviewed:
                problem = self._evidence_ref_problem(ref)
                _require(problem is None, problem or "")
        cited = [str(item.get("ref")) for item in claim.get("evidence") or []
                 if isinstance(item, dict) and item.get("kind") in self.EVIDENCE_PATH_KINDS]
        missing = [ref for ref in cited if ref not in reviewed]
        _require(not missing,
                 f"the triager did not re-read every cited line: {missing[:5]}")

    def _validate_confirmation(self, claim: dict, record: dict) -> None:
        _require(claim["status"] in {"rebutted", "partially-confirmed"},
                 "confirmation requires a survived challenge")
        severity = record.get("severity")
        _require(severity in C.SEVERITIES, "a confirmed finding needs a severity")
        _require(not record.get("rejection_code"), "a confirmed finding may not carry a rejection code")
        for field in REQUIRED_TRIAGE_TEXT:
            _require(record.get(field), f"confirmation requires triage.{field}")
        _assessment(record.get("justification", ""), "triage.justification")
        _assessment(record.get("root_cause", ""), "triage.root_cause")
        _assessment(record.get("root_cause_fix", ""), "triage.root_cause_fix")
        _require(isinstance(record.get("trigger_preconditions"), list)
                 and record["trigger_preconditions"],
                 "confirmation requires trigger_preconditions")
        _require(isinstance(record.get("exploit_path"), list) and len(record["exploit_path"]) >= 2,
                 "confirmation requires a step-by-step exploit_path")
        S.validate_impact(record.get("impact"), severity)

        if claim.get("claim_type") == "compound":
            for cid in claim.get("constituents") or []:
                src = self.verified_claim(cid)
                _require(src["status"] == "poc-confirmed",
                         f"constituent {cid} is {src['status']}, not poc-confirmed")
            bases = [self.verified_claim(c)["severity"] for c in claim["constituents"]]
            _require(S.rank(severity) <= S.rank(S.max_severity(bases)),
                     "a compound may not exceed the highest verified constituent severity")
        if claim.get("claim_type") == "chain_proposal":
            for cid in claim.get("links") or []:
                src = self.verified_claim(cid)
                _require(src["status"] == "poc-confirmed",
                         f"link {cid} is {src['status']}, not poc-confirmed")
            bases = [self.verified_claim(c)["severity"] for c in claim["links"]]
            S.validate_chain_severity(severity, bases, claim.get("boundary"))
        self._validate_runs(record, claim)

    @staticmethod
    def _validate_runs(record: dict, claim: dict) -> None:
        runs = record.get("runs")
        _require(isinstance(runs, list) and runs, "the triager must record its own runs")
        exploits = [r for r in runs if not r.get("negative")]
        controls = [r for r in runs if r.get("negative")]
        _require(len({r.get("variant_id") for r in exploits}) >= 2,
                 "three-run rule: two distinct exploit variants are required")
        _require(len(controls) == 1, "three-run rule: exactly one negative control is required")
        for run in runs:
            _require(run.get("run_id"), "every run needs a recorded run id")
            _require(isinstance(run.get("clean_snapshot"), bool), "runs must say whether they started clean")
            _require(run.get("clean_snapshot") is True,
                     "a confirmation needs every run to start from a clean snapshot")
            _require(run.get("isolation") in {"container", "null"},
                     "a confirmation needs container isolation (or the dry-run null backend)")
            if run.get("negative"):
                _require(run.get("control_clean") is True,
                         "the negative control produced the observable; this is a harness false positive")
            else:
                _require(run.get("success") is True,
                         f"exploit variant {run.get('variant_id')} did not reproduce")
        simulations = {bool(r.get("simulated")) for r in runs}
        _require(len(simulations) == 1, "runs may not mix simulated and real evidence")
        if True in simulations:
            _require(claim.get("flags", {}).get("dry_run") or record.get("dry_run"),
                     "simulated runs are allowed only in a marked dry run")

    def _record_triage(self, record: dict) -> str:
        rows = read_jsonl(self.triages_path)
        triage_id = _next_id(rows, "TR")
        record = dict(record)
        record["id"] = triage_id
        record["at"] = record.get("at") or _now()
        append_jsonl(self.triages_path, record)
        return triage_id

    def triage_records(self, claim_id: str) -> list:
        return [r for r in read_jsonl(self.triages_path) if r.get("claim_id") == claim_id]

    def reject(self, claim_id: str, actor: str, code: str, reason: str) -> dict:
        _require(code in C.REJECTION_CODES, "rejection_code must be from the documented vocabulary")
        _require(isinstance(reason, str) and len(reason.strip()) >= 20,
                 "a rejection needs a concrete reason (>=20 chars)")
        with self._locked():
            claim = self.verified_claim(claim_id)
            if claim["status"] in FINDING_STATUSES:
                raise TransitionError("a confirmed finding may only be invalidated by a triage rerun")
            kind = TRANSITIONS.get((claim["status"], "rejected"))
            if kind != "reject":
                raise TransitionError(f"cannot reject a claim in status {claim['status']}")
            if actor != claim.get("produced_by"):
                if self.roles is not None and actor in self.roles.roles:
                    _require(self.roles.get(actor).is_triager or self.roles.get(actor).is_system,
                             "only the triager may reject another agent's hypothesis")
            self._transition(claim, "rejected", "reject", actor,
                             rejection_code=code, rejection_reason=reason,
                             auto_rejected=False)
            return self.verified_claim(claim_id)

    # ---------------------------------------------------------------- projections
    def similar_rejections(self, claim: dict, limit: int = 5) -> list:
        text = " ".join(str(x) for x in (
            claim.get("hypothesis", ""), claim.get("target_component", ""),
            (claim.get("attack_class") or "").replace("_", " "),
        ))
        out = []
        for other in self.all(status="rejected"):
            score = jaccard(text, " ".join(str(x) for x in (
                other.get("hypothesis", ""), other.get("target_component", ""),
                (other.get("attack_class") or "").replace("_", " "),
            )))
            if component_class(other) == component_class(claim):
                score += 0.2
            if other.get("attack_class") and other.get("attack_class") == claim.get("attack_class"):
                score += 0.1
            score = clamp(score)
            if score >= 0.5:
                out.append({
                    "claim_id": other["id"], "score": round(score, 3),
                    "rejection_code": other.get("rejection_code"),
                    "hypothesis": other.get("hypothesis", "")[:240],
                })
        return sorted(out, key=lambda r: (-r["score"], r["claim_id"]))[:limit]

    def rejected(self) -> list:
        out = []
        for claim in self.all(status="rejected"):
            triage = self.triage_records(claim["id"])
            last = triage[-1] if triage else {}
            runs = last.get("runs") or []
            tested = last.get("tested_by") or (
                "; ".join(f"{r.get('variant_id')}: "
                          f"{'expected met' if r.get('success') else 'expectation failed'}"
                          for r in runs) or "no recorded run"
            )
            out.append({
                "id": claim["id"],
                "hypothesis": claim.get("hypothesis", ""),
                "target_component": claim.get("target_component", ""),
                "attack_class": claim.get("attack_class") or claim.get("claim_type"),
                "produced_by": claim.get("produced_by"),
                "rejection_code": claim.get("rejection_code"),
                "rejection_reason": claim.get("rejection_reason", ""),
                "auto_rejected": bool(claim.get("auto_rejected")),
                "what_was_tested": tested,
                "why_failed": claim.get("rejection_reason") or last.get("reason", ""),
            })
        return out

    def theoretical(self) -> list:
        return sorted(self.all(status="unconfirmed-theoretical"), key=lambda c: c["id"])

    def stats(self) -> dict:
        claims = self.all()
        by_status: dict = {}
        by_type: dict = {}
        for claim in claims:
            by_status[claim["status"]] = by_status.get(claim["status"], 0) + 1
            by_type[claim["claim_type"]] = by_type.get(claim["claim_type"], 0) + 1
        return {
            "claims": len(claims),
            "by_status": by_status,
            "by_type": by_type,
            "findings": len([c for c in claims if c["status"] == "poc-confirmed"]),
            "static_findings": len([c for c in claims if c["status"] == "statically-confirmed"]),
            "partial": len([c for c in claims if c["status"] == "partially-confirmed"]),
            "rejected": by_status.get("rejected", 0),
            "theoretical": by_status.get("unconfirmed-theoretical", 0),
            "challenges": len([r for r in self._challenge_rows() if r.get("event") == "challenge"]),
            "triages": len(read_jsonl(self.triages_path)),
            "evidence": sum(len(c.get("evidence") or []) for c in claims),
        }

    def write_projections(self) -> dict:
        claims = self.all()
        confidence = {}
        for claim in claims:
            runs = []
            triage = self.triage_records(claim["id"])
            if triage:
                runs = triage[-1].get("runs") or []
            confidence[claim["id"]] = {
                "status": claim["status"],
                "claim_type": claim["claim_type"],
                "severity": claim.get("severity"),
                "confidence": claim.get("confidence"),
                "produced_by": claim.get("produced_by"),
                "evidence_entries": len(claim.get("evidence") or []),
                "challenges": len(claim.get("challengers") or []),
                "triaged": bool(triage),
                "runs": [
                    {"variant_id": r.get("variant_id"), "negative": r.get("negative"),
                     "success": r.get("success"), "simulated": r.get("simulated")}
                    for r in runs
                ],
                "dry_run": bool(claim.get("flags", {}).get("dry_run")),
            }
        rejected = self.rejected()
        compounds = []
        for claim in self.compounds():
            compounds.append({
                "id": claim["id"], "status": claim["status"],
                "severity": claim.get("severity"),
                "constituents": claim.get("constituents"),
                "relation": claim.get("relation"),
                "hypothesis": claim.get("hypothesis"),
            })
        write_json(self.root / "confidence_map.json", {
            "engagement_id": self.engagement_id, "claims": confidence,
        })
        write_json(self.root / "rejected_hypotheses.json", {
            "engagement_id": self.engagement_id, "count": len(rejected), "rejected": rejected,
        })
        write_json(self.root / "compound_findings.json", {
            "engagement_id": self.engagement_id, "compounds": compounds,
        })
        write_json(self.root / "claims_projection.json", {
            "engagement_id": self.engagement_id, "claims": claims,
        })
        return {"claims": len(claims), "rejected": len(rejected), "compounds": len(compounds)}

    # ---------------------------------------------------------------- verification
    def verify(self) -> dict:
        events = self._events()
        claims = self._fold(events)
        challenges = self._challenge_rows()
        challenge_by_id = {r["id"]: r for r in challenges if r.get("event") == "challenge"}
        responses = [r for r in challenges if r.get("event") == "response"]
        answers = {r["challenge_id"]: r for r in responses}
        triages = {r["id"]: r for r in read_jsonl(self.triages_path)}
        problems = []

        for row in challenges:
            cid = row.get("claim_id")
            if cid not in claims:
                problems.append(f"challenge {row.get('id')} references unknown claim {cid}")
        for response in responses:
            if response.get("challenge_id") not in challenge_by_id:
                problems.append(f"response {response.get('id')} answers no known challenge")
        for claim in claims.values():
            cid = claim["id"]
            if claim["status"] == "poc-confirmed":
                if not claim.get("challengers"):
                    problems.append(f"{cid}: confirmed without a challenge")
                if not any(a.get("responder") == claim.get("produced_by")
                           and a.get("outcome") == "rebut" for a in answers.values()
                           if a.get("claim_id") == cid):
                    problems.append(f"{cid}: confirmed without a rebuttal")
                if claim.get("severity") not in C.SEVERITIES:
                    problems.append(f"{cid}: confirmed without a valid severity")
                if not self.triage_records(cid):
                    problems.append(f"{cid}: confirmed without a triage record")
                elif not any(r.get("verdict") == "confirmed" for r in self.triage_records(cid)):
                    problems.append(f"{cid}: confirmed without a confirmed triage verdict")
            if claim["status"] == "statically-confirmed":
                if not claim.get("challengers"):
                    problems.append(f"{cid}: statically confirmed without a challenge")
                if not any(a.get("responder") == claim.get("produced_by")
                           and a.get("outcome") == "rebut" for a in answers.values()
                           if a.get("claim_id") == cid):
                    problems.append(f"{cid}: statically confirmed without a rebuttal")
                if claim.get("severity") not in C.SEVERITIES:
                    problems.append(f"{cid}: statically confirmed without a valid severity")
                records = [r for r in self.triage_records(cid)
                           if r.get("verdict") == "static-confirmed"]
                if not records:
                    problems.append(f"{cid}: statically confirmed without a static triage verdict")
                elif any(r.get("runs") or r.get("execution") != "none" for r in records):
                    problems.append(f"{cid}: static triage claims execution")
            if claim["status"] == "rejected" and claim.get("rejection_code") not in C.REJECTION_CODES:
                problems.append(f"{cid}: rejected without a documented code")
            if claim["status"] == "unconfirmed-theoretical" and not claim.get("catalog_reason"):
                problems.append(f"{cid}: theoretical without a reason")
            if claim["status"] == "partially-confirmed" and claim.get("claim_type") != "chain_proposal":
                problems.append(f"{cid}: only chains may be partially confirmed")
            if claim.get("claim_type") == "chain_proposal":
                for cid_link in claim.get("links") or []:
                    if cid_link not in claims:
                        problems.append(f"{cid}: chain names missing link {cid_link}")
                for iid in claim.get("interaction_ids") or []:
                    known = {r.get("id") for r in read_jsonl(self.chain_interactions_path)
                             if r.get("event") == "interaction"}
                    if iid not in known:
                        problems.append(f"{cid}: chain cites missing interaction {iid}")
        for triage in triages.values():
            if triage.get("claim_id") not in claims:
                problems.append(f"triage {triage.get('id')} references unknown claim")
            if ("manifest_hash" in triage or "poc_manifest_sha256" in triage) \
                    and triage.get("claim_id") in claims:
                claim = claims[triage["claim_id"]]
                frozen = (claim.get("flags") or {}).get("poc_manifest_sha256")
                supplied = triage.get("poc_manifest_sha256") or triage.get("manifest_hash")
                if frozen and supplied != frozen:
                    problems.append(f"triage {triage.get('id')}: manifest hash differs from frozen PoC")
        if problems:
            raise StoreError("store verification failed:\n  " + "\n  ".join(problems))
        return {
            "claims": len(claims), "events": len(events),
            "challenges": len(challenge_by_id), "responses": len(responses),
            "triages": len(triages),
        }

    # ---------------------------------------------------------------- internals
    def _append_event(self, claim_id: str, event: dict) -> None:
        self._cache = None
        append_jsonl(self.claims_path, event)

    def _transition(self, claim: dict, target: str, kind: str, actor: str, **fields) -> dict:
        event = {
            "event": "transition", "claim_id": claim["id"],
            "from": claim["status"], "to": target, "kind": kind,
            "actor": actor, "at": _now(),
        }
        event.update(fields)
        self._append_event(claim["id"], event)
        return event


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())
