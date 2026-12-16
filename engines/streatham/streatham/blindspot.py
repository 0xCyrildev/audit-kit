"""Blindspot assessment: what this campaign is not looking at.

Every auditor is disciplined into looking inside its batch. That produces consistent, reviewable
output, but its completeness is bounded by the framing: an unenumerated file, an unenumerated
class, an asset nobody claimed, a property whose leaves were never dispatched. This module
measures the framing itself, deterministically, so the answer does not depend on a model noticing
its own omissions.

It never changes coverage. Its proposals are list additions a human can read and apply; the
report is the canonical record of what the campaign could not see.
"""

from __future__ import annotations

from pathlib import Path

from . import coverage as C
from . import properties as P
from .claims import ATTACK_CLASSES
from .surface import SOURCE_LANGS, module_coverage, reviewed_paths
from .util import ensure_dir, read_json, utc_now

MAX_LISTED = 40


def _source_files(manifest: dict) -> list[str]:
    return [node["label"] for node in (manifest or {}).get("files") or []
            if node.get("props", {}).get("lang") in SOURCE_LANGS]


def assess(orch) -> dict:
    root = Path(orch.root)
    items = P.load(root)
    current = C.state(root)
    claims = orch.store.all()
    manifest = read_json(root / "target_manifest.json", None)
    statement = P.read_statement(root)
    if not isinstance(manifest, dict):
        manifest = {}

    by_list: dict = {}
    for item in items:
        by_list.setdefault(item["list"], []).append(item)

    def open_in(list_name):
        return [item for item in by_list.get(list_name, [])
                if (current.get(item["id"]) or {}).get("verdict") not in {"audited", "skipped"}]

    def never_dispatched(list_name):
        return [item["id"] for item in by_list.get(list_name, [])
                if not (current.get(item["id"]) or {}).get("dispatch")]

    findings = []

    unanchored = [c["id"] for c in claims
                  if c.get("claim_type") in {"vulnerability", "control_observation"}
                  and not c.get("property")]
    if unanchored:
        findings.append({
            "spot": "findings without a property anchor",
            "missing": f"{len(unanchored)} finding(s) name no P-#### property",
            "why": ("a finding that is not anchored to the property it violates cannot be "
                    "checked against scope, and the report cannot prove what it was auditing for"),
            "starting_points": unanchored[:MAX_LISTED],
            "confidence": "high",
            "severity_if_real": "coverage claim, not a vulnerability",
        })

    if by_list.get("property") and len(open_in("property")) == len(by_list["property"]):
        findings.append({
            "spot": "property tree never audited",
            "missing": "no property item has been dispatched",
            "why": ("failure modes and code locations are lenses on the property; if the "
                    "property itself is never argued, no finding can be checked for whether it "
                    "breaks the boundary the engagement claims to defend"),
            "starting_points": [item["id"] for item in by_list["property"][:MAX_LISTED]],
            "confidence": "high",
            "severity_if_real": "coverage claim",
        })

    enumerated = {str(item.get("path")) for item in by_list.get("code_location", [])}
    missing_files = sorted(set(_source_files(manifest)) - enumerated)
    if manifest and missing_files:
        findings.append({
            "spot": "source files outside the code lens",
            "missing": f"{len(missing_files)} source file(s) are in the target and in no list",
            "why": ("an auditor is only dispatched on an enumerated item; a file that was never "
                    "listed is read by nobody, however thorough every dispatched batch is"),
            "starting_points": missing_files[:MAX_LISTED],
            "confidence": "high",
            "severity_if_real": "coverage claim",
        })

    assets = [asset.to_dict() for asset in orch.guard.assets]
    cited_assets = {c.get("asset_id") for c in claims}
    unclaimed_assets = [asset.get("id") for asset in assets
                        if asset.get("id") and asset.get("id") not in cited_assets]
    if unclaimed_assets:
        findings.append({
            "spot": "assets with no claim",
            "missing": f"{len(unclaimed_assets)} signed in-scope asset(s) never produced a claim",
            "why": ("a signed asset with no hypothesis is either genuinely clean or was never "
                    "looked at; the coverage ledger cannot tell those apart without a dispatch"),
            "starting_points": unclaimed_assets[:MAX_LISTED],
            "confidence": "medium",
            "severity_if_real": "coverage claim",
        })

    if manifest:
        refs = [ev.get("ref") for claim in claims for ev in (claim.get("evidence") or [])
                if isinstance(ev, dict)]
        cov = module_coverage(manifest, refs, reviewed_paths(root))
        cold = [module for module, row in sorted(
            cov["modules"].items(), key=lambda kv: (-kv[1]["files"], kv[0]))
            if not row["cited"] and not row["reviewed"] and row["files"]]
        if cold:
            findings.append({
                "spot": "modules with no citation and no review",
                "missing": f"{len(cold)} module(s) have no claim and no recorded review",
                "why": ("module coverage is the coarsest honest measure of where the engagement "
                        "has looked; cold modules are where a missed bug survives longest"),
                "starting_points": cold[:MAX_LISTED],
                "confidence": "high",
                "severity_if_real": "coverage claim",
            })

    hot_deferrals = [(item_id, row.get("deferred", 0)) for item_id, row in current.items()
                     if row.get("deferred", 0) >= 2]
    if hot_deferrals:
        findings.append({
            "spot": "items deferred twice or more",
            "missing": f"{len(hot_deferrals)} item(s) were attempted and not covered",
            "why": ("repeated deferral means the batch is too broad, the context is missing, or "
                    "the item is not answerable from the target; each is a framing problem the "
                    "campaign should fix rather than re-dispatch unchanged"),
            "starting_points": [f"{item_id} (x{count})" for item_id, count in
                                sorted(hot_deferrals, key=lambda row: -row[1])[:MAX_LISTED]],
            "confidence": "high",
            "severity_if_real": "coverage claim",
        })

    claimed_classes = {c.get("attack_class") for c in claims if c.get("attack_class")}
    enumerated_classes = {item.get("attack_class") for item in by_list.get("failure_mode", [])}
    uncovered_classes = sorted(claimed_classes - enumerated_classes)
    if uncovered_classes:
        findings.append({
            "spot": "claimed attack classes with no failure mode",
            "missing": f"{len(uncovered_classes)} class(es) appear in findings but in no lens",
            "why": ("a class that can produce a finding but has no pattern-level entry cannot be "
                    "hunted for systematically; the finding arrived by luck"),
            "starting_points": uncovered_classes[:MAX_LISTED],
            "confidence": "medium",
            "severity_if_real": "coverage claim",
        })

    no_vector = sorted(set(ATTACK_CLASSES) - enumerated_classes)
    if no_vector and manifest:
        findings.append({
            "spot": "attack vocabulary outside the failure-mode lens",
            "missing": f"{len(no_vector)} controlled attack classes have no failure mode",
            "why": ("the claim schema accepts these classes, so an auditor can file one; a list "
                    "that cannot represent it will never dispatch a hunt for it"),
            "starting_points": no_vector[:MAX_LISTED],
            "confidence": "low",
            "severity_if_real": "coverage claim",
        })

    audited_no_cite = [item_id for item_id, row in current.items()
                       if row.get("verdict") == "audited" and not row.get("evidence")]
    if audited_no_cite:
        findings.append({
            "spot": "audited items with no citation",
            "missing": f"{len(audited_no_cite)} tick(s) carry no evidence reference",
            "why": ("a tick without a citation is a claim about work nobody can re-check; it is "
                    "the shape of a scan reported as an audit"),
            "starting_points": audited_no_cite[:MAX_LISTED],
            "confidence": "high",
            "severity_if_real": "coverage claim",
        })

    return {
        "at": utc_now(),
        "statement": statement,
        "counts": {list_name: len(rows) for list_name, rows in by_list.items()},
        "coverage": C.summary(root),
        "findings": findings,
        "claims": len(claims),
        "audited_items": len([row for row in current.values() if row.get("verdict") == "audited"]),
    }


def propose(orch, assessment: dict | None = None) -> list:
    """List-shaped additions the assessment implies, ready for ``properties.append_many``."""
    data = assessment or assess(orch)
    items = P.load(orch.root)
    have = {item["list"] for item in items}
    out = []
    for spot in data["findings"]:
        name = spot["spot"]
        if name == "source files outside the code lens":
            for rel in spot["starting_points"]:
                out.append({"list": "code_location",
                            "text": f"{rel} — listed by the blindspot scan but never enumerated",
                            "path": rel, "risk": 3, "source": "blindspot"})
        elif name == "claimed attack classes with no failure mode":
            from .enumerate import ATTACK_PATTERNS
            for attack_class in spot["starting_points"]:
                text = ATTACK_PATTERNS.get(attack_class)
                if text:
                    out.append({"list": "failure_mode", "text": text,
                                "attack_class": attack_class, "risk": 3,
                                "source": "blindspot"})
    return out


def report(orch, path: Path | None = None) -> dict:
    data = assess(orch)
    out_dir = ensure_dir(Path(orch.root) / "blindspots")
    stamp = utc_now().replace(":", "").replace("-", "")
    path = path or out_dir / f"{stamp}.md"
    lines = [
        "# Blindspot report", "",
        f"- **Engagement**: {orch.engagement_id}",
        f"- **At**: {data['at']}",
        f"- **Claims read**: {data['claims']}",
        f"- **Items audited**: {data['audited_items']}",
        f"- **Lists**: " + ", ".join(f"{k} {v}" for k, v in sorted(data["counts"].items())),
        "",
        "## Summary", "",
        (f"{len(data['findings'])} candidate blind spot(s). Coverage is "
         f"{data['coverage']['audited']}/{data['coverage']['total']} items. "
         "These are gaps in what the campaign is looking for, not findings."),
        "",
        "## Candidate blind spots", "",
    ]
    for index, spot in enumerate(data["findings"], 1):
        lines += [
            f"### {index}. {spot['spot']}", "",
            f"- **What is missing**: {spot['missing']}",
            f"- **Why it stays missing**: {spot['why']}",
            f"- **Starting points**: " + (", ".join(str(x) for x in spot["starting_points"])
                                          or "none"),
            f"- **Confidence**: {spot['confidence']}",
            f"- **Severity if real**: {spot['severity_if_real']}",
            "",
        ]
    lines += ["## Proposed list additions", "",
              "Apply with `streatham blindspots --apply`; each respects its list's floor.", ""]
    for item in propose(orch, data):
        lines.append(f"- `{item['list']}`: {item['text']}")
    text = "\n".join(lines).rstrip() + "\n"
    path.write_text(text, encoding="utf-8")
    return {"report": str(path), "findings": len(data["findings"]),
            "proposals": len(propose(orch, data)), "coverage": data["coverage"]}
