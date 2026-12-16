"""Depth and breadth. This module is deliberately not allowed to reach the scope gate.

The constraints are fixed in the orchestrator's preflight and in `scope.py`. Nothing here imports
`scope`, and no verbosity value is consulted when deciding whether an asset or action is allowed.
A test asserts that changing the level from standard to maximum leaves every scope decision
identical.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .errors import ConfigError

LEVELS = ("standard", "intense", "maximum")


@dataclass(frozen=True)
class Verbosity:
    level: str
    passes_per_phase: int
    cross_correlation: bool
    pattern_synthesis: bool
    guardrail_bypass: bool
    bypasses_per_control: int
    combinatorial_sweep: bool
    theoretical_catalog: bool
    fuzz_campaigns: int
    formal_invariants: int
    max_challenge_rounds: int
    source: str = "configured"
    recommendation: dict | None = None

    def allows(self, feature: str) -> bool:
        return bool(getattr(self, feature, False))

    def to_dict(self) -> dict:
        return asdict(self)


_STANDARD = Verbosity(
    level="standard", passes_per_phase=1, cross_correlation=False, pattern_synthesis=False,
    guardrail_bypass=False, bypasses_per_control=0, combinatorial_sweep=False,
    theoretical_catalog=False, fuzz_campaigns=1, formal_invariants=1, max_challenge_rounds=2,
)
_INTENSE = Verbosity(
    level="intense", passes_per_phase=2, cross_correlation=True, pattern_synthesis=True,
    guardrail_bypass=True, bypasses_per_control=3, combinatorial_sweep=False,
    theoretical_catalog=True, fuzz_campaigns=3, formal_invariants=2, max_challenge_rounds=2,
)
_MAXIMUM = Verbosity(
    level="maximum", passes_per_phase=4, cross_correlation=True, pattern_synthesis=True,
    guardrail_bypass=True, bypasses_per_control=6, combinatorial_sweep=True,
    theoretical_catalog=True, fuzz_campaigns=8, formal_invariants=4, max_challenge_rounds=2,
)

_PRESETS = {"standard": _STANDARD, "intense": _INTENSE, "maximum": _MAXIMUM}


def preset(level: str) -> Verbosity:
    if level not in _PRESETS:
        raise ConfigError(f"verbosity must be one of {LEVELS}")
    return _PRESETS[level]


def recommend(risk_profile: dict) -> dict:
    """Minimum defensible depth for a target's risk profile, with reasons.

    This is a recommendation, not a permission. It cannot widen scope.
    """
    p = risk_profile or {}
    score = 0
    reasons = []

    def add(points, why):
        nonlocal score
        score += points
        reasons.append(f"+{points}: {why}")

    tvl = p.get("tvl_usd")
    if isinstance(tvl, (int, float)):
        if tvl >= 100_000_000:
            add(3, "TVL >= $100m")
        elif tvl >= 10_000_000:
            add(2, "TVL >= $10m")
        elif tvl > 0:
            add(1, "TVL > 0")
    if p.get("upgradeable_proxies"):
        add(1, "upgradeable proxies")
    if p.get("oracle_dependent"):
        add(1, "oracle dependence")
    if p.get("flash_loan_dependent"):
        add(1, "flash-loan composition risk")
    if p.get("payment_critical"):
        add(1, "payment-critical")
    if p.get("auth_critical"):
        add(1, "auth-critical")
    if p.get("previously_breached"):
        add(2, "previously breached")
    if p.get("production_funds"):
        add(2, "production funds at risk")

    if score >= 5:
        level = "maximum"
    elif score >= 2:
        level = "intense"
    else:
        level = "standard"
        reasons.append("no elevated-risk indicators")
    return {"level": level, "score": score, "reasons": reasons}


def from_config(engagement: dict) -> Verbosity:
    """Build the effective verbosity object from the engagement's verbosity section only."""
    section = engagement.get("verbosity") or {}
    if not isinstance(section, dict):
        raise ConfigError("verbosity must be an object")
    forbidden = {"scope", "authorization", "assets", "in_scope", "out_of_scope"}
    bad = forbidden & set(section)
    if bad:
        raise ConfigError(f"verbosity may not carry scope/authorization fields: {sorted(bad)}")

    rec = recommend(engagement.get("risk_profile") or {})
    chosen = section.get("level", "auto")
    source = "configured"
    override = section.get("override")
    if chosen == "auto":
        level = rec["level"]
        source = "auto"
    else:
        if chosen not in LEVELS:
            raise ConfigError(f"verbosity.level must be auto or one of {LEVELS}")
        level = chosen

    if override:
        if not isinstance(override, dict):
            raise ConfigError("verbosity.override must be an object")
        if override.get("level") not in LEVELS:
            raise ConfigError("override.level must name a verbosity level")
        if not isinstance(override.get("reason"), str) or len(override["reason"].strip()) < 10:
            raise ConfigError("override.reason is mandatory; an override without a reason is not auditable")
        level = override["level"]
        source = "override"

    base = preset(level)
    bypasses = base.bypasses_per_control
    configured = section.get("bypasses_per_control")
    if configured is not None:
        if not isinstance(configured, int) or configured < 0:
            raise ConfigError("bypasses_per_control must be a non-negative integer")
        if base.guardrail_bypass and configured < base.bypasses_per_control:
            raise ConfigError(
                f"{level} requires at least {base.bypasses_per_control} bypass hypotheses per control"
            )
        bypasses = configured

    return Verbosity(
        level=base.level,
        passes_per_phase=base.passes_per_phase,
        cross_correlation=base.cross_correlation,
        pattern_synthesis=base.pattern_synthesis,
        guardrail_bypass=base.guardrail_bypass,
        bypasses_per_control=bypasses,
        combinatorial_sweep=base.combinatorial_sweep,
        theoretical_catalog=base.theoretical_catalog,
        fuzz_campaigns=base.fuzz_campaigns,
        formal_invariants=base.formal_invariants,
        max_challenge_rounds=base.max_challenge_rounds,
        source=source,
        recommendation=rec,
    )
