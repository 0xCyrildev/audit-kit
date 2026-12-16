"""The campaign loop: enumerate, batch, dispatch, read back, tick, repeat.

This is the coordinator fourfold gives to a model, written as deterministic code. The harness
picks the batch, records the labels, launches one auditor, verifies the readback against the
labels, ticks only what the auditor echoed and cited, and re-plans from the new state. The model
never decides what it covered.

The loop stops on any of four honest conditions: the lists are covered, the dispatch cap is
reached, the budget is spent, or the auditor keeps deferring (which means the batch is too broad
or the material is missing - not that the item is done).
"""

from __future__ import annotations

from pathlib import Path

from . import coverage as C
from . import properties as P
from .errors import ValidationError
from .executor import dispatch_batch
from .surface import build_manifest
from .util import read_json, utc_now, write_json

AUTO_PROPERTY = {
    "web2": (
        "An unauthenticated or lower-privileged caller of {target} must not be able to read or "
        "modify another user's data, move value without the owner's authorization, or make the "
        "service act with a role or identity the server did not grant them."
    ),
    "mobile": (
        "A user of {target} must not be able to recover another user's key material or session "
        "from the client, or make the backend accept an action the server would not authorize "
        "for that user."
    ),
    "evm": (
        "No caller of {target} may create, destroy or move value outside the documented "
        "issuance and authorization rules, including across reentrancy, oracle and governance "
        "paths."
    ),
    "move": (
        "No transaction against {target} may exercise a capability, reuse an object, or compose "
        "calls in a way that breaks the module's ownership and lifecycle invariants."
    ),
    "rust": (
        "No instruction to {target} may change state without the documented signer, use an "
        "account that fails its owner/PDA/type checks, or abort a required path with attacker "
        "input."
    ),
}


def _asset_kind(asset: dict) -> str:
    raw = str(asset.get("kind") or "").lower()
    if raw in AUTO_PROPERTY:
        return raw
    if raw in {"api", "backend", "web", "website", "service"}:
        return "web2"
    if raw in {"client", "app", "ios", "android"}:
        return "mobile"
    if raw in {"program", "contract", "smart_contract", "solana"}:
        return "rust"
    if raw == "evm":
        return "evm"
    return "web2"


def auto_statement(orch) -> str:
    """A property paragraph derived from the signed assets, for an explicitly autonomous run."""
    target = str(orch.data.get("target") or orch.engagement_id)
    kinds = []
    for asset in orch.guard.assets:
        kind = _asset_kind(asset.to_dict())
        if kind not in kinds:
            kinds.append(kind)
    clauses = []
    for kind in kinds[:2]:
        clauses.append(AUTO_PROPERTY[kind].format(target=target))
    text = " ".join(clauses) or AUTO_PROPERTY["web2"].format(target=target)
    return text


def ensure_surface(orch) -> dict | None:
    if orch.target_root is None:
        return None
    path = Path(orch.root) / "target_manifest.json"
    manifest = read_json(path, None)
    if isinstance(manifest, dict) and manifest.get("files"):
        return manifest
    manifest = build_manifest(orch.target_root)
    write_json(path, manifest)
    return manifest


def ensure_statement(orch, auto: bool = False) -> str:
    statement = P.read_statement(orch.root)
    if statement:
        return statement
    if not auto:
        raise ValidationError(
            "this engagement has no security property. Write one with "
            "`streatham property init --statement ...`, or pass --auto-property to let the "
            "harness derive one from the signed assets (and review it afterwards)"
        )
    text = auto_statement(orch)
    P.write_statement(orch.root, text, out_of_scope=[])
    return P.read_statement(orch.root)


def ensure_lists(orch, auto: bool = False) -> dict:
    """Fill any empty lens. Enumeration is cheap; an empty list is a lens nobody looked through."""
    from . import enumerate as E

    statement = ensure_statement(orch, auto=auto)
    manifest = ensure_surface(orch)
    languages = orch.target_languages()
    existing = P.load(orch.root)
    out = {}

    def has(list_name):
        return any(item["list"] == list_name for item in existing)

    if not has("property"):
        out["property"] = E.run(orch.root, "property", kb=orch.knowledge,
                                assets=[a.to_dict() for a in orch.guard.assets],
                                languages=languages, statement=statement)
    if not has("failure_mode"):
        out["failure_mode"] = E.run(orch.root, "failure_mode", kb=orch.knowledge,
                                    languages=languages, statement=statement)
    if not has("code_location") and manifest is not None:
        out["code_location"] = E.run(orch.root, "code_location", manifest=manifest,
                                     target_root=orch.target_root)
    if not has("spec_statement") and manifest is not None:
        out["spec_statement"] = E.run(orch.root, "spec_statement", manifest=manifest,
                                      target_root=orch.target_root)
    return {"statement": statement, "lists": out}


def _why(orch, rows: list, summary: dict) -> str:
    first = rows[0]
    ctx = first.get("path") or first.get("parent") or first.get("doc") or first["list"]
    return (
        f"{first['list']} item {first['id']} is the highest-risk open item "
        f"(risk {first.get('risk', 3)}); {summary['audited']} of {summary['total']} items are "
        f"audited and this batch shares the working context {ctx!r}, so one careful read "
        f"serves all {len(rows)} item(s)."
    )


def run(orch, role: str, agent: str, max_dispatches: int = 20, run: bool = False,
        submit: bool = True, timeout: int = 900, runner=None, auto: bool = False,
        max_consecutive_deferrals: int = 3) -> dict:
    """Walk the coverage ledger until it is covered, capped, or out of budget."""
    if role not in orch.agents:
        raise ValidationError(f"{role} is not in this engagement's dispatched agents")
    prepared = ensure_lists(orch, auto=auto)
    dispatches = []
    consecutive_deferrals = 0
    stop = "max_dispatches"
    for number in range(max(1, int(max_dispatches))):
        if not orch.budget.can_start(role):
            stop = "budget_exhausted"
            break
        rows = C.batch(orch.root, limit=3)
        if not rows:
            stop = "covered"
            break
        state = C.summary(orch.root)
        result = dispatch_batch(orch, role, agent, rows, _why(orch, rows, state),
                                run=run, timeout=timeout, runner=runner, submit=submit)
        dispatches.append({
            "dispatch": result["dispatch"]["id"],
            "items": [row["id"] for row in rows],
            "ran": result.get("ran"),
            "error": result.get("error"),
            "readback": bool(result.get("readback")),
            "audited": len((result.get("readback_result") or {}).get("audited") or []),
            "deferred": len((result.get("readback_result") or {}).get("deferred") or []),
            "submitted": len(result.get("submitted") or []),
        })
        if not run:
            stop = "dry_run"
            break
        if result.get("error") or not result.get("readback"):
            stop = "no_readback"
            break
        readback = result["readback_result"]
        if readback.get("deferred") and not readback.get("audited"):
            consecutive_deferrals += 1
        else:
            consecutive_deferrals = 0
        if consecutive_deferrals >= max_consecutive_deferrals:
            stop = "repeated_deferral"
            break
        if not readback.get("audited") and not readback.get("deferred"):
            stop = "no_progress"
            break
    summary = C.summary(orch.root)
    return {
        "at": utc_now(),
        "role": role,
        "agent": agent,
        "ran": bool(run),
        "statement": prepared["statement"],
        "prepared": prepared["lists"],
        "dispatches": dispatches,
        "stop": stop,
        "coverage": summary,
        "open": C.summary(orch.root)["open"],
    }
