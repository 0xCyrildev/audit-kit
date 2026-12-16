"""One configuration unit per role, and the mandate check that makes 'nothing broader' real.

A role's `attack_classes` is its whole writable surface: a SQL-injection specialist cannot submit an
access-control claim, and no role can submit a compound or a chain unless its config says so. Role
configs cannot carry scope, authorization or budget fields; those live in the orchestrator's fixed
preflight and are refused here at load time if someone tries to smuggle them in.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import claims as claims_mod
from .errors import RoleError, ValidationError
from .util import sha256_text

DOMAINS = {"web2", "evm", "move", "rust", "cross", "system"}
ROLE_KEYS = {
    "id", "name", "domain", "mandate", "claim_types", "attack_classes", "techniques",
    "challenge_domains", "challenge_capable", "may_not", "playbooks", "tools", "sandbox",
    "triager", "system", "min_evidence", "notes",
}
FORBIDDEN_ROLE_KEYS = {
    "scope", "authorization", "budget", "verbosity_override", "override_verbosity",
    "disable_scope_check", "bypass_scope", "production_allowed", "live_exploitation",
}
_REQUIRED = {
    "id", "name", "domain", "mandate", "claim_types", "attack_classes",
    "challenge_domains", "challenge_capable", "may_not",
}


@dataclass(frozen=True)
class Role:
    raw: dict

    @property
    def id(self) -> str:
        return self.raw["id"]

    @property
    def domain(self) -> str:
        return self.raw["domain"]

    @property
    def attack_classes(self) -> set:
        return set(self.raw.get("attack_classes") or [])

    @property
    def claim_types(self) -> set:
        return set(self.raw.get("claim_types") or [])

    @property
    def challenge_domains(self) -> set:
        return set(self.raw.get("challenge_domains") or [])

    @property
    def challenge_capable(self) -> bool:
        return bool(self.raw.get("challenge_capable", True))

    @property
    def is_triager(self) -> bool:
        return bool(self.raw.get("triager")) or self.id == "triager"

    @property
    def is_system(self) -> bool:
        return bool(self.raw.get("system")) or self.domain == "system"

    @property
    def min_evidence(self) -> int:
        try:
            return int(self.raw.get("min_evidence", 1))
        except (TypeError, ValueError):
            return 1

    def to_dict(self) -> dict:
        return dict(self.raw)


class RoleRegistry:
    def __init__(self, roles_dir: Path):
        self.roles_dir = Path(roles_dir)
        self.roles = {}
        if not self.roles_dir.exists():
            raise RoleError(f"roles directory does not exist: {self.roles_dir}")
        for path in sorted(self.roles_dir.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise RoleError(f"{path}: invalid JSON: {exc}") from exc
            self._add(path, data)
        if not self.roles:
            raise RoleError(f"no role configs found in {self.roles_dir}")

    def _add(self, path: Path, data: dict) -> None:
        if not isinstance(data, dict):
            raise RoleError(f"{path}: role config must be an object")
        bad = FORBIDDEN_ROLE_KEYS & set(data)
        if bad:
            raise RoleError(f"{path}: role config may not carry administrative fields: {sorted(bad)}")
        missing = _REQUIRED - set(data)
        if missing:
            raise RoleError(f"{path}: missing role fields: {sorted(missing)}")
        unknown = set(data) - ROLE_KEYS
        if unknown:
            raise RoleError(f"{path}: unknown role fields: {sorted(unknown)}")
        rid = data["id"]
        if not isinstance(rid, str) or not rid.strip():
            raise RoleError(f"{path}: id is required")
        if rid != "triager" and not (
            rid.startswith(tuple(d + "." for d in DOMAINS)) or rid.startswith("system.")
        ):
            raise RoleError(f"{path}: role id must be '<domain>.<name>' (or 'triager')")
        if rid in self.roles:
            raise RoleError(f"duplicate role id: {rid}")
        if data["domain"] not in DOMAINS:
            raise RoleError(f"{path}: domain must be one of {sorted(DOMAINS)}")
        if not isinstance(data["mandate"], str) or len(data["mandate"]) < 20:
            raise RoleError(f"{path}: mandate must say what the role may do (>=20 chars)")
        if not isinstance(data["may_not"], list) or not data["may_not"]:
            raise RoleError(f"{path}: may_not must list what this role refuses to do")
        ctypes = set(data["claim_types"])
        if not ctypes or not ctypes.issubset(claims_mod.CLAIM_TYPES):
            raise RoleError(f"{path}: claim_types must be a subset of {sorted(claims_mod.CLAIM_TYPES)}")
        allowed_attacks = data["attack_classes"]
        if not isinstance(allowed_attacks, list) or not allowed_attacks:
            raise RoleError(f"{path}: attack_classes must be a non-empty list")
        if "*" not in allowed_attacks:
            unknown_attacks = set(allowed_attacks) - claims_mod.ATTACK_CLASSES
            if unknown_attacks:
                raise RoleError(f"{path}: unknown attack classes: {sorted(unknown_attacks)}")
        domains = data["challenge_domains"]
        if not isinstance(domains, list) or not domains:
            raise RoleError(f"{path}: challenge_domains must be a non-empty list")
        if "*" not in domains:
            unknown_domains = set(domains) - claims_mod.ATTACK_CLASSES
            if unknown_domains:
                raise RoleError(f"{path}: unknown challenge domains: {sorted(unknown_domains)}")
        if not isinstance(data["challenge_capable"], bool):
            raise RoleError(f"{path}: challenge_capable must be a boolean")
        if data.get("triager") and data.get("challenge_capable"):
            raise RoleError(f"{path}: the triager may not also be a challenger")
        if data.get("triager") and data["domain"] != "system":
            raise RoleError(f"{path}: triager must be a system role")
        self.roles[rid] = Role(raw=dict(data))

    # ------------------------------------------------------------------ access
    def get(self, role_id: str) -> Role:
        try:
            return self.roles[role_id]
        except KeyError as exc:
            raise RoleError(f"unknown role: {role_id}") from exc

    def all(self) -> list:
        return sorted(self.roles.values(), key=lambda r: r.id)

    def analysts(self) -> list:
        return [r for r in self.all() if not r.is_system and not r.is_triager]

    def triager(self) -> Role:
        for role in self.roles.values():
            if role.is_triager:
                return role
        raise RoleError("no triager role is configured")

    def require(self, role_id: str) -> Role:
        role = self.get(role_id)
        if role.is_triager:
            raise RoleError("the triager does not perform analysis passes")
        return role

    def challenge_candidates(self, claim: dict, exclude=()) -> list:
        exclude = set(exclude) | {claim.get("produced_by")}
        out = []
        for role in self.roles.values():
            if role.id in exclude or not role.challenge_capable:
                continue
            domains = role.challenge_domains
            if "*" in domains:
                out.append(role)
            elif claim.get("claim_type") in {"compound", "chain_proposal"}:
                # Compound/chain challenges attack the handoff, so any competent specialist may
                # be rotated in; the pairing layer still refuses link owners and the proposer.
                out.append(role)
            elif claim.get("attack_class") in domains:
                out.append(role)
        if not out:
            raise RoleError(f"no eligible challenger for {claim.get('id')} outside {sorted(exclude)}")
        return out

    def validate_submission(self, claim: dict, role: Role) -> None:
        if claim.get("produced_by") != role.id:
            raise RoleError("produced_by must be the submitting role")
        ctype = claim.get("claim_type")
        if ctype not in role.claim_types:
            raise RoleError(f"{role.id} may not submit {ctype} claims")
        if ctype == "vulnerability":
            allowed = role.attack_classes
            if "*" not in allowed and claim.get("attack_class") not in allowed:
                raise RoleError(
                    f"{role.id} is not mandated for attack class '{claim.get('attack_class')}'; "
                    "this is outside its writable surface"
                )
        origin = claim.get("origin", "specialist")
        if origin == "guardrail_bypass":
            if role.id != "system.guardrails":
                raise RoleError("only system.guardrails may produce guardrail-bypass hypotheses")
            if not str(claim.get("control_id") or "").startswith("C-"):
                raise ValidationError("guardrail-bypass hypotheses must name control_id")
        elif origin == "correlation":
            if role.id != "system.correlation" or ctype != "compound":
                raise RoleError("only system.correlation may produce correlation compounds")
        elif origin == "chain":
            if role.is_system:
                raise RoleError("chain proposals come from a specialist that owns the hypothesis")
        elif origin == "specialist":
            if role.is_system:
                raise RoleError("system passes may not masquerade as specialist hypotheses")
        if len(claim.get("evidence") or []) < role.min_evidence:
            raise RoleError(f"{role.id} submissions need at least {role.min_evidence} evidence entries")

    def digest(self) -> str:
        payload = [r.to_dict() for r in self.all()]
        return sha256_text(json.dumps(payload, sort_keys=True))

    def snapshot(self) -> dict:
        return {"digest": self.digest(), "roles": [r.to_dict() for r in self.all()]}


def load_registry(roles_dir: Path) -> RoleRegistry:
    return RoleRegistry(roles_dir)
