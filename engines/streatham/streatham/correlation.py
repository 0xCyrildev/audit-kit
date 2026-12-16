"""Cross-correlation (Intense+).

Compounds are only proposed when one claim declares `provides` a tag that another declares
`requires`, or when a curated enabling relation exists between their attack classes. "These two are
in the same area" is refused as a coincidence. Every compound starts `unverified`, has no severity,
and cannot receive one until every constituent is independently PoC-confirmed and the compound
itself is rerun end-to-end by the triager.
"""

from __future__ import annotations

from pathlib import Path

from .errors import ValidationError
from .util import (
    append_jsonl, component_class, normalize_component, read_jsonl, utc_now, write_json,
)

# Directional enabler -> enabled relations. These are hypotheses about *handoff*, not findings.
RELATIONS = {
    ("secrets_exposure", "authn_jwt"): "secret material enables token forgery",
    ("secrets_exposure", "signature"): "secret material enables signature forgery",
    ("weak_randomness", "authn_session"): "predictable values enable session prediction",
    ("weak_randomness", "password_reset"): "predictable values enable reset-token guessing",
    ("info_leak", "injection_sql"): "leaked schema/credentials lower the injection precondition",
    ("info_leak", "authz_idor"): "leaked identifiers enable object access",
    ("ssrf", "cloud_metadata"): "server-side fetch reaches the metadata credential store",
    ("rate_limit", "authn_session"): "weak throttling enables credential/session brute force",
    ("prototype_pollution", "xss"): "polluted prototypes enable a client-side sink",
    ("postmessage", "xss"): "cross-origin message handling reaches a script sink",
    ("proxy_storage", "access_control"): "proxy storage collision reaches privileged state",
    ("uninitialized_impl", "access_control"): "uninitialized implementation reaches an owner path",
    ("missing_signer", "account_confusion"): "unsigned instruction plus substituted account drains value",
    ("account_confusion", "ownership_validation"): "substituted account bypasses ownership checks",
    ("oracle_manipulation", "flash_loan"): "manipulated price plus borrowed capital extracts value",
    ("reentrancy", "oracle_manipulation"): "reentrant state change feeds a stale price",
    ("access_control", "governance"): "missing authorization reaches governance execution",
    ("delegatecall", "proxy_storage"): "delegatecall context writes into proxy storage",
    ("object_capability", "ptb_composability"): "capability misuse composes inside a PTB",
    ("shared_object_race", "ptb_composability"): "race window is reachable inside one PTB",
    ("unsafe_ub", "ffi_boundary"): "unsafe layout assumption crosses the FFI boundary",
    ("panic_dos", "resource_exhaustion"): "panic path amplifies resource exhaustion",
}


class CorrelationEngine:
    def __init__(self, store, roles, verbosity, max_compounds: int | None = None):
        self.store = store
        self.roles = roles
        self.verbosity = verbosity
        self.max_compounds = max_compounds or (20 if verbosity.level == "maximum" else 10)
        self.role = roles.get("system.correlation") if "system.correlation" in roles.roles else None
        if self.role is None:
            raise ValidationError("system.correlation role is required for cross-correlation")

    def correlate(self) -> dict:
        if not self.verbosity.cross_correlation:
            self._write({"enabled": False, "compounds": [], "reason": "standard verbosity"})
            return {"enabled": False, "created": []}
        claims = [c for c in self.store.all()
                  if c["status"] not in {"rejected", "partially-confirmed"}
                  and c.get("claim_type") in {"vulnerability", "control_observation"}]
        existing = {frozenset(c.get("constituents") or []) for c in self.store.compounds()}
        proposals = []
        proposals.extend(self._tag_pairs(claims))
        proposals.extend(self._relation_pairs(claims))
        if self.verbosity.combinatorial_sweep:
            proposals.extend(self._tag_triples(claims))
        created = []
        skipped = []
        seen = set()
        for group, relation in proposals:
            key = frozenset(c["id"] for c in group)
            if key in seen or key in existing:
                continue
            seen.add(key)
            if len(created) >= self.max_compounds:
                skipped.append({"constituents": sorted(key), "reason": "compound budget reached"})
                continue
            result = self._propose(group, relation)
            if result is None:
                skipped.append({"constituents": sorted(key), "reason": "not cross-producer or cross-asset"})
            else:
                created.append(result["id"])
        report = {
            "enabled": True, "created": created, "skipped": skipped,
            "proposals_considered": len(proposals), "at": utc_now(),
        }
        self._write(report)
        return report

    def _tag_pairs(self, claims):
        out = []
        for a in claims:
            provided = set(a.get("provides") or [])
            if not provided:
                continue
            for b in claims:
                if b["id"] == a["id"]:
                    continue
                if provided & set(b.get("requires") or []):
                    if self._same_asset(a, b) and self._compatible(a, b):
                        out.append(([a, b], "tag match: %s" % ", ".join(sorted(provided & set(b.get("requires") or [])))))
        return out

    def _relation_pairs(self, claims):
        out = []
        for a in claims:
            for b in claims:
                if a["id"] == b["id"]:
                    continue
                relation = RELATIONS.get((a.get("attack_class"), b.get("attack_class")))
                if not relation:
                    continue
                if not (a["status"] == "poc-confirmed" or b["status"] == "poc-confirmed"):
                    continue
                if self._same_asset(a, b) and self._compatible(a, b):
                    out.append(([a, b], relation))
        return out

    def _tag_triples(self, claims):
        """A -> B -> C only where the tags actually chain; no generic fan-out."""
        out = []
        by_requires = {}
        for c in claims:
            for tag in c.get("requires") or []:
                by_requires.setdefault(tag, []).append(c)
        for a in claims:
            for b in claims:
                if a["id"] == b["id"]:
                    continue
                if not (set(a.get("provides") or []) & set(b.get("requires") or [])):
                    continue
                if not (self._same_asset(a, b) and self._compatible(a, b)):
                    continue
                for c in by_requires.get("__never__", []):
                    pass
                for c in claims:
                    if c["id"] in {a["id"], b["id"]}:
                        continue
                    if set(b.get("provides") or []) & set(c.get("requires") or []) and \
                            self._same_asset(a, c) and self._compatible(b, c):
                        out.append(([a, b, c], "tag chain"))
        return out

    @staticmethod
    def _same_asset(a, b):
        return a.get("asset_id") == b.get("asset_id")

    @staticmethod
    def _compatible(a, b):
        if a.get("produced_by") == b.get("produced_by") and a.get("produced_by") == "system.correlation":
            return False
        return True

    def _propose(self, group, relation):
        producers = {c.get("produced_by") for c in group}
        if len(producers) < 2:
            return None
        first, last = group[0], group[-1]
        asset = first.get("asset_id")
        if any(c.get("asset_id") != asset for c in group):
            return None
        names = " -> ".join(c["id"] for c in group)
        hypothesis = (
            f"{first['id']} provides a precondition that {last['id']} requires; the two are linked "
            f"by {relation}, so their combination reaches an impact neither reaches alone ({names}). "
            "This remains a hypothesis until an end-to-end PoC carries state across every link."
        )
        self_doubt = (
            f"If {first['id']} supplies only a weak or single-tenant instance of the precondition and "
            f"{last['id']} requires cross-boundary reachability, the handoff does not hold and this "
            "compound is two unrelated findings sharing a target."
        )
        evidence = [{"kind": "claim", "ref": c["id"], "note": f"constituent: {c.get('attack_class') or c.get('claim_type')}"}
                    for c in group]
        claim = {
            "target_component": f"compound:{asset}:{normalize_component(first.get('target_component',''))}",
            "asset_id": asset,
            "claim_type": "compound",
            "origins": "correlation",
            "origin": "correlation",
            "hypothesis": hypothesis,
            "evidence": evidence,
            "self_doubt": self_doubt,
            "produced_by": "system.correlation",
            "constituents": [c["id"] for c in group],
            "relation": relation,
            "provides": sorted({tag for c in group for tag in (c.get("provides") or [])}),
            "requires": sorted({tag for c in group for tag in (c.get("requires") or [])} - {
                tag for c in group for tag in (c.get("provides") or [])
            }),
            "meta": {
                "component_class": f"compound:{normalize_component(component_class(first))}",
                "auto_generated": True,
            },
        }
        try:
            stored = self.store.submit(claim, role=self.role)
        except ValidationError:
            return None
        return stored

    def _write(self, report):
        write_json(Path(self.store.root) / "correlation.json", report)
