"""Measured budgets, enforced by the orchestrator.

An agent's own accounting is never accepted: `charge(..., source="agent")` is refused. Wall-clock
time is measured around the dispatch, API calls are counted by the runner wrapper that actually
makes them, and sandbox seconds are measured by the sandbox manager.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .errors import BudgetExhausted, ConfigError
from .util import append_jsonl, now_monotonic, read_jsonl, utc_now

KINDS = ("wall_seconds", "api_calls", "sandbox_seconds")
MEASURED_SOURCES = {"orchestrator", "runner", "sandbox", "system"}


@dataclass
class Lease:
    agent_id: str
    started: float
    at: str


class BudgetManager:
    def __init__(self, root: Path, config: dict, simulated: bool = False, clock=now_monotonic):
        self.root = Path(root)
        self.path = self.root / "budget.jsonl"
        self.simulated = simulated
        self.clock = clock
        self.config = config or {}
        self.engagement_caps = self._caps(self.config.get("engagement") or {}, "engagement")
        self.default_agent_caps = self._caps(
            (self.config.get("per_agent") or {}).get("default") or {}, "per_agent.default"
        )
        self.agent_caps = {}
        for agent, cap in (self.config.get("per_agent") or {}).items():
            if agent == "default":
                continue
            self.agent_caps[agent] = self._caps(cap or {}, f"per_agent.{agent}")
        self.used = {kind: 0 for kind in KINDS}
        self.agent_used = {}
        self._load()

    @staticmethod
    def _caps(raw: dict, label: str) -> dict:
        out = {}
        for kind in KINDS:
            value = raw.get(kind)
            if value is None:
                out[kind] = None
                continue
            if not isinstance(value, (int, float)) or value < 0:
                raise ConfigError(f"budget.{label}.{kind} must be a non-negative number")
            out[kind] = value
        return out

    def _load(self):
        for event in read_jsonl(self.path):
            if event.get("event") != "charge":
                continue
            agent = event.get("agent_id")
            kind = event.get("kind")
            qty = event.get("quantity", 0)
            if kind in KINDS and isinstance(qty, (int, float)):
                self.used[kind] += qty
                self.agent_used.setdefault(agent, {k: 0 for k in KINDS})[kind] += qty

    def _agent_cap(self, agent: str) -> dict:
        merged = dict(self.default_agent_caps)
        merged.update(self.agent_caps.get(agent) or {})
        return merged

    def remaining(self, agent: str, kind: str) -> float | None:
        eng = self.engagement_caps.get(kind)
        per = self._agent_cap(agent).get(kind)
        candidates = []
        if eng is not None:
            candidates.append(max(0, eng - self.used.get(kind, 0)))
        if per is not None:
            candidates.append(max(0, per - self.agent_used.get(agent, {}).get(kind, 0)))
        if not candidates:
            return None
        return min(candidates)

    def can_start(self, agent: str) -> bool:
        for kind in KINDS:
            remaining = self.remaining(agent, kind)
            if remaining is not None and remaining <= 0:
                return False
        return True

    def begin(self, agent_id: str) -> Lease:
        if not self.can_start(agent_id):
            raise BudgetExhausted(f"no budget remains for {agent_id}")
        return Lease(agent_id=agent_id, started=self.clock(), at=utc_now())

    def end(self, lease: Lease, api_calls: int = 0, sandbox_seconds: float = 0.0) -> None:
        wall = max(0.0, self.clock() - lease.started)
        self.charge(lease.agent_id, "wall_seconds", wall, source="orchestrator")
        if api_calls:
            self.charge(lease.agent_id, "api_calls", api_calls, source="runner")
        if sandbox_seconds:
            self.charge(lease.agent_id, "sandbox_seconds", sandbox_seconds, source="sandbox")

    def charge(self, agent_id: str, kind: str, quantity: float, source: str) -> None:
        if kind not in KINDS:
            raise ConfigError(f"unknown budget kind: {kind}")
        if source not in MEASURED_SOURCES:
            raise ConfigError(
                f"budget charges must be measured by the harness; source '{source}' is not trusted"
            )
        if quantity < 0:
            raise ConfigError("budget charge cannot be negative")
        remaining = self.remaining(agent_id, kind)
        if remaining is not None and quantity > remaining + 1e-9:
            append_jsonl(self.path, {
                "event": "denied", "agent_id": agent_id, "kind": kind, "quantity": quantity,
                "remaining": remaining, "source": source, "at": utc_now(), "simulated": self.simulated,
            })
            raise BudgetExhausted(
                f"{agent_id} requested {quantity:g} {kind} with only {remaining:g} remaining"
            )
        record = {
            "event": "charge", "agent_id": agent_id, "kind": kind, "quantity": quantity,
            "source": source, "at": utc_now(), "simulated": self.simulated,
        }
        append_jsonl(self.path, record)
        self.used[kind] += quantity
        self.agent_used.setdefault(agent_id, {k: 0 for k in KINDS})[kind] += quantity

    def snapshot(self) -> dict:
        return {
            "engagement_caps": self.engagement_caps,
            "default_agent_caps": self.default_agent_caps,
            "agent_caps": self.agent_caps,
            "used": self.used,
            "agent_used": self.agent_used,
            "simulated": self.simulated,
            "remaining": {
                agent: {kind: self.remaining(agent, kind) for kind in KINDS}
                for agent in sorted(set(self.agent_used) | set(self.agent_caps) | {*self.default_agent_caps})
            },
        }
