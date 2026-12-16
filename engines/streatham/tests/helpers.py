"""Shared fixtures for the Streatham test suite.

Every test builds a real engagement dictionary, a real signed scope digest and a real role
registry. Nothing is monkey-patched except the sandbox runner, so a test failure points at the
gate rather than at a fake.
"""

from __future__ import annotations

from pathlib import Path

from streatham import claims as C
from streatham.budget import BudgetManager
from streatham.roles import load_registry
from streatham.scope import compute_scope_digest, load_guard
from streatham.store import ClaimStore
from streatham.verbosity import preset

REPO = Path(__file__).resolve().parents[1]
ROLES = REPO / "roles"


def scope() -> dict:
    return {
        "assets": [
            {
                "id": "app",
                "kind": "web2",
                "mode": "container",
                "hosts": [],
                "in_scope": True,
                "description": "disposable local web application",
                "allowed_purposes": ["poc", "build", "fuzz", "formal", "setup"],
            }
        ],
        "out_of_scope": [],
        "live_interaction": "none",
        "roe": {"passive_recon_allowed": False},
    }


def engagement(level: str = "standard", dry_run: bool = False, **overrides) -> dict:
    sc = scope()
    auth = {
        "authorized": True,
        "reference": "unit-test engagement letter",
        "signed_by": "unit test",
        "signed_at": "2026-01-01T00:00:00Z",
        "scope_sha256": compute_scope_digest(sc),
        "synthetic": False,
    }
    if dry_run:
        auth["synthetic"] = True
    data = {
        "id": "test-001",
        "program": "unit-test",
        "target": "local test application",
        "authorization": auth,
        "scope": sc,
        "verbosity": {"level": level},
        "risk_profile": {},
        "budget": {
            "engagement": {"wall_seconds": 600, "api_calls": 200, "sandbox_seconds": 300},
            "per_agent": {
                "default": {"wall_seconds": 120, "api_calls": 40, "sandbox_seconds": 60}
            },
        },
        "sandbox": {
            "backend": "null" if dry_run else "docker",
            "default_image": "python:3.12-slim",
            "allow_weaker_isolation": False,
            "limits": {"timeout_s": 30, "memory_mb": 256, "cpus": 0.5, "pids": 32},
        },
        "agents": ["web2.authz", "web2.injection", "web2.api"],
        "dry_run": dry_run,
    }
    data.update(overrides)
    return data


def registry():
    return load_registry(ROLES)


def make_store(tmp: Path, eng: dict | None = None, with_roles: bool = True, knowledge=None):
    eng = eng or engagement()
    guard = load_guard(eng, dry_run=bool(eng.get("dry_run")))
    reg = registry() if with_roles else None
    store = ClaimStore(tmp, eng["id"], scope=guard, roles=reg, knowledge=knowledge)
    return store, guard, reg


def authz_claim(**overrides) -> dict:
    base = {
        "target_component": "api:/orders/{id}",
        "asset_id": "app",
        "claim_type": "vulnerability",
        "attack_class": "authz_idor",
        "origin": "specialist",
        "technique": "object-id substitution across tenants",
        "hypothesis": (
            "The order detail endpoint returns every invoice for a supplied order identifier "
            "because the handler authenticates the caller but never binds the order to the "
            "caller's tenant."
        ),
        "evidence": [
            {"kind": "code", "ref": "api/orders.py:42",
             "note": "handler loads by id without a tenant predicate"}
        ],
        "self_doubt": (
            "If the order handler resolves the supplied identifier with a tenant-scoped query "
            "before serialization, the invoice belongs to the caller and the object substitution "
            "fails."
        ),
        "produced_by": "web2.authz",
    }
    base.update(overrides)
    return base


def prepare_rebutted(store, reg, context: str | None = None, **overrides) -> dict:
    claim = authz_claim(**overrides)
    stored = store.submit(claim, role=reg.get("web2.authz"), context=context)
    challenge = store.add_challenge(
        stored["id"],
        challenger="web2.api",
        attack_type="mitigation_exists",
        argument=(
            "The claim assumes the order identifier reaches another tenant, but the handler may "
            "bind the request to the session tenant before the lookup; if that binding exists, "
            "the substitution fails before any invoice is returned."
        ),
        basis="reviewed api/orders.py:42 and the tenant middleware order of operations",
    )
    store.respond(
        challenge["id"], responder="web2.authz", outcome="rebut",
        argument=(
            "The tenant middleware runs before the handler but writes the tenant identifier into "
            "the session rather than the query; the handler still loads by the supplied order id, "
            "so the substitution reaches another tenant's invoice."
        ),
    )
    return store.get(stored["id"])


def poc_manifest(claim_id: str, asset_id: str = "app") -> dict:
    def variant(vid: str, flag: str, expected: dict) -> dict:
        return {"id": vid, "steps": [["python3", "poc.py", "--variant", flag]],
                "expected": expected}
    return {
        "claim_id": claim_id,
        "asset_id": asset_id,
        "files": {"poc.py": "# test placeholder; the null sandbox never executes this\n"},
        "setup": [],
        "variants": [
            variant("v1", "1", {"kind": "stdout_contains", "value": "VULN-CONFIRMED"}),
            variant("v2", "2", {"kind": "stdout_contains", "value": "VULN-CONFIRMED"}),
            {"id": "control", "negative": True,
             "steps": [["python3", "poc.py", "--control"]],
             "expected": {"kind": "no_observable", "value": "VULN-CONFIRMED"}},
        ],
    }


def run_row(variant_id: str, negative: bool = False, success: bool = True,
            control_clean: bool = True, isolation: str = "container",
            simulated: bool = False, run_no: int = 1) -> dict:
    return {
        "variant_id": variant_id,
        "negative": negative,
        "run_id": f"RUN-{run_no:04d}",
        "clean_snapshot": True,
        "success": success,
        "control_clean": control_clean,
        "exit_code": 0,
        "timed_out": False,
        "error": None,
        "isolation": isolation,
        "simulated": simulated,
        "stdout_sha256": "0" * 64,
    }


def triage_record(claim_id: str, severity: str = "medium", **overrides) -> dict:
    record = {
        "claim_id": claim_id,
        "actor": "triager",
        "verdict": "confirmed",
        "severity": severity,
        "justification": (
            "The triager reran both exploit variants from clean container snapshots and the "
            "negative control stayed clean, so the observable follows from the claim's "
            "precondition rather than from the harness."
        ),
        "trigger_preconditions": [
            "The attacker can reach the order detail endpoint with a valid session.",
            "The order identifier belongs to a different tenant.",
        ],
        "exploit_path": [
            "Authenticate as tenant A.",
            "Request the order identifier owned by tenant B.",
            "Observe tenant B's invoice in the response.",
        ],
        "root_cause": (
            "The handler authorizes the caller but selects the order by a client-supplied "
            "identifier without a tenant predicate, so object ownership is never checked."
        ),
        "root_cause_fix": (
            "Resolve orders through a tenant-scoped query, or check the order's tenant against "
            "the authenticated caller before serialization."
        ),
        "impact": {"summary": "A tenant can read another tenant's invoices.", "quantified": False},
        "similarity_review": (
            "The prior rejection log was checked; this claim uses a distinct component and "
            "parameter from the structurally similar rejects."
        ),
        "poc_manifest_sha256": "a" * 64,
        "runs": [
            run_row("v1", run_no=1),
            run_row("v2", run_no=2),
            run_row("control", negative=True, control_clean=True, run_no=3),
        ],
    }
    record.update(overrides)
    return record


def budget(tmp: Path, **overrides) -> BudgetManager:
    config = {
        "engagement": {"wall_seconds": 100, "api_calls": 10, "sandbox_seconds": 50},
        "per_agent": {"default": {"wall_seconds": 40, "api_calls": 5, "sandbox_seconds": 20}},
    }
    config.update(overrides)
    return BudgetManager(tmp, config)


def verbosity(level: str = "standard"):
    return preset(level)
