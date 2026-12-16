"""Severity arithmetic, including the only place chains may escalate a severity.

The rules are ceilings, never entitlements. A chain proposal above its ceiling is refused at
submission, and a Critical proposal needs one already-confirmed link before it is even allowed into
the adversarial round.
"""

from __future__ import annotations

from .errors import ValidationError

SEVERITIES = ("informational", "low", "medium", "high", "critical")
RANK = {name: i for i, name in enumerate(SEVERITIES)}

TRUST_BOUNDARIES = {"trust_boundary"}
CRITICAL_BOUNDARIES = {"fund_custody", "privileged_role", "consensus_ordering"}


def validate_severity(value: str) -> str:
    if value not in RANK:
        raise ValidationError(f"severity must be one of {SEVERITIES}")
    return value


def rank(value: str) -> int:
    return RANK[value]


def max_severity(values) -> str:
    vals = [v for v in values if v in RANK]
    return max(vals, key=rank) if vals else "informational"


def chain_ceiling(base_severities, boundary: str | None = None) -> str:
    """The maximum severity a chain may propose, given the standalone severities of its links.

    Low+Low             -> Medium; High only when a genuine trust boundary is crossed.
    Low+Medium          -> High.
    Medium+Medium       -> High; Critical only at fund custody / privileged role / consensus.
    Anything with High  -> High.
    Anything Critical   -> Critical.
    """
    bases = [b for b in base_severities if b in RANK]
    if not bases:
        raise ValidationError("chain needs at least one known base severity")
    if "unverified" in base_severities:
        # Unverified links are allowed in a proposal, but they cannot raise the ceiling.
        bases = bases or ["informational"]
    if "critical" in bases:
        return "critical"
    if "high" in bases:
        return "high"
    lows = sum(1 for b in bases if b == "low")
    meds = sum(1 for b in bases if b == "medium")
    if meds >= 2:
        if boundary in CRITICAL_BOUNDARIES:
            return "critical"
        return "high"
    if meds == 1:
        return "high"
    if lows >= 2:
        if boundary in TRUST_BOUNDARIES:
            return "high"
        return "medium"
    return max_severity(bases)


def critical_chain_allowed(base_severities, link_statuses) -> bool:
    """A Critical chain must contain at least one link confirmed on its own."""
    if chain_ceiling(base_severities, "fund_custody") != "critical" and "critical" not in base_severities:
        return False
    return any(status == "poc-confirmed" for status in link_statuses)


def validate_chain_severity(proposed: str, base_severities, boundary: str | None = None) -> None:
    validate_severity(proposed)
    ceiling = chain_ceiling(base_severities, boundary)
    if rank(proposed) > rank(ceiling):
        raise ValidationError(
            f"proposed chain severity {proposed} exceeds the escalation ceiling {ceiling} "
            f"for bases {base_severities} and boundary {boundary or 'none'}"
        )


def validate_impact(impact, severity: str) -> None:
    """A high/critical finding must say what is lost, not just that something is wrong.

    Quantified impact follows the ledger lesson: a dollar figure is refused unless it names what
    bounds it, where the price came from, and how it was derived.
    """
    if severity not in {"high", "critical"}:
        return
    if not isinstance(impact, dict):
        raise ValidationError("high/critical findings require an impact object")
    summary = impact.get("summary")
    if not isinstance(summary, str) or len(summary.strip()) < 10:
        raise ValidationError("impact.summary must say what the attacker gains or destroys")
    if impact.get("quantified") is True:
        for field in ("bound_type", "price_source", "method"):
            value = impact.get(field)
            if not isinstance(value, str) or not value.strip():
                raise ValidationError(f"quantified impact requires {field}; a bare bid figure is refused")
