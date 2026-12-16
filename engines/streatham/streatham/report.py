"""Report rendering. The report may not state a state the store did not grant.

Confirmed findings, partially-confirmed chains, theoretical catalogue and rejected hypotheses are
separate sections. Patterns and guardrail hypotheses are labelled as non-findings. Every confirmed
entry points at the triager's own rerun, not at an agent's claim that it ran.
"""

from __future__ import annotations

import json
from pathlib import Path

from .severity import rank
from .util import read_json, read_jsonl, sha256_file, utc_now, write_json

NOT_FINDING = "NOT A FINDING"


def _cell(value) -> str:
    return str(value if value is not None else "").replace("|", "\\|").replace("\n", " ")


def _last_triage(store, claim_id):
    records = store.triage_records(claim_id)
    return records[-1] if records else {}


def _runs_line(triage: dict) -> str:
    if triage.get("track") == "static":
        return "NOT EXECUTED (static track: independent source re-read)"
    runs = triage.get("runs") or []
    if not runs:
        return "no rerun"
    bits = []
    for run in runs:
        tag = "control" if run.get("negative") else "exploit"
        state = "clean" if run.get("control_clean") else ("success" if run.get("success") else "fail")
        if run.get("error"):
            state = f"error: {run['error']}"
        if run.get("simulated"):
            state += ", SIMULATED"
        bits.append(f"{run.get('variant_id')} ({tag}) {state}")
    return "; ".join(bits)


def _knowledge_line(kb, claim) -> str | None:
    items = claim.get("checklist_items") or []
    vectors = claim.get("vectors") or []
    if not items and not vectors:
        return None
    bits = []
    for item_id in items:
        try:
            item = kb.item(str(item_id))
            title = item.checklist_title
            short = title.split(" — ", 1)[1] if " — " in title else title
            bits.append(f"`{item_id}` ({short})")
        except Exception:  # noqa: BLE001
            bits.append(f"`{item_id}`")
    for vector_id in vectors:
        try:
            vector = kb.vector(vector_id)
            bits.append(f"V{vector_id} ({vector.title})")
        except Exception:  # noqa: BLE001
            bits.append(f"V{vector_id}")
    return ", ".join(bits)


def _finding_block(orch, claim, triage, heading_level="###") -> list:
    lines = []
    sev = (claim.get("severity") or "unassigned").upper()
    lines.append(f"{heading_level} {claim['id']} — {sev}: {claim.get('hypothesis', '')[:140]}")
    lines.append("")
    lines.append(f"- **Component:** `{claim.get('target_component')}`")
    lines.append(f"- **Attack class:** `{claim.get('attack_class') or claim.get('claim_type')}`")
    lines.append(f"- **Produced by:** `{claim.get('produced_by')}`")
    kb = getattr(orch.store, "knowledge", None)
    if kb is not None:
        cited = _knowledge_line(kb, claim)
        if cited:
            lines.append(f"- **Knowledge cited:** {cited}")
    if claim.get("control_id"):
        lines.append(f"- **Bypassed control:** `{claim['control_id']}`")
    lines.append(f"- **Trigger preconditions:** {'; '.join(triage.get('trigger_preconditions') or [])}")
    lines.append(f"- **Root cause:** {triage.get('root_cause', '')}")
    lines.append(f"- **Impact:** {(triage.get('impact') or {}).get('summary', '')}")
    lines.append(f"- **Fix:** {triage.get('root_cause_fix', '')}")
    path = triage.get("exploit_path") or []
    if path:
        lines.append("- **Exploit path:**")
        for i, step in enumerate(path, 1):
            lines.append(f"  {i}. {step}")
    lines.append(f"- **Triager rerun:** {_runs_line(triage)}")
    if triage.get("poc_manifest_sha256"):
        lines.append(f"- **PoC manifest SHA-256:** `{triage['poc_manifest_sha256']}`")
    if triage.get("track") == "static":
        lines.append("- **Confirmation track:** STATIC source proof - no code was executed.")
        lines.append(f"- **Static argument:** {triage.get('static_argument', '')}")
        lines.append(f"- **Re-read refs:** {', '.join(f'`{r}`' for r in triage.get('reviewed_refs') or [])}")
        lines.append(f"- **Falsification attempted:** {triage.get('falsification', '')}")
    if triage.get("similar_rejections"):
        lines.append(f"- **Similar prior rejects reviewed:** " +
                     ", ".join(f"{s['claim_id']} ({s['score']})" for s in triage["similar_rejections"]))
    if triage.get("similarity_review"):
        lines.append(f"- **Similarity review:** {triage['similarity_review']}")
    if any(r.get("simulated") for r in triage.get("runs") or []):
        lines.append("- **Provenance:** SIMULATED dry-run evidence; not a real target confirmation.")
    lines.append("")
    return lines


def write_report(orch, correlation=None, guardrails=None, chains=None, patterns=None,
                 adjustment_review=None) -> dict:
    store = orch.store
    root = store.root
    store.write_projections()
    claims = store.all()
    confirmed = [c for c in claims if c["status"] == "poc-confirmed"]
    chains_confirmed = [c for c in confirmed if c.get("claim_type") == "chain_proposal"]
    confirmed_findings = [c for c in confirmed if c.get("claim_type") != "chain_proposal"]
    confirmed_findings.sort(key=lambda c: (-rank(c.get("severity") or "informational"), c["id"]))
    static_findings = [c for c in claims if c["status"] == "statically-confirmed"]
    static_findings.sort(key=lambda c: (-rank(c.get("severity") or "informational"), c["id"]))
    theoretical = store.theoretical()
    rejected = store.rejected()
    partial = [c for c in claims if c["status"] == "partially-confirmed"]
    unclear = [c for c in claims
               if (c.get("flags") or {}).get("manual_review")
               and c["status"] not in {"rejected", "poc-confirmed", "statically-confirmed"}]
    patterns_data = patterns if patterns is not None else read_json(root / "emergent_patterns.json", {}) or {}
    guardrails_data = guardrails if guardrails is not None else read_json(root / "guardrail_bypass_hypotheses.json", {}) or {}
    adjustment_data = adjustment_review or read_json(root / "adjustment_review.json", {}) or {}
    rejected_file = read_json(root / "rejected_hypotheses.json", {}) or {}
    pairing_report = orch.pairing.rotation_report()

    lines = []
    add = lines.append
    add(f"# Streatham report — {orch.engagement_id}")
    add("")
    if orch.dry_run:
        add("> **SIMULATED DRY RUN.** No real target was touched. Confirmed states below were "
            "produced by scripted sandbox outcomes to exercise the orchestration logic; they are "
            "not evidence about any real system.")
        add("")
    add(f"- **Generated:** {utc_now()}")
    add(f"- **Program:** {orch.data.get('program', '—')}")
    add(f"- **Target:** `{orch.data.get('target', '—')}`")
    add(f"- **Scope digest:** `{orch.guard.digest}`")
    add(f"- **Verbosity:** `{orch.verbosity.level}` ({orch.verbosity.source})")
    add(f"- **Claims:** {len(claims)} · confirmed findings {len(confirmed_findings)} · "
        f"static findings (not executed) {len(static_findings)} · "
        f"confirmed chains {len(chains_confirmed)} · theoretical {len(theoretical)} · "
        f"rejected {len(rejected)}")
    add("")

    add("## Authorization and scope")
    add("")
    auth = orch.guard.authorization
    add(f"- Authorized by: **{auth.get('signed_by')}** at {auth.get('signed_at')}")
    add(f"- Authorization reference: `{auth.get('reference')}`")
    if auth.get("synthetic") and orch.guard.dry_run:
        add("- Signed scope: **synthetic dry run** — no human signature is claimed; the loaded scope "
            "digest is reported below for traceability, not as an authorization.")
    else:
        add(f"- Signed scope SHA-256: `{auth.get('scope_sha256') or orch.guard.digest}` "
            f"({'matches' if (auth.get('scope_sha256') or orch.guard.digest) == orch.guard.digest else 'MISMATCH'})")
    add(f"- Live interaction: **{orch.guard.live_interaction}**; passive recon allowed: "
        f"**{orch.guard.passive_recon_allowed}**")
    add("- No exploitation was run against a live/production target. PoC execution is sandbox-only.")
    add("")
    add("| Asset | Kind | Mode | Allowed purposes | Hosts |")
    add("|---|---|---|---|---|")
    for asset in orch.guard.assets:
        add(f"| `{asset.id}` | {asset.kind} | {asset.mode} | {', '.join(asset.allowed_purposes)} | "
            f"{', '.join(asset.hosts) or '—'} |")
    add("")

    add("## Method and verbosity")
    add("")
    add(f"- Passes per phase: {orch.verbosity.passes_per_phase}")
    add(f"- Cross-correlation: {'on' if orch.verbosity.cross_correlation else 'off'}")
    add(f"- Pattern synthesis: {'on' if orch.verbosity.pattern_synthesis else 'off'}")
    add(f"- Guardrail-bypass generation: {'on' if orch.verbosity.guardrail_bypass else 'off'} "
        f"({orch.verbosity.bypasses_per_control} hypotheses/control)")
    add(f"- Theoretical catalogue: {'on' if orch.verbosity.theoretical_catalog else 'off'}")
    add(f"- Combinatorial sweep: {'on' if orch.verbosity.combinatorial_sweep else 'off'}")
    preflight = read_json(root / "preflight.json", {}) or {}
    tracks = preflight.get("confirmation_tracks") if isinstance(preflight, dict) else None
    if tracks:
        detail = ", ".join(f"`{track}`" for track in tracks)
        if tracks == ["static"]:
            detail += (" - no executable asset, so findings can only be source-proof "
                       "(see the static-track section)")
        add(f"- Confirmation tracks available: {detail}")
    if orch.verbosity.recommendation:
        rec = orch.verbosity.recommendation
        add(f"- Risk recommendation: {rec.get('level')} (score {rec.get('score')}): "
            f"{'; '.join(rec.get('reasons') or [])}")
    add("")
    add("Verbosity changes analysis depth and breadth only. It is not consulted by the scope or "
        "authorization gate.")
    add("")

    add("## Confirmed findings")
    add("")
    if not confirmed_findings:
        add("None. No claim reached `poc-confirmed`.")
    for claim in confirmed_findings:
        triage = _last_triage(store, claim["id"])
        lines.extend(_finding_block(orch, claim, triage))
        if claim.get("claim_type") == "compound":
            add("- **Constituents (all independently confirmed):**")
            for cid in claim.get("constituents") or []:
                src = store.get(cid)
                add(f"  - `{cid}` — {src.get('severity', 'unassigned')} — {src.get('attack_class')}: "
                    f"{src.get('hypothesis', '')[:120]}")
            add(f"- **Stated relation:** {claim.get('relation')}")
            add("")

    add("## Statically confirmed (source proof - not executed)")
    add("")
    add("**NOT EXECUTED.** These were confirmed by an independent re-read of the source, not by "
        "running a PoC. The defect is demonstrated in the code; no runtime behaviour was observed. "
        "They are kept separate from `poc-confirmed` findings on purpose.")
    add("")
    if not static_findings:
        add("None.")
    for claim in static_findings:
        triage = _last_triage(store, claim["id"])
        lines.extend(_finding_block(orch, claim, triage))
    add("")

    add("## Confirmed chains")
    add("")
    if not chains_confirmed:
        add("None. A chain requires every link independently confirmed and one continuous end-to-end "
            "PoC rerun by the triager.")
    for chain in chains_confirmed:
        triage = _last_triage(store, chain["id"])
        add(f"### {chain['id']} — {(chain.get('severity') or '').upper()} (proposed "
            f"{(chain.get('proposed_severity') or '').upper()})")
        add("")
        add(chain.get("hypothesis", ""))
        add("")
        add("| Link | Base severity | Contributes | Hypothesis |")
        add("|---|---|---|---|")
        roles = {r["claim_id"]: r["contributes"] for r in chain.get("role_of_each_link") or []}
        for cid in chain.get("links") or []:
            src = store.get(cid)
            add(f"| `{cid}` | {src.get('severity', 'unassigned')} | {roles.get(cid)} | "
                f"{_cell(src.get('hypothesis', '')[:120])} |")
        add("")
        add(f"- **End-to-end rerun:** {_runs_line(triage)}")
        add(f"- **Trigger preconditions:** {'; '.join(triage.get('trigger_preconditions') or [])}")
        add(f"- **Root cause:** {triage.get('root_cause', '')}")
        add(f"- **Fix:** {triage.get('root_cause_fix', '')}")
        add(f"- **PoC manifest SHA-256:** `{triage.get('poc_manifest_sha256', '')}`")
        add("")

    add("## Partially confirmed chains")
    add("")
    if not partial:
        add("None.")
    for chain in partial:
        add(f"### {chain['id']} — chain failed end-to-end; links stand individually")
        add("")
        add(f"- Proposed severity: {chain.get('proposed_severity')}")
        add(f"- Why the handoff failed: {chain.get('partial_reason')}")
        for cid in chain.get("links") or []:
            src = store.get(cid)
            add(f"- `{cid}` — {src.get('status')} at {src.get('severity', 'unassigned')}: "
                f"{src.get('hypothesis', '')[:160]}")
        add("- Links are reported at their own verified severity. The chain severity is not claimed.")
        add("")

    add("## Unconfirmed / theoretical catalogue")
    add("")
    add(f"**{NOT_FINDING}.** These items are separated from confirmed findings and carry no severity.")
    add("")
    if not theoretical:
        add("None.")
    else:
        add("| Claim | Confidence | Component | Why it could not be confirmed |")
        add("|---|---|---|---|")
        for claim in theoretical:
            add(f"| `{claim['id']}` | {claim.get('confidence')} | `{_cell(claim.get('target_component'))}` | "
                f"{_cell(claim.get('catalog_reason') or claim.get('rejection_reason') or '')} |")
    add("")

    add("## Rejected hypotheses (mandatory)")
    add("")
    add("Every rejected hypothesis is retained, including what was theorized, how it was tested, and "
        "why it failed. A kill is a deliverable.")
    add("")
    rejected_rows = rejected_file.get("rejected") or []
    if not rejected_rows:
        add("None rejected in this engagement.")
    else:
        add("| Claim | Hypothesis | What was tested | Why it failed |")
        add("|---|---|---|---|")
        for row in rejected_rows:
            add(f"| `{row.get('id')}` | {_cell((row.get('hypothesis') or '')[:180])} | "
                f"{_cell(row.get('what_was_tested'))} | {_cell(row.get('why_failed'))} |")
    add("")

    add("## Unclear / manual review")
    add("")
    if not unclear:
        add("None.")
    else:
        for claim in unclear:
            tri = _last_triage(store, claim["id"])
            add(f"- `{claim['id']}` — {claim['status']}: {tri.get('reason') or claim.get('rejection_reason') or 'flagged'}")
    add("")

    add("## Systemic patterns")
    add("")
    add(f"**{NOT_FINDING}.** Patterns are observations over confirmed/rejected claims; they carry no "
        "severity and cannot be promoted into a finding.")
    add("")
    pattern_list = patterns_data.get("patterns") or []
    if not pattern_list:
        add("None.")
    for pattern in pattern_list:
        add(f"### {pattern.get('title')} ({pattern.get('status')})")
        add("")
        add(pattern.get("statement", ""))
        add("")
        add(f"- Support: {', '.join(pattern.get('support_claims') or [])}")
        add(f"- Confidence: {pattern.get('confidence')}")
        add(f"- Implication: {pattern.get('implication')}")
        add(f"- Limitations: {pattern.get('limitations')}")
        add("")

    add("## Guardrail-bypass hypotheses")
    add("")
    add(f"**{NOT_FINDING} unless a row is also listed as confirmed above.**")
    add("")
    generated = guardrails_data.get("generated") or []
    if not guardrails_data.get("enabled"):
        add("Disabled at this verbosity.")
    elif not generated:
        add("No controls detected or no hypotheses generated.")
    else:
        add("| Control | Bypass class | Claim | Status |")
        add("|---|---|---|---|")
        for row in generated:
            try:
                status = store.get(row["claim_id"])["status"]
            except Exception:  # noqa: BLE001
                status = row.get("status", "unknown")
            add(f"| `{row.get('control_id')}` | {row.get('bypass_class')} | `{row.get('claim_id')}` | {status} |")
    if guardrails_data.get("uncovered"):
        add("")
        add("Uncovered controls: " + "; ".join(
            f"{u.get('control_id')} ({u.get('reason')})" for u in guardrails_data["uncovered"]))
    add("")

    add("## Adjustments and mid-engagement learning")
    add("")
    agents = adjustment_data.get("agents") or {}
    if not agents:
        add("No adjustment records.")
    else:
        add("| Agent | Records | Accepted | Rejected | Credibility marks |")
        add("|---|---|---|---|---|")
        for agent, info in sorted(agents.items()):
            add(f"| `{agent}` | {info.get('proposed')} | {info.get('accepted')} | "
                f"{info.get('rejected')} | {info.get('credibility_marks')} |")
        add("")
        add("An adjustment is accepted only if its pattern follows from its source claims and later "
            "claims show it was applied. A rejected adjustment is a credibility mark, not a finding.")
    add("")

    add("## Item coverage (property tree)")
    add("")
    from . import coverage as coverage_ledger
    from . import properties as properties_tree
    statement = properties_tree.read_statement(root)
    if not statement:
        add("No security property was written for this engagement. The report cannot state what "
            "the work was audited against.")
    else:
        add(f"- Property: {statement}")
        ledger = coverage_ledger.summary(root)
        add(f"- Statement SHA-256: `{properties_tree.statement_digest(root)}`")
        add(f"- Items audited: {ledger['audited']}/{ledger['total']} "
            f"({round(ledger['ratio'] * 100, 1)}%); open {ledger['open']}")
        for list_name, row in sorted(ledger["by_list"].items()):
            add(f"- {list_name.replace('_', ' ').title()}: {row['audited']}/{row['total']} audited, "
                f"{row['deferred']} deferred, {row['skipped']} skipped, {row['open']} open")
        current = coverage_ledger.state(root)
        deferred = [(item_id, row) for item_id, row in current.items()
                    if row.get("verdict") == "deferred"]
        if deferred:
            add("")
            add("Deferred items (attempted, not covered — they remain open):")
            for item_id, row in deferred[:20]:
                add(f"- `{item_id}`: {row.get('reason') or 'no reason recorded'}")
        if ledger["open"]:
            add("")
            add(f"**{ledger['open']} item(s) have no audited verdict.** An open item is not a clean "
                "result; nobody recorded reading it.")
    add("")

    add("## Target coverage")
    add("")
    manifest = read_json(root / "target_manifest.json", None)
    if not manifest:
        add("No target manifest for this engagement (metadata.target_root is unset).")
    else:
        from .surface import module_coverage, reviewed_paths
        refs = [ev.get("ref") for claim in claims for ev in (claim.get("evidence") or [])
                if isinstance(ev, dict)]
        reviewed = reviewed_paths(root)
        cov = module_coverage(manifest, refs, reviewed)
        counts = manifest.get("counts") or {}
        add(f"- Target: `{manifest.get('root')}`; {counts.get('files', 0)} files indexed "
            f"({counts.get('source_files', 0)} source)")
        add(f"- Cited by claim evidence: {cov['cited_files']}; explicitly reviewed: "
            f"{cov['reviewed_files']}; touched: {cov['touched_files']}/{counts.get('files', 0)} files")
        if cov["modules"]:
            add("- Per module (cited/reviewed/total): " + ", ".join(
                f"{name} {row['cited']}/{row['reviewed']}/{row['files']}"
                for name, row in cov["modules"].items()))
        add("")
        add("Coverage counts evidence citations and files recorded in the review ledger. "
            "Everything else is not clean - it means nobody recorded looking at it.")
    add("")

    add("## Knowledge coverage")
    add("")
    kb = getattr(store, "knowledge", None)
    if kb is None:
        add("No knowledge corpus loaded for this engagement.")
    else:
        plan = orch.knowledge_plan_now()
        coverage = kb.coverage(store, plan)
        write_json(root / "knowledge_coverage.json", coverage)
        items, vectors = coverage["items"], coverage["vectors"]
        add(f"- Corpus SHA-256: `{coverage['corpus_sha256']}` "
            f"({kb.counts()['checklist_items']} checklist items, {kb.counts()['vectors']} vectors available)")
        add(f"- Selected plan: {items['planned']} checklist items, {vectors['planned']} vectors across "
            f"{len(plan.get('roles') or {})} roles")
        add(f"- Resolved: {coverage['total_resolved']}/{coverage['total_planned']} "
            f"(a claim cited the item and the store reached a verdict on it)")
        for label, summary in (("Checklist items", items), ("Vectors", vectors)):
            counts = summary["counts"]
            add(f"- {label}: " + ", ".join(f"{k} {v}" for k, v in counts.items() if v))
        untested = (items["untested"] + [f"V{v}" for v in vectors["untested"]])[:25]
        if untested:
            add(f"- Untested (no claim cited these): {', '.join(untested)}"
                + (" …" if len(items['untested']) + len(vectors['untested']) > 25 else ""))
        add("")
        add("Coverage counts only the selected plan. `tested` means a claim cited the item and was "
            "rejected; it is not proof the control is absent everywhere. `untested` is not a clean "
            "result — it means nobody looked.")
    add("")

    add("## Process telemetry")
    add("")
    add(f"- Pairing assignments: {pairing_report.get('assignments')}; most repeated pair: "
        f"{pairing_report.get('most_repeated_pair')}; single-challenger dominance: "
        f"{pairing_report.get('single_challenger_dominance', 0):.2f}")
    add(f"- Sandbox backend: `{orch.sandbox.backend}`; dry run: {orch.dry_run}")
    budget = orch.budget.snapshot()
    add(f"- Budget used: wall {budget['used'].get('wall_seconds', 0):.2f}s, "
        f"API {budget['used'].get('api_calls', 0):.0f}, sandbox {budget['used'].get('sandbox_seconds', 0):.2f}s")
    add(f"- Sandbox runs: {len(read_jsonl(root / 'sandbox_runs.jsonl'))}")
    from .graph import write_graph
    graph = write_graph(store)
    add(f"- Engagement graph: {graph['counts']['nodes']} nodes, {graph['counts']['edges']} edges "
        f"(`engagement_graph.json`; a relation is not a confirmation)")
    add("")

    add("## Integrity")
    add("")
    for name in ("claims.jsonl", "challenges.jsonl", "triage.jsonl", "pairing.jsonl",
                 "sandbox_runs.jsonl", "adjustments.jsonl", "chain_interactions.jsonl"):
        path = root / name
        digest = sha256_file(path) if path.exists() else "absent"
        add(f"- `{name}`: `{digest}`")
    add(f"- Roles digest: `{orch.roles.digest()}`")
    add(f"- Scope digest: `{orch.guard.digest}`")
    if getattr(store, "knowledge", None) is not None:
        add(f"- Knowledge corpus digest: `{store.knowledge.digest}`")
    add("")

    text = "\n".join(lines) + "\n"
    (root / "report.md").write_text(text, encoding="utf-8")
    write_report_meta = {
        "engagement_id": orch.engagement_id, "at": utc_now(),
        "confirmed_findings": [c["id"] for c in confirmed_findings],
        "confirmed_chains": [c["id"] for c in chains_confirmed],
        "static_findings": [c["id"] for c in static_findings],
        "theoretical": [c["id"] for c in theoretical],
        "rejected": [c["id"] for c in rejected],
        "partial_chains": [c["id"] for c in partial],
        "dry_run": orch.dry_run,
    }
    (root / "report_meta.json").write_text(json.dumps(write_report_meta, indent=2) + "\n", encoding="utf-8")
    return write_report_meta
