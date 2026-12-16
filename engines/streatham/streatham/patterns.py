"""Pattern synthesis (Intense+; primary output at Maximum).

Patterns are not findings. They are statements about recurrence across independently confirmed claims
(or about controls whose bypasses were tested). Every pattern carries its supporting claim ids, its
limitations, and `never_a_finding: true`; no severity is assigned here, and a pattern can never be
promoted into the report's confirmed section.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from .util import component_class, utc_now, write_json


class PatternEngine:
    def __init__(self, store, verbosity):
        self.store = store
        self.verbosity = verbosity

    def build(self) -> dict:
        if not self.verbosity.pattern_synthesis:
            report = {"enabled": False, "patterns": [], "reason": "standard verbosity"}
            self._write(report)
            return report
        claims = self.store.all()
        confirmed = [c for c in claims if c["status"] == "poc-confirmed"]
        rejected = [c for c in claims if c["status"] == "rejected"]
        patterns = []
        patterns.extend(self._recurring(confirmed, claims))
        patterns.extend(self._anti_patterns(confirmed))
        patterns.extend(self._developer_signature(confirmed))
        patterns.extend(self._security_theater(claims, confirmed, rejected))
        patterns.extend(self._control_effective(claims, confirmed, rejected))
        report = {
            "enabled": True, "at": utc_now(), "patterns": patterns,
            "support_counts": {
                "confirmed": len(confirmed), "rejected": len(rejected), "claims": len(claims),
            },
            "note": "Patterns are systemic observations, never findings or severities.",
        }
        self._write(report)
        return report

    # ------------------------------------------------------------------ rules
    def _recurring(self, confirmed, all_claims):
        by_class = defaultdict(list)
        for claim in confirmed:
            if claim.get("claim_type") == "vulnerability" and claim.get("attack_class"):
                by_class[claim["attack_class"]].append(claim)
        attempted = defaultdict(list)
        for claim in all_claims:
            if claim.get("claim_type") == "vulnerability" and claim.get("attack_class"):
                attempted[claim["attack_class"]].append(claim)
        out = []
        for attack_class, group in sorted(by_class.items()):
            components = sorted({component_class(c) for c in group})
            if len(components) >= 3:
                out.append(self._pattern(
                    "recurring_vulnerability_class", f"Recurring {attack_class}",
                    f"{attack_class} was independently confirmed in {len(components)} distinct "
                    f"components ({', '.join(components)}). This is a systemic failure pattern, not "
                    f"{len(group)} unrelated bugs.",
                    [c["id"] for c in group], components, "supported", 0.9,
                    implication="Fix the class at the shared design/control layer; per-instance patching "
                                "will leave the next instance open.",
                    limitations="Recurrence is conditioned on what the engagement covered; components "
                                "outside scope were not tested.",
                ))
            else:
                out.append(self._pattern(
                    "recurring_vulnerability_class", f"Possible recurring {attack_class}",
                    f"{attack_class} was confirmed in {len(components)} component(s) with "
                    f"{len(attempted.get(attack_class, []))} total claim(s). Below the 3-component bar "
                    "for a systemic claim.",
                    [c["id"] for c in group], components, "insufficient_data", 0.35,
                    implication="Targeted review of adjacent components is warranted.",
                    limitations="Not a systemic pattern yet; do not report it as one.",
                ))
        return out

    def _anti_patterns(self, confirmed):
        groups = defaultdict(list)
        for claim in confirmed:
            key = claim.get("anti_pattern") or (claim.get("meta") or {}).get("anti_pattern")
            if key:
                groups[str(key)].append(claim)
        out = []
        for key, group in sorted(groups.items()):
            components = sorted({component_class(c) for c in group})
            if len(components) >= 2:
                out.append(self._pattern(
                    "architectural_anti_pattern", f"Repeated design flaw: {key}",
                    f"The design pattern '{key}' is present in confirmed findings across "
                    f"{len(components)} components; this is a repeated architectural choice, not "
                    "independent developer error.",
                    [c["id"] for c in group], components, "supported", 0.8,
                    implication="The fix is architectural; a local patch will be re-implemented wrong.",
                    limitations="The pattern label is agent-supplied and is not itself PoC-verified.",
                ))
        return out

    def _developer_signature(self, confirmed):
        groups = defaultdict(list)
        for claim in confirmed:
            meta = claim.get("meta") or {}
            key = meta.get("developer") or meta.get("author") or meta.get("team")
            if key:
                groups[str(key)].append(claim)
        out = []
        for key, group in sorted(groups.items()):
            components = sorted({component_class(c) for c in group})
            if len(group) >= 3 and len(components) >= 2:
                out.append(self._pattern(
                    "developer_signature", f"Repeated mistake signature: {key}",
                    f"{len(group)} confirmed findings across {len(components)} components attribute "
                    f"to the same developer/team signature '{key}'.",
                    [c["id"] for c in group], components, "supported", 0.65,
                    implication="Review this author's adjacent changes with the same class checklist.",
                    limitations="Attribution metadata is agent-supplied; blame is not a finding. "
                                "Aggregate only, never used for people-level claims in a report.",
                ))
            else:
                out.append(self._pattern(
                    "developer_signature", f"Unsupported attribution: {key}",
                    f"Attribution metadata exists for {len(group)} confirmed claim(s) across "
                    f"{len(components)} component(s); the 3-claim/2-component bar is not met.",
                    [c["id"] for c in group], components, "insufficient_data", 0.2,
                    implication="No behavioral signature is inferred.",
                    limitations="One or two instances are noise.",
                ))
        return out

    def _security_theater(self, claims, confirmed, rejected):
        controls = [c for c in claims
                    if c.get("claim_type") == "control_observation" and c["status"] != "rejected"]
        bypasses = [c for c in confirmed if c.get("origin") == "guardrail_bypass"]
        out = []
        for control in controls:
            related = [b for b in bypasses if b.get("control_id") == control["id"]]
            if not related:
                continue
            meta = control.get("control") or {}
            enforcement = meta.get("enforcement")
            if enforcement in {"client", "network"} or len(related) >= 2:
                out.append(self._pattern(
                    "security_theater", f"Control '{meta.get('kind', 'unknown')}' is bypassable",
                    f"Control {control['id']} ({meta.get('kind')}, enforced at {enforcement}) was "
                    f"bypassed by {len(related)} independently confirmed PoC(s). It looks protective "
                    "but does not hold on the tested paths.",
                    [control["id"]] + [b["id"] for b in related],
                    [component_class(control)] + [component_class(b) for b in related],
                    "supported", 0.9,
                    implication="Do not rely on this control as a security boundary; the enforcement "
                                "point is wrong, not the rule wording.",
                    limitations="Confirmed bypasses are specific to the tested inputs; untested inputs "
                                "are not automatically bypassable.",
                ))
        return out

    def _control_effective(self, claims, confirmed, rejected):
        controls = [c for c in claims if c.get("claim_type") == "control_observation"]
        out = []
        for control in controls:
            attempts = [r for r in rejected if r.get("control_id") == control["id"]
                        and r.get("origin") == "guardrail_bypass"]
            confirmed_attempts = [c for c in confirmed if c.get("control_id") == control["id"]
                                  and c.get("origin") == "guardrail_bypass"]
            if len(attempts) >= 2 and not confirmed_attempts:
                out.append(self._pattern(
                    "control_effective", f"Control '{control.get('control', {}).get('kind')}' held",
                    f"Control {control['id']} survived {len(attempts)} tested bypass hypotheses; "
                    "no confirmed bypass exists in this engagement.",
                    [control["id"]] + [a["id"] for a in attempts], [component_class(control)],
                    "supported", 0.7,
                    implication="Treat as tested-but-not-exhausted: other bypass classes remain "
                                "untested.",
                    limitations="Absence of a successful bypass is not proof of correctness; only the "
                                "attempted classes were excluded.",
                ))
        return out

    @staticmethod
    def _pattern(kind, title, statement, support, components, status, confidence,
                 implication, limitations):
        return {
            "kind": kind, "title": title, "statement": statement,
            "support_claims": support, "components": components,
            "status": status, "confidence": confidence,
            "implication": implication, "limitations": limitations,
            "never_a_finding": True, "severity": None,
        }

    def _write(self, report):
        write_json(Path(self.store.root) / "emergent_patterns.json", report)
