"""Deterministic next-action planner.

The store knows the legal edges; this module reads the current state and says which edge the
pipeline is waiting on, in priority order. It is read-only: it assigns nothing, appends nothing
and never picks a challenger on the record (the pairing layer does that when a challenge is
actually filed). Its job is to make the next required move explicit instead of leaving an
engagement to look finished because nothing raised an error.
"""

from __future__ import annotations

from pathlib import Path

from .surface import module_coverage, reviewed_paths
from .util import read_json, utc_now

# Lower number = more urgent. A rebutted claim is one triage away from a verdict; an
# unchallenged claim is one challenge away from being admissible.
PRIORITY = {
    "property_missing": 5,
    "triage": 10,
    "respond": 20,
    "challenge": 30,
    "variant_sweep": 35,
    "chain_interaction": 40,
    "adjust_review": 50,
    "coverage_batch": 55,
    "explore": 60,
    "blindspots": 65,
}

# `unconfirmed-theoretical` is a catalogued end state: a triager may re-open it, but it is
# not a mandatory next edge.
_OPEN = {"unverified", "challenged", "rebutted", "partially-confirmed"}


def _candidates(orch, claim) -> list:
    try:
        roles = orch.roles.challenge_candidates(claim)
    except Exception:  # noqa: BLE001
        return []
    return sorted(role.id for role in roles if not role.is_triager)


def _action(orch, claim, action: str, summary: str, command: str, **extra) -> dict:
    row = {
        "priority": PRIORITY[action],
        "action": action,
        "claim": claim["id"],
        "status": claim["status"],
        "claim_type": claim.get("claim_type"),
        "summary": summary,
        "command": command,
    }
    row.update(extra)
    return row


def next_actions(orch, limit: int = 50) -> dict:
    store = orch.store
    claims = store.all()
    actions = []

    for claim in claims:
        cid = claim["id"]
        status = claim["status"]
        if status not in _OPEN:
            continue
        if status == "rebutted":
            actions.append(_action(
                orch, claim, "triage",
                "the producer rebutted the challenge; a triager rerun decides confirmed/rejected",
                f"streatham triage --engagement <file> --claim {cid} --record <triage.json>",
            ))
        elif status == "challenged" and store.open_challenge(cid) is not None:
            challenge = store.open_challenge(cid)
            actions.append(_action(
                orch, claim, "respond",
                "an open challenge awaits the producer's answer",
                f"streatham respond --engagement <file> --challenge {challenge['id']} ...",
                challenge=challenge["id"],
                by=claim.get("produced_by"),
            ))
        elif status == "unverified" and store.open_challenge(cid) is None:
            actions.append(_action(
                orch, claim, "challenge",
                "no adversarial challenge is on record; the claim cannot advance without one",
                f"streatham challenge --engagement <file> --claim {cid} ...",
                candidates=_candidates(orch, claim),
                not_by=claim.get("produced_by"),
            ))
        elif status == "partially-confirmed":
            actions.append(_action(
                orch, claim, "triage",
                "a partially confirmed chain needs an explicit decision: upgrade or invalidate",
                f"streatham triage --engagement <file> --claim {cid} --record <triage.json>",
            ))

    # Chain proposals that cite interactions nobody answered.
    answers = orch.chains.answered_interactions()
    for claim in claims:
        if claim.get("claim_type") != "chain_proposal" or claim["status"] not in _OPEN:
            continue
        pending = [i for i in claim.get("interaction_ids") or [] if i not in answers]
        if pending:
            actions.append(_action(
                orch, claim, "chain_interaction",
                f"{len(pending)} cited cross-agent interaction(s) still unanswered",
                f"streatham chain answer --engagement <file> --interaction {pending[0]} ...",
                pending=pending,
            ))

    proposed = [a for a in orch.adjustments.all() if a.get("status") == "proposed"]
    if proposed:
        actions.append({
            "priority": PRIORITY["adjust_review"],
            "action": "adjust_review",
            "claim": None,
            "status": None,
            "claim_type": None,
            "summary": f"{len(proposed)} adjustment(s) await the triager's review",
            "command": "streatham adjust-review --engagement <file>",
            "adjustments": sorted(a["id"] for a in proposed),
        })

    surface_info = None
    manifest = read_json(Path(store.root) / "target_manifest.json", None)
    if isinstance(manifest, dict) and manifest.get("files"):
        refs = [ev.get("ref") for claim in claims for ev in (claim.get("evidence") or [])
                if isinstance(ev, dict)]
        cov = module_coverage(manifest, refs, reviewed_paths(store.root))
        surface_info = {
            "files": len(manifest["files"]),
            "cited_files": cov["cited_files"],
            "reviewed_files": cov["reviewed_files"],
            "modules": cov["modules"],
            "by_lang": (manifest.get("counts") or {}).get("by_lang") or {},
        }
        # Biggest uncovered module first: the plan should point where the surface is.
        for module, row in sorted(cov["modules"].items(), key=lambda kv: (-kv[1]["files"], kv[0])):
            if row["cited"] or row["reviewed"] or not row["files"]:
                continue
            actions.append({
                "priority": PRIORITY["explore"],
                "action": "explore",
                "claim": None,
                "status": None,
                "claim_type": None,
                "module": module,
                "files": row["files"],
                "summary": f"no claim has cited {module} ({row['files']} files in the target)",
                "command": f"streatham brief --role <role> --pass N   # then read {module}/",
            })

    # The property tree and its ledger: what the campaign is auditing for, and what is left.
    from . import coverage as coverage_ledger
    from . import properties as properties_tree
    if not properties_tree.read_statement(store.root):
        actions.append({
            "priority": PRIORITY["property_missing"],
            "action": "property_missing",
            "claim": None, "status": None, "claim_type": None,
            "summary": ("no security property is written; every finding and every list item is "
                        "unscoped until one exists"),
            "command": ("streatham property --engagement <file> init --statement '<what must "
                        "hold>' (or --auto to derive one from the signed assets)"),
        })
    else:
        ledger = coverage_ledger.summary(store.root)
        role = (orch.agents or [None])[0]
        for list_name, row in sorted(ledger["by_list"].items()):
            if not row["open"]:
                continue
            actions.append({
                "priority": PRIORITY["coverage_batch"],
                "action": "coverage_batch",
                "claim": None, "status": None, "claim_type": None,
                "list": list_name,
                "open": row["open"],
                "total": row["total"],
                "summary": (f"{row['open']} open {list_name.replace('_', ' ')} item(s); "
                            f"{row['audited']}/{row['total']} audited"),
                "command": (f"streatham dispatch-batch --engagement <file> --role {role or '<role>'} "
                            f"--agent opencode --list {list_name} --run"),
            })
        current = coverage_ledger.state(store.root)
        hot = [(item_id, row.get("deferred", 0)) for item_id, row in current.items()
               if row.get("deferred", 0) >= 2]
        if hot:
            actions.append({
                "priority": PRIORITY["coverage_batch"] - 2,
                "action": "coverage_batch",
                "claim": None, "status": None, "claim_type": None,
                "list": None,
                "open": len(hot),
                "total": None,
                "summary": (f"{len(hot)} item(s) deferred twice or more; re-batch them with "
                            "narrower scope or supply the missing material"),
                "items": [item_id for item_id, _ in hot][:10],
                "command": ("streatham dispatch-batch --engagement <file> "
                            f"--role {role or '<role>'} --agent opencode "
                            + " ".join(f"--item {item_id}" for item_id, _ in hot[:3])
                            + " --run"),
            })
        if ledger["total"] and not ledger["open"]:
            actions.append({
                "priority": PRIORITY["blindspots"],
                "action": "blindspots",
                "claim": None, "status": None, "claim_type": None,
                "summary": ("every enumerated item is audited or skipped; measure what the "
                            "lists never enumerated before calling the engagement covered"),
                "command": "streatham blindspots --engagement <file> --apply",
            })

    actions.sort(key=lambda row: (row["priority"], row.get("claim") or "", row["action"]))

    blockers = []
    if orch.preflight_result is None and not (store.root / "preflight.json").exists():
        blockers.append("preflight has not run")
    try:
        for kind in ("wall_seconds", "api_calls", "sandbox_seconds"):
            for role_id in orch.agents:
                if orch.budget.remaining(role_id, kind) <= 0:
                    blockers.append(f"budget exhausted: {role_id} {kind}")
                    break
    except Exception:  # noqa: BLE001
        pass

    exploration = []
    coverage = None
    if orch.knowledge is not None:
        plan = orch.knowledge_plan_now()
        coverage = orch.knowledge.coverage(store, plan)
        for role_id, meta in sorted((plan.get("roles") or {}).items()):
            cited = {str(i) for c in claims for i in (c.get("checklist_items") or [])}
            cited |= {str(v) for c in claims for v in (c.get("vectors") or [])}
            untested_items = [i for i in meta.get("checklist_items") or [] if i not in cited]
            untested_vectors = [v for v in meta.get("vectors") or [] if str(v) not in cited]
            if untested_items or untested_vectors:
                exploration.append({
                    "role": role_id,
                    "untested_items": untested_items[:6],
                    "untested_vectors": untested_vectors[:4],
                })

    return {
        "at": utc_now(),
        "engagement_id": orch.engagement_id,
        "surface": surface_info,
        "open_claims": len([c for c in claims if c["status"] in _OPEN]),
        "next": actions[:limit],
        "more": max(0, len(actions) - limit),
        "blockers": blockers,
        "exploration": exploration,
        "coverage_resolved": (coverage["total_resolved"] if orch.knowledge is not None else None),
        "note": (
            "Read-only plan derived from store state. It names the required next edge, not a "
            "finding; no action here changes a claim's status by itself."
        ),
    }
