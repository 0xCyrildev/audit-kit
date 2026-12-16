"""Engagement configuration and the fixed preflight.

The orchestrator owns scope, budgets, sandbox availability and role assignment. This module refuses
configurations that try to smuggle scope or authorization into any other section, and it refuses to
run without a signed scope hash, explicit budgets and a triager.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .budget import BudgetManager
from .errors import BudgetExhausted, ConfigError, ScopeError
from .roles import load_registry
from .scope import load_guard
from .util import ensure_dir, read_json, utc_now, write_json
from .verbosity import from_config as verbosity_from_config

TOP_LEVEL = {
    "id", "program", "target", "authorization", "scope", "verbosity", "risk_profile",
    "budget", "sandbox", "agents", "metadata", "dry_run", "runner",
}
SCOPE_KEYS = {"in_scope", "out_of_scope", "assets", "scope_sha256", "live_interaction", "authorization"}


def _scan_for_scope(value, path="$"):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in SCOPE_KEYS:
                raise ConfigError(f"scope/authorization field '{key}' is not allowed at {path}")
            _scan_for_scope(item, f"{path}.{key}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            _scan_for_scope(item, f"{path}[{i}]")


@dataclass
class Engagement:
    data: dict
    path: Path | None
    root: Path
    dry_run: bool
    registry: object
    guard: object
    verbosity: object
    budget: object


class Orchestrator:
    def __init__(self, engagement: dict, home: Path | None = None, dry_run: bool = False,
                 sandbox_runner=None, clock=None, state_root: Path | None = None):
        self.data = dict(engagement)
        self.home = Path(home or os.environ.get("STREATHAM_HOME") or (Path.home() / "streatham"))
        self.dry_run = bool(dry_run or self.data.get("dry_run"))
        self.sandbox_runner = sandbox_runner
        self.clock = clock
        meta = self.data.get("metadata")
        self.target_root = (
            Path(str(meta["target_root"])).expanduser()
            if isinstance(meta, dict) and meta.get("target_root") else None
        )
        self._load_knowledge()
        self._validate_top_level()
        engagement_id = str(self.data.get("id") or "").strip()
        if not engagement_id:
            raise ConfigError("engagement.id is required")
        if not all(ch.isalnum() or ch in "._-" for ch in engagement_id):
            raise ConfigError("engagement.id must be a slug")
        self.engagement_id = engagement_id
        self.root = ensure_dir(Path(state_root) if state_root else self.home / "engagements" / engagement_id)
        self.roles = load_registry(self.home / "roles")
        self.guard = load_guard(self.data, dry_run=self.dry_run)
        self.verbosity = verbosity_from_config(self.data)
        self._validate_budget_shape()
        self.budget = BudgetManager(self.root, self.data.get("budget") or {}, simulated=self.dry_run)
        self.agents = self._agents()
        self._ensure_triager()

        from .sandbox import SandboxManager
        from .store import ClaimStore
        from .pairing import Pairing
        from .adjustments import AdjustmentLedger
        from .chains import ChainEngine
        from .correlation import CorrelationEngine
        from .guardrails import GuardrailEngine
        from .patterns import PatternEngine
        from .triager import Triager
        from .report import write_report

        self.sandbox = SandboxManager(
            self.root, self.guard, self.data.get("sandbox") or {}, self.budget,
            dry_run=self.dry_run, runner=self.sandbox_runner,
        )
        self.store = ClaimStore(self.root, engagement_id, scope=self.guard, roles=self.roles,
                                knowledge=self.knowledge, target_root=self.target_root,
                                allowed_binaries=self.sandbox.allowed_binaries)
        self.pairing = Pairing(self.root, engagement_id, self.roles, secret=self.roles.digest())
        self.adjustments = AdjustmentLedger(self.store, self.roles)
        self.chains = ChainEngine(self.store, self.roles)
        self.correlation = CorrelationEngine(self.store, self.roles, self.verbosity)
        self.guardrails = GuardrailEngine(self.store, self.roles, self.verbosity)
        self.patterns = PatternEngine(self.store, self.verbosity)
        self.triager = Triager(self.store, self.sandbox, self.verbosity)
        self._write_report = write_report
        self.preflight_result = None

    # ------------------------------------------------------------------ knowledge
    def _load_knowledge(self):
        """Load the vendored corpus if present. It is a data layer: briefs carry a slice of it,
        claims may cite it, and the report accounts for it. Its absence never blocks an
        engagement — the corpus is not the scope gate."""
        from .knowledge import KnowledgeBase

        self.knowledge = None
        self.knowledge_plan = {}
        knowledge_root = self.home / "knowledge"
        if (knowledge_root / "auditor").is_dir():
            self.knowledge = KnowledgeBase(knowledge_root)

    # ------------------------------------------------------------------ validation
    def _validate_top_level(self):
        unknown = set(self.data) - TOP_LEVEL
        if unknown:
            raise ConfigError(f"unknown top-level engagement fields: {sorted(unknown)}")
        for key in ("scope", "authorization"):
            if key not in self.data:
                raise ConfigError(f"engagement.{key} is required")
        for section in ("verbosity", "budget", "sandbox", "risk_profile", "metadata", "runner"):
            if section in self.data:
                _scan_for_scope(self.data[section], f"$.{section}")

    def _validate_budget_shape(self):
        raw = self.data.get("budget") or {}
        if not isinstance(raw, dict):
            raise ConfigError("budget must be an object")
        eng = raw.get("engagement") or {}
        per = raw.get("per_agent") or {}
        default = per.get("default") or {}
        if not isinstance(eng.get("wall_seconds"), (int, float)):
            raise ConfigError("budget.engagement.wall_seconds is mandatory")
        if not isinstance(default.get("wall_seconds"), (int, float)):
            raise ConfigError("budget.per_agent.default.wall_seconds is mandatory")

    def _agents(self):
        raw = self.data.get("agents")
        if raw is None:
            ids = [r.id for r in self.roles.analysts()]
        elif isinstance(raw, list) and raw:
            ids = [str(r) for r in raw]
        else:
            raise ConfigError("agents must be a non-empty list of role ids")
        out = []
        for rid in ids:
            role = self.roles.get(rid)
            if role.is_system or role.is_triager:
                raise ConfigError(f"{rid} is a system role and cannot be dispatched as an analyst")
            out.append(rid)
        return out

    def _ensure_triager(self):
        try:
            self.roles.triager()
        except Exception as exc:  # noqa: BLE001
            raise ConfigError(f"an engagement requires a triager role: {exc}") from exc

    # ------------------------------------------------------------------ preflight
    def preflight(self) -> dict:
        checks = []
        checks.append({"check": "scope_signature", "ok": True,
                       "detail": f"scope sha256 {self.guard.digest[:16]}... from {self.guard.authorization.get('signed_by')}"})
        checks.append({"check": "dry_run", "ok": True, "detail": self.dry_run})
        sandbox_ok, sandbox_detail = self.sandbox.available()
        checks.append({"check": "sandbox_backend", "ok": bool(sandbox_ok),
                       "detail": f"{self.sandbox.backend}: {sandbox_detail}"})
        checks.append({"check": "budget_measured", "ok": True,
                       "detail": "wall/API/sandbox caps; charges refuse self-reported sources"})
        checks.append({"check": "roles", "ok": True,
                       "detail": f"{len(self.roles.all())} roles, {len(self.agents)} dispatched analysts"})
        checks.append({"check": "triager", "ok": True, "detail": self.roles.triager().id})
        tracks = self.confirmation_tracks()
        checks.append({"check": "confirmation_tracks", "ok": True, "detail": ", ".join(tracks)})
        checks.append({"check": "verbosity_not_scope", "ok": True,
                       "detail": "verbosity has no reference to the scope gate"})
        if self.target_root is not None:
            checks.append({"check": "target_surface", "ok": self.target_root.is_dir(),
                           "detail": str(self.target_root)})
        if self.knowledge is not None:
            counts = self.knowledge.counts()
            checks.append({"check": "knowledge_corpus", "ok": True,
                           "detail": (
                               f"sha256 {self.knowledge.digest[:16]}...; "
                               f"{counts['checklists']} checklists / {counts['checklist_items']} items, "
                               f"{counts['vectors']} vectors (vendored; see knowledge/ATTRIBUTION.md)"
                           )})
        failed = [c for c in checks if not c["ok"]]
        result = {
            "engagement_id": self.engagement_id,
            "ok": not failed,
            "checks": checks,
            "at": utc_now(),
            "dry_run": self.dry_run,
            "scope_sha256": self.guard.digest,
            "roles_digest": self.roles.digest(),
            "verbosity": self.verbosity.to_dict(),
            "agents": self.agents,
            "confirmation_tracks": tracks,
        }
        if self.target_root is not None and self.target_root.is_dir():
            from .surface import build_manifest
            manifest = build_manifest(self.target_root)
            write_json(self.root / "target_manifest.json", manifest)
            result["target_surface"] = manifest["counts"]
        if self.knowledge is not None:
            result["knowledge"] = {
                "sha256": self.knowledge.digest,
                **self.knowledge.counts(),
            }
            plan = self.knowledge_plan or self._knowledge_plan()
            self.knowledge_plan = plan
            write_json(self.root / "knowledge_plan.json", plan)
            write_json(self.root / "knowledge_snapshot.json", self.knowledge.snapshot())
        write_json(self.root / "preflight.json", result)
        write_json(self.root / "verbosity_config.json", self.verbosity.to_dict())
        write_json(self.root / "scope_snapshot.json", self.guard.snapshot())
        write_json(self.root / "roles_snapshot.json", self.roles.snapshot())
        write_json(self.root / "budget_config.json", self.data.get("budget") or {})
        write_json(self.root / "sandbox_config.json", self.sandbox.snapshot())
        write_json(self.root / "engagement.json", self.data)
        if failed:
            raise ConfigError("preflight failed: " + "; ".join(c["check"] for c in failed))
        self.preflight_result = result
        return result

    def confirmation_tracks(self) -> list:
        """Which confirmation tracks this engagement can actually reach.

        The executed track needs an executable asset and a sandbox that is not the
        dry-run-only null backend. The static track is always available.
        """
        executable = any(
            a.mode in {"container", "fork", "local"} and "poc" in a.allowed_purposes
            for a in self.guard.assets
        )
        executed = executable and (self.sandbox.backend != "null" or self.dry_run)
        return (["executed"] if executed else []) + ["static"]

    # ------------------------------------------------------------------ briefs / manual passes
    def target_languages(self) -> set | None:
        """Languages present in the target, when a surface manifest exists."""
        if self.target_root is None:
            return None
        manifest = read_json(self.root / "target_manifest.json", None)
        if not isinstance(manifest, dict):
            return None
        by_lang = (manifest.get("counts") or {}).get("by_lang") or {}
        return set(by_lang) or None

    def _knowledge_plan(self) -> dict:
        if self.knowledge is None:
            return {}
        roles = [self.roles.get(rid) for rid in self.agents]
        return self.knowledge.plan(roles, languages=self.target_languages())

    def knowledge_plan_now(self) -> dict:
        """The plan recorded at preflight, or a deterministic recomputation of it."""
        if self.knowledge is None:
            return {}
        if not self.knowledge_plan:
            self.knowledge_plan = read_json(self.root / "knowledge_plan.json", {}) or self._knowledge_plan()
        return self.knowledge_plan

    def signals(self, role_id: str) -> dict:
        signals = self.adjustments.signals(role_id)
        usable = [
            a for a in self.adjustments.all()
            if a.get("agent_id") == role_id and a.get("status") in {"proposed", "accepted"}
        ]
        return {"signals": signals, "adjustments": usable}

    def brief(self, role_id: str, pass_no: int, enforce_budget: bool = False) -> dict:
        role = self.roles.require(role_id)
        if role_id not in self.agents:
            raise ConfigError(f"{role_id} is not in this engagement's dispatched agents")
        if pass_no < 1 or pass_no > self.verbosity.passes_per_phase:
            raise ConfigError(f"pass {pass_no} is outside 1..{self.verbosity.passes_per_phase}")
        # A spent engagement cannot be continued by hand either: manual passes are
        # uncharged, but they may not run past the caps that dispatch and run obey.
        if not self.budget.can_start(role_id):
            raise BudgetExhausted(f"no budget remains for {role_id}; the engagement is spent")
        signal_info = self.signals(role_id)
        # The gate is enforced here. It raises, it does not warn.
        self.adjustments.gate(role_id, pass_no)
        brief = {
            "engagement": self.engagement_id,
            "program": self.data.get("program"),
            "target": self.data.get("target"),
            "role": role.to_dict(),
            "pass": pass_no,
            "verbosity": self.verbosity.to_dict(),
            "scope": {
                "sha256": self.guard.digest,
                "assets": [a.to_dict() for a in self.guard.assets],
                "live_interaction": self.guard.live_interaction,
                "note": "Only these assets. No execution on passive/live assets.",
            },
            "budget": {
                "remaining": {kind: self.budget.remaining(role_id, kind)
                              for kind in ("wall_seconds", "api_calls", "sandbox_seconds")},
                "note": "The orchestrator measures; agent-side accounting is not accepted.",
            },
            "learning": signal_info,
            "knowledge": (
                self.knowledge.knowledge_for_role(role, languages=self.target_languages())
                if self.knowledge else {}
            ),
            "rules": [
                "Submit structured claims only; no freeform chat.",
                "Every claim needs a specific, falsifiable self_doubt or it is auto-rejected.",
                "Stay inside the role mandate and the listed in-scope assets.",
                "A hypothesis is not a finding; only the triager can confirm after rerunning a PoC.",
                "Do not propose disabling scope, authorization, sandboxing or budgets.",
            ],
            "output_contract": {
                "format": "JSON object per claim (see `streatham submit --file`)",
                "required": ["target_component", "asset_id", "claim_type", "hypothesis",
                             "evidence", "self_doubt", "produced_by"],
                "vulnerability_extra": ["attack_class", "technique"],
            },
        }
        briefs = ensure_dir(self.root / "briefs")
        path = briefs / f"{role_id.replace('.', '_')}-p{pass_no}.json"
        write_json(path, brief)
        from .util import append_jsonl
        append_jsonl(self.root / "passes.jsonl", {
            "event": "brief", "role": role_id, "pass": pass_no,
            "brief": str(path), "at": utc_now(), "signals": len(signal_info["signals"]),
        })
        if enforce_budget:
            self.budget.begin(role_id)
        return brief

    # ------------------------------------------------------------------ automated run
    def run(self, driver) -> dict:
        if self.preflight_result is None:
            self.preflight()
        driver.preflight(self)
        waves = 0
        stopped = None
        try:
            for pass_no in range(1, self.verbosity.passes_per_phase + 1):
                waves = pass_no
                for role_id in self.agents:
                    driver.before_pass(role_id, pass_no)
                    self.adjustments.gate(role_id, pass_no)
                    lease = self.budget.begin(role_id)
                    brief = self.brief(role_id, pass_no)
                    api_calls = 0
                    try:
                        api_calls = int(driver.analyze(role_id, pass_no, brief) or 0)
                    finally:
                        self.budget.end(lease, api_calls=api_calls)
                driver.challenge_and_triage(self, f"pass-{pass_no}")
        except Exception as exc:  # noqa: BLE001
            stopped = f"{type(exc).__name__}: {exc}"
            write_json(self.root / "run_status.json", {
                "engagement_id": self.engagement_id, "status": "stopped",
                "reason": stopped, "waves_completed": waves, "at": utc_now(),
            })

        correlation = {"enabled": False}
        guardrails = {"enabled": False}
        chain_result = {"enabled": False}
        patterns = {"enabled": False}
        adjustment_review = {}
        try:
            correlation = self.correlation.correlate()
            driver.after_correlation(self, correlation)
            guardrails = self.guardrails.generate()
            driver.after_guardrails(self, guardrails)
            driver.challenge_and_triage(self, "guardrails")
            chain_result = driver.chains(self)
            driver.challenge_and_triage(self, "chains")
            patterns = self.patterns.build()
            adjustment_review = self.adjustments.review_all("triager")
            stale = self.root / "engines_error.json"
            if stale.exists():
                stale.unlink()
        except Exception as exc:  # noqa: BLE001
            stopped = stopped or f"{type(exc).__name__}: {exc}"
            write_json(self.root / "engines_error.json", {
                "error": stopped, "at": utc_now(),
            })

        self.store.write_projections()
        self.chains.project()
        report = self._write_report(
            self, correlation=correlation, guardrails=guardrails,
            chains=chain_result, patterns=patterns, adjustment_review=adjustment_review,
        )
        status = {
            "engagement_id": self.engagement_id, "status": "complete" if not stopped else "partial",
            "stopped": stopped, "waves": waves, "report": str(self.root / "report.md"),
            "stats": self.store.stats(), "budget": self.budget.snapshot(),
            "at": utc_now(),
        }
        write_json(self.root / "run_status.json", status)
        return status
