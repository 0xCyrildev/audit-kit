"""Budgets are measured by the harness; self-reporting is refused and caps are hard."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from streatham.budget import BudgetManager
from streatham.errors import BudgetExhausted, ConfigError


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def manager(self) -> BudgetManager:
        return BudgetManager(self.root, {
            "engagement": {"wall_seconds": 100, "api_calls": 10, "sandbox_seconds": 50},
            "per_agent": {
                "default": {"wall_seconds": 40, "api_calls": 5, "sandbox_seconds": 20},
                "web2.authz": {"wall_seconds": 60, "api_calls": 8, "sandbox_seconds": 30},
            },
        })

    def test_agent_reported_charges_are_refused(self):
        with self.assertRaises(ConfigError) as ctx:
            self.manager().charge("web2.authz", "api_calls", 1, source="agent")
        self.assertIn("not trusted", str(ctx.exception))

    def test_unknown_charge_kind_is_refused(self):
        with self.assertRaises(ConfigError):
            self.manager().charge("web2.authz", "vibes", 1, source="orchestrator")

    def test_over_cap_is_refused_and_recorded(self):
        manager = self.manager()
        with self.assertRaises(BudgetExhausted):
            manager.charge("web2.authz", "api_calls", 9, source="runner")
        self.assertEqual(manager.used["api_calls"], 0)
        denied = (self.root / "budget.jsonl").read_text(encoding="utf-8")
        self.assertIn('"event":"denied"', denied)
        self.assertIn('"quantity":9', denied)

    def test_per_agent_override_beats_default(self):
        manager = self.manager()
        self.assertEqual(manager.remaining("web2.authz", "api_calls"), 8)
        self.assertEqual(manager.remaining("web2.injection", "api_calls"), 5)

    def test_wall_clock_is_measured_around_the_lease(self):
        ticks = iter([100.0, 107.5])
        manager = BudgetManager(self.root, {
            "engagement": {"wall_seconds": 100},
            "per_agent": {"default": {"wall_seconds": 50}},
        }, clock=lambda: next(ticks))
        lease = manager.begin("web2.authz")
        manager.end(lease)
        self.assertAlmostEqual(manager.used["wall_seconds"], 7.5)
        self.assertEqual(manager.agent_used["web2.authz"]["wall_seconds"], 7.5)

    def test_charges_survive_a_restart(self):
        first = self.manager()
        first.charge("web2.authz", "api_calls", 2, source="runner")
        second = self.manager()
        self.assertEqual(second.used["api_calls"], 2)
        self.assertEqual(second.agent_used["web2.authz"]["api_calls"], 2)

    def test_exhausted_agent_cannot_start(self):
        manager = self.manager()
        manager.charge("web2.authz", "api_calls", 8, source="runner")
        self.assertFalse(manager.can_start("web2.authz"))
        with self.assertRaises(BudgetExhausted):
            manager.begin("web2.authz")


if __name__ == "__main__":
    unittest.main()
