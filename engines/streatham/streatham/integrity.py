"""Whole-engagement integrity assessment.

``ClaimStore.verify()`` proves the claim log could have happened. This goes further and checks
that everything the engagement points at still exists and still agrees: the knowledge citations,
the evidence refs against the target tree, the frozen PoC manifests, the corpus the plan was
built from, the target manifest, and whether the report is stale.

It answers one question for an auditor: *is this engagement internally consistent right now?*
It never changes state and never executes anything.
"""

from __future__ import annotations

from pathlib import Path

from .claims import manifest_hash
from .util import read_json, utc_now


def _report_problems(store, root: Path) -> list:
    meta = read_json(root / "report_meta.json", None)
    if not isinstance(meta, dict):
        return ["no report_meta.json: the report has never been rendered"]
    claims = store.all()

    def ids(status, claim_type=None):
        return sorted(c["id"] for c in claims if c["status"] == status
                      and (claim_type is None or c.get("claim_type") == claim_type))

    expected = {
        "confirmed_findings": ids("poc-confirmed"),
        "static_findings": ids("statically-confirmed"),
        "theoretical": ids("unconfirmed-theoretical"),
        "rejected": ids("rejected"),
        "partial_chains": ids("partially-confirmed"),
    }
    # confirmed_findings in the report excludes chains, which are listed separately.
    expected["confirmed_findings"] = [
        cid for cid in expected["confirmed_findings"]
        if store.get(cid).get("claim_type") != "chain_proposal"
    ]
    problems = []
    for key, want in expected.items():
        got = sorted(meta.get(key) or [])
        if got != want:
            problems.append(f"report is stale: {key} is {got}, store has {want}")
    return problems


def assess(orch) -> dict:
    store = orch.store
    root = Path(store.root)
    problems: list = []
    checks: dict = {}

    try:
        checks["store"] = store.verify()
    except Exception as exc:  # noqa: BLE001 - the assessment reports, it does not raise
        checks["store"] = {"ok": False}
        problems.append(f"store: {exc}")

    try:
        claims = store.all()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "at": utc_now(), "checks": checks,
                "problems": problems + [f"claims unreadable: {exc}"]}

    knowledge = getattr(orch, "knowledge", None)
    if knowledge is not None:
        bad = []
        for claim in claims:
            try:
                knowledge.validate_refs(claim)
            except Exception as exc:  # noqa: BLE001
                bad.append(f"{claim['id']}: {exc}")
        checks["knowledge_refs"] = {"checked": len(claims), "problems": bad}
        problems.extend(f"knowledge citation: {problem}" for problem in bad)

        plan = read_json(root / "knowledge_plan.json", None)
        if isinstance(plan, dict) and plan.get("corpus_sha256"):
            if plan["corpus_sha256"] != knowledge.digest:
                problems.append(
                    "knowledge plan was built from a different corpus digest "
                    f"({plan['corpus_sha256'][:12]} != {knowledge.digest[:12]})"
                )

    if store.target_root is not None:
        try:
            refs = store.check_evidence_refs()
            checks["evidence_refs"] = {"checked": refs["checked"], "unresolved": refs["unresolved"]}
            problems.extend(f"evidence ref: {row['claim']} {row['ref']}: {row['problem']}"
                            for row in refs["unresolved"])
        except Exception as exc:  # noqa: BLE001
            problems.append(f"evidence refs: {exc}")
    else:
        checks["evidence_refs"] = {"skipped": "no target root configured"}

    manifest_root = root / "pocs"
    frozen_problems = []
    for claim in claims:
        frozen = (claim.get("flags") or {}).get("poc_manifest_sha256")
        if not frozen:
            continue
        path = manifest_root / f"{claim['id']}.json"
        if not path.exists():
            frozen_problems.append(f"{claim['id']}: frozen manifest file is missing")
            continue
        actual = manifest_hash(read_json(path))
        if actual != frozen:
            frozen_problems.append(f"{claim['id']}: manifest hash {actual[:12]} != frozen {frozen[:12]}")
    checks["frozen_manifests"] = {"problems": frozen_problems}
    problems.extend(f"frozen PoC: {problem}" for problem in frozen_problems)

    target_manifest = read_json(root / "target_manifest.json", None)
    if isinstance(target_manifest, dict) and store.target_root is not None:
        if target_manifest.get("root") != str(Path(store.target_root).resolve()):
            problems.append(
                f"target manifest was built for {target_manifest.get('root')!r}, "
                f"not {str(Path(store.target_root).resolve())!r}"
            )

    if claims:
        problems.extend(_report_problems(store, root))

    # The property tree and its coverage ledger are part of the engagement's truth: a tick
    # that cites no dispatch, or a finding anchored to a property that does not exist, makes
    # the report's coverage claim false even when every claim is internally valid.
    try:
        from . import coverage as coverage_ledger
        from . import properties as properties_tree
        coverage_check = coverage_ledger.verify(root, target_root=store.target_root)
        checks["coverage_ledger"] = {
            "items": coverage_check["items"],
            "ticks": coverage_check["ticks"],
            "problems": coverage_check["problems"],
        }
        problems.extend(f"coverage: {problem}" for problem in coverage_check["problems"])
        items = {item["id"]: item for item in properties_tree.load(root)}
        statement = properties_tree.read_statement(root)
        if statement:
            unanchored = []
            for claim in claims:
                if claim.get("claim_type") not in {"vulnerability", "control_observation"}:
                    continue
                anchor = claim.get("property")
                if not anchor:
                    unanchored.append(claim["id"])
                    continue
                if anchor not in items or items[anchor].get("list") != "property":
                    problems.append(f"{claim['id']}: property anchor {anchor} does not resolve")
            checks["property_anchors"] = {"unanchored": unanchored}
            if unanchored:
                problems.append(
                    f"{len(unanchored)} finding(s) name no property: {', '.join(unanchored[:8])}"
                )
    except Exception as exc:  # noqa: BLE001 - the assessment reports, it does not raise
        problems.append(f"coverage/property tree: {exc}")

    return {
        "at": utc_now(),
        "engagement_id": orch.engagement_id,
        "ok": not problems,
        "problems": problems,
        "checks": checks,
        "confirmation_tracks": orch.confirmation_tracks(),
        "note": ("Read-only consistency check over the stored engagement. "
                 "An empty problem list is not proof of correctness, only that every "
                 "cross-reference still resolves."),
    }
