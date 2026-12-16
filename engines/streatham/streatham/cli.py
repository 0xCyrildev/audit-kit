"""Streatham command line.

Every command is a thin, typed wrapper over the same objects the orchestrator uses. There is no
second implementation of a gate in this file: scope, state transitions, rotation, triage and budgets
all live in their modules, and the CLI only supplies arguments and prints JSON.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .errors import StreathamError
from .orchestrator import Orchestrator
from .executor import AGENTS as AGENT_CLIS
from .parsers import TOOLS as PARSER_TOOLS
from .scope import compute_scope_digest
from .util import ensure_dir, read_json, utc_now, write_json

DEFAULT_HOME = Path(os.environ.get("STREATHAM_HOME") or (Path.home() / "streatham"))


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, sort_keys=True, default=str))


def _orchestrator(args, dry_run: bool | None = None) -> Orchestrator:
    path = Path(args.engagement).expanduser()
    data = read_json(path)
    if not isinstance(data, dict):
        raise StreathamError(f"{path}: engagement must be a JSON object")
    dry = args.dry_run if dry_run is None else dry_run
    state = Path(args.state).expanduser() if getattr(args, "state", None) else None
    return Orchestrator(
        data, home=Path(args.home).expanduser(), dry_run=dry, state_root=state,
    )


def _context() -> str | None:
    """The dispatch context this command runs in, if any (set by the executor)."""
    value = os.environ.get("STREATHAM_CONTEXT")
    return value.strip()[:128] if value and value.strip() else None


def _claim_file(path) -> dict:
    data = read_json(Path(path).expanduser())
    if not isinstance(data, dict):
        raise StreathamError("claim file must contain one JSON object")
    return data


# ---------------------------------------------------------------------------- commands

def cmd_init(args) -> int:
    root = Path(args.directory).expanduser()
    ensure_dir(root)
    target = root / "engagement.json"
    if target.exists() and not args.force:
        raise StreathamError(f"{target} already exists; pass --force to replace it")
    template = {
        "id": args.id,
        "program": args.program,
        "target": args.target,
        "authorization": {
            "authorized": True,
            "reference": "REPLACE: program policy / engagement letter reference",
            "signed_by": "REPLACE: human who authorized this engagement",
            "signed_at": utc_now(),
            "scope_sha256": "REPLACE: run `streatham sign-scope` and paste the digest",
            "synthetic": False,
        },
        "scope": {
            "assets": [
                {
                    "id": "app",
                    "kind": "web2",
                    "mode": "container",
                    "hosts": [],
                    "in_scope": True,
                    "description": "REPLACE: the disposable local instance, fork or container",
                    "allowed_purposes": ["poc", "build", "fuzz", "formal", "setup"],
                }
            ],
            "out_of_scope": [],
            "live_interaction": "none",
            "roe": {"passive_recon_allowed": False},
        },
        "verbosity": {"level": "auto"},
        "risk_profile": {},
        "budget": {
            "engagement": {"wall_seconds": 3600, "api_calls": 500, "sandbox_seconds": 1800},
            "per_agent": {
                "default": {"wall_seconds": 600, "api_calls": 100, "sandbox_seconds": 300}
            },
        },
        "sandbox": {
            "backend": "docker",
            "default_image": "python:3.12-slim",
            "allow_weaker_isolation": False,
            "limits": {"timeout_s": 120, "memory_mb": 1024, "cpus": 1.0, "pids": 128},
        },
        "dry_run": False,
    }
    write_json(target, template)
    print(f"wrote {target}")
    print("next: edit it, then run `streatham sign-scope --engagement "
          f"{target}` and paste the digest into authorization.scope_sha256")
    return 0


def cmd_sign_scope(args) -> int:
    path = Path(args.engagement).expanduser()
    data = read_json(path)
    if not isinstance(data, dict):
        raise StreathamError(f"{path}: engagement must be a JSON object")
    scope = data.get("scope")
    if not isinstance(scope, dict) or not scope.get("assets"):
        raise StreathamError(f"{path}: engagement.scope.assets is required")
    digest = compute_scope_digest(scope)
    print(digest)
    auth = data.get("authorization") or {}
    if auth.get("scope_sha256") != digest:
        print("authorization.scope_sha256 does not match yet", file=sys.stderr)
    return 0


def cmd_validate(args) -> int:
    orch = _orchestrator(args)
    result = {
        "engagement_id": orch.engagement_id,
        "scope_sha256": orch.guard.digest,
        "roles_digest": orch.roles.digest(),
        "verbosity": orch.verbosity.to_dict(),
        "agents": orch.agents,
        "budget": orch.data.get("budget"),
        "sandbox": orch.sandbox.snapshot(),
        "status": "valid",
    }
    _print(result)
    return 0


def cmd_preflight(args) -> int:
    orch = _orchestrator(args)
    result = orch.preflight()
    _print(result)
    return 0 if result["ok"] else 1


def cmd_dryrun(args) -> int:
    from .dryrun import run_scenario

    scenario = Path(args.scenario).expanduser()
    out_arg = getattr(args, "out", None)
    out = Path(out_arg).expanduser() if out_arg else None
    result = run_scenario(scenario, home=Path(args.home).expanduser(), out=out)
    _print(result)
    return 0


def cmd_run(args) -> int:
    if not args.scenario:
        raise StreathamError(
            "an automated pass needs a driver; use `streatham dryrun --scenario ...` or drive the "
            "manual commands (brief, submit, challenge, respond, triage)"
        )
    return cmd_dryrun(args)


def cmd_status(args) -> int:
    orch = _orchestrator(args)
    verification = orch.store.verify()
    result = {
        "engagement_id": orch.engagement_id,
        "dry_run": orch.dry_run,
        "stats": orch.store.stats(),
        "verification": verification,
        "budget": orch.budget.snapshot(),
        "status": "ok",
    }
    _print(result)
    return 0


def cmd_report(args) -> int:
    from .report import write_report

    orch = _orchestrator(args)
    meta = write_report(orch)
    _print({"report": str(orch.root / "report.md"), **meta})
    return 0


def cmd_brief(args) -> int:
    orch = _orchestrator(args)
    if orch.preflight_result is None:
        orch.preflight()
    brief = orch.brief(args.role, int(args.pass_no))
    _print(brief)
    return 0


def cmd_submit(args) -> int:
    orch = _orchestrator(args)
    claim = _claim_file(args.file)
    manifest = read_json(Path(args.manifest).expanduser()) if args.manifest else None
    role = orch.roles.get(args.role)
    stored = orch.store.submit(claim, role=role, manifest=manifest,
                               context=_context())
    if stored.get("status") == "rejected":
        _print({"claim": stored, "rejected": True,
                "reason": stored.get("rejection_reason")})
        return 2
    _print(stored)
    return 0


def cmd_attach_poc(args) -> int:
    orch = _orchestrator(args)
    manifest = read_json(Path(args.manifest).expanduser())
    if not isinstance(manifest, dict):
        raise StreathamError("manifest must be a JSON object")
    _print(orch.store.attach_poc(args.claim, actor=args.actor, manifest=manifest))
    return 0


def cmd_challenge(args) -> int:
    orch = _orchestrator(args)
    if args.assign:
        claim = orch.store.verified_claim(args.claim)
        challenger = orch.pairing.assign(claim, round_no=int(args.round))["challenger"]
    else:
        challenger = args.challenger
    if not challenger:
        raise StreathamError("pass --challenger or --assign")
    record = orch.store.add_challenge(
        args.claim, challenger=challenger, attack_type=args.attack_type,
        argument=args.argument, basis=args.basis,
        max_rounds=orch.verbosity.max_challenge_rounds,
    )
    _print(record)
    return 0


def cmd_respond(args) -> int:
    orch = _orchestrator(args)
    record = orch.store.respond(
        args.challenge, responder=args.responder, outcome=args.outcome,
        argument=args.argument,
    )
    _print(record)
    return 0


def cmd_triage(args) -> int:
    orch = _orchestrator(args)
    spec = read_json(Path(args.spec).expanduser())
    if not isinstance(spec, dict):
        raise StreathamError("triage spec must be one JSON object")
    manifest = read_json(Path(args.manifest).expanduser()) if args.manifest else None
    result = orch.triager.triage(
        args.claim, manifest=manifest, manifest_path=args.manifest,
        severity=spec.get("severity"), justification=spec.get("justification"),
        trigger_preconditions=spec.get("trigger_preconditions"),
        exploit_path=spec.get("exploit_path"), root_cause=spec.get("root_cause"),
        root_cause_fix=spec.get("root_cause_fix"), impact=spec.get("impact"),
        similarity_review=spec.get("similarity_review"),
        tested_by=spec.get("tested_by"),
    )
    _print(result)
    return 0


def cmd_static_triage(args) -> int:
    orch = _orchestrator(args)
    spec = read_json(Path(args.spec).expanduser())
    if not isinstance(spec, dict):
        raise StreathamError("static triage spec must be one JSON object")
    result = orch.triager.static_triage(
        args.claim,
        severity=spec.get("severity"),
        justification=spec.get("justification"),
        static_argument=spec.get("static_argument"),
        reviewed_refs=spec.get("reviewed_refs"),
        falsification=spec.get("falsification"),
        trigger_preconditions=spec.get("trigger_preconditions"),
        exploit_path=spec.get("exploit_path"),
        root_cause=spec.get("root_cause"),
        root_cause_fix=spec.get("root_cause_fix"),
        impact=spec.get("impact"),
        reviewer_context=_context(),
        boundary=spec.get("boundary"),
    )
    _print(result)
    return 0


def cmd_theoretical(args) -> int:
    orch = _orchestrator(args)
    result = orch.triager.catalogue_theoretical(
        args.claim, confidence=float(args.confidence), reason=args.reason,
    )
    _print(result)
    return 0


def cmd_correlate(args) -> int:
    orch = _orchestrator(args)
    _print(orch.correlation.correlate())
    return 0


def cmd_guardrails(args) -> int:
    orch = _orchestrator(args)
    _print(orch.guardrails.generate())
    return 0


def cmd_patterns(args) -> int:
    orch = _orchestrator(args)
    _print(orch.patterns.build())
    return 0


def cmd_chain(args) -> int:
    orch = _orchestrator(args)
    if args.chain_command == "interact":
        _print(orch.chains.interact(args.claim, from_agent=args.from_agent,
                                    question=args.question))
    elif args.chain_command == "answer":
        _print(orch.chains.answer(args.interaction, responder=args.responder,
                                  verdict=args.verdict, answer=args.answer,
                                  basis=args.basis))
    elif args.chain_command == "propose":
        spec = read_json(Path(args.file).expanduser())
        _print(orch.chains.propose(
            proposer=spec["proposer"], links=spec["links"],
            contributions=spec["contributions"], hypothesis=spec["hypothesis"],
            proposed_severity=spec["proposed_severity"],
            interaction_ids=spec["interaction_ids"], boundary=spec.get("boundary"),
            evidence=spec.get("evidence"), self_doubt=spec.get("self_doubt"),
            technique=spec.get("technique", "chain-composition"),
        ))
    elif args.chain_command == "project":
        _print(orch.chains.project())
    else:
        raise StreathamError("unknown chain command")
    return 0


def cmd_adjust(args) -> int:
    orch = _orchestrator(args)
    spec = read_json(Path(args.file).expanduser())
    _print(orch.adjustments.propose(
        agent_id=spec["agent_id"], trigger_type=spec["trigger_type"],
        source_claim_ids=spec["source_claim_ids"], pattern_observed=spec["pattern_observed"],
        change=spec["change"], applies_from_pass=int(spec.get("applies_from_pass", 1)),
        assumptions_changed=spec.get("assumptions_changed"),
    ))
    return 0


def cmd_adjust_review(args) -> int:
    orch = _orchestrator(args)
    _print(orch.adjustments.review_all("triager"))
    return 0


def cmd_signals(args) -> int:
    orch = _orchestrator(args)
    _print(orch.signals(args.role))
    return 0


def cmd_integrity(args) -> int:
    from .integrity import assess

    orch = _orchestrator(args)
    result = assess(orch)
    _print(result)
    return 0 if result["ok"] else 1


def cmd_verify_refs(args) -> int:
    orch = _orchestrator(args)
    _print(orch.store.check_evidence_refs())
    return 0


def cmd_dispatch(args) -> int:
    from .executor import dispatch

    orch = _orchestrator(args)
    result = dispatch(orch, role=args.role, pass_no=args.pass_no, agent=args.agent,
                      run=args.run, submit=args.submit, timeout=args.timeout,
                      task=args.task, claim_id=args.claim, challenge_id=args.challenge)
    if not args.run and args.task == "respond":
        print(result["prompt"], end="")
        _print({k: v for k, v in result.items() if k != "prompt"})
        return 0
    _print(result)
    return 0


def cmd_review(args) -> int:
    from .surface import record_review

    orch = _orchestrator(args)
    orch.roles.get(args.role)  # unknown roles are a configuration error
    manifest = read_json(orch.root / "target_manifest.json", None)
    record = record_review(
        orch.root, role=args.role, paths=args.path, note=args.note,
        target_root=orch.target_root,
        manifest=manifest if isinstance(manifest, dict) else None,
    )
    _print(record)
    return 0


def cmd_surface(args) -> int:
    from .surface import build_manifest, merge

    manifest = build_manifest(Path(args.target).expanduser())
    for parsed_path in args.merge or []:
        parsed = read_json(Path(parsed_path).expanduser())
        merge(manifest, parsed if isinstance(parsed, dict) else {})
    if args.diff:
        from .surface import diff_manifests
        _print(diff_manifests(read_json(Path(args.diff).expanduser()), manifest))
        return 0
    if args.out:
        write_json(Path(args.out).expanduser(), manifest)
        _print({"out": args.out, **manifest["counts"]})
    else:
        _print(manifest)
    return 0


def cmd_graph(args) -> int:
    orch = _orchestrator(args)
    from .graph import build_graph, graph_json, to_dot
    graph = build_graph(orch.store)
    if args.format == "dot":
        print(to_dot(graph), end="")
    else:
        print(graph_json(graph))
    return 0


def cmd_confirm_plan(args) -> int:
    from .confirmers import plan

    orch = _orchestrator(args)
    claim = orch.store.get(args.claim)
    _print(plan(claim, target=args.target))


def cmd_dashboard(args) -> int:
    from .dashboard.server import main as dashboard_main

    orch = _orchestrator(args)
    argv = ["--port", str(args.port)]
    if args.feed:
        argv += ["--feed", args.feed]
    if args.verbose:
        argv.append("--verbose")
    return dashboard_main(argv, store=orch.store)


def cmd_cve(args) -> int:
    from .cveintel import build

    argv = ["--graph", args.graph]
    if args.online:
        argv.append("--online")
    if args.api_key:
        argv += ["--api-key", args.api_key]
    if args.min_cvss is not None:
        argv += ["--min-cvss", str(args.min_cvss)]
    if args.write:
        argv.append("--write")
    return build.main(argv)


def cmd_codegraph(args) -> int:
    from .codegraph import analyze

    result = analyze(src=args.src, rust_scan=args.rust_scan)
    if args.out:
        write_json(Path(args.out).expanduser(), result)
        kinds: dict = {}
        for node in result["nodes"]:
            kinds[node["type"]] = kinds.get(node["type"], 0) + 1
        _print({"out": args.out, "nodes": len(result["nodes"]), "edges": len(result["edges"]),
                "by_type": kinds})
    else:
        _print(result)
    return 0


def cmd_parse(args) -> int:
    from .parsers import TOOLS, parse

    path = Path(args.file).expanduser()
    if not path.is_file():
        raise StreathamError(f"no such file: {path}")
    result = parse(args.tool, path)
    result = {"tool": args.tool, "source": str(path), **result}
    _print(result)
    return 0


def cmd_next(args) -> int:
    orch = _orchestrator(args)
    from .planner import next_actions
    _print(next_actions(orch, limit=args.limit))
    return 0


def cmd_knowledge(args) -> int:
    orch = _orchestrator(args)
    kb = orch.knowledge
    if kb is None:
        _print({"loaded": False, "note": f"no corpus at {orch.home / 'knowledge' / 'auditor'}"})
        return 0
    if args.knowledge_command == "counts":
        _print({"loaded": True, "corpus_sha256": kb.digest, **kb.counts()})
    elif args.knowledge_command == "search":
        _print(kb.search(args.query, kind=args.kind, limit=args.limit))
    elif args.knowledge_command == "brief":
        role = orch.roles.require(args.role)
        _print(kb.knowledge_for_role(role, args.items, args.vectors,
                                    include_intrusive_tools=args.intrusive))
    elif args.knowledge_command == "coverage":
        plan = orch.knowledge_plan_now()
        _print(kb.coverage(orch.store, plan))
    return 0


def cmd_property(args) -> int:
    orch = _orchestrator(args)
    from . import coverage as C
    from . import properties as P

    sub = args.property_command
    if sub == "init":
        paragraph = args.statement or ""
        if args.file:
            paragraph = Path(args.file).expanduser().read_text(encoding="utf-8")
        if not paragraph and args.auto:
            from .campaign import auto_statement, ensure_surface
            ensure_surface(orch)
            paragraph = auto_statement(orch)
        if not paragraph:
            raise StreathamError("pass --statement, --file, or --auto")
        _print(P.write_statement(orch.root, paragraph, out_of_scope=args.out_of_scope,
                                 replace=args.replace))
    elif sub == "add":
        item = {"list": args.list, "text": args.text, "parent": args.parent,
                "path": args.path, "line": args.line, "symbol": args.symbol, "quote": args.quote,
                "doc": args.doc, "risk": args.risk, "attack_class": args.attack_class,
                "source": "manual"}
        _print(P.append(orch.root, item, target_root=orch.target_root))
    elif sub == "list":
        _print(P.load(orch.root))
    elif sub == "render":
        print(P.render(P.load(orch.root), C.state(orch.root), P.read_statement(orch.root)),
              end="")
    elif sub == "digest":
        _print({"sha256": P.statement_digest(orch.root),
                "statement": P.read_statement(orch.root)})
    return 0


def cmd_enumerate(args) -> int:
    orch = _orchestrator(args)
    from . import enumerate as E
    from .campaign import ensure_surface
    manifest = ensure_surface(orch)
    _print(E.run(orch.root, args.list, kb=orch.knowledge,
                 assets=[a.to_dict() for a in orch.guard.assets],
                 languages=orch.target_languages(), manifest=manifest,
                 target_root=orch.target_root, statement=_statement(orch.root),
                 max_files=args.max_files))
    return 0


def cmd_coverage(args) -> int:
    orch = _orchestrator(args)
    from . import coverage as C
    if args.verify:
        _print(C.verify(orch.root, target_root=orch.target_root))
    elif args.ledger:
        print(C.render_ledger(orch.root), end="")
    elif args.batch:
        rows = C.batch(orch.root, limit=args.limit, list_name=args.list)
        _print(C.batch_preview(orch.root, rows))
    else:
        _print(C.summary(orch.root))
    return 0


def cmd_dispatch_batch(args) -> int:
    orch = _orchestrator(args)
    from . import coverage as C
    from . import properties as P
    from .executor import dispatch_batch

    if args.item:
        rows = []
        known = {item["id"]: item for item in P.load(orch.root)}
        for item_id in args.item:
            if item_id not in known:
                raise StreathamError(f"unknown item: {item_id}")
            rows.append(known[item_id])
    else:
        rows = C.batch(orch.root, limit=args.limit, list_name=args.list)
    if not rows:
        _print({"dispatch": None, "note": "the coverage ledger has no open items"})
        return 0
    context = rows[0].get("path") or rows[0].get("parent") or rows[0].get("doc") or rows[0]["list"]
    why = args.why or (
        f"{rows[0]['list']} item {rows[0]['id']} is the highest-risk open item "
        f"(risk {rows[0].get('risk', 3)}); this batch shares the working context {context!r}."
    )
    record = dispatch_batch(orch, args.role, args.agent, rows, why, run=args.run,
                            timeout=args.timeout, submit=not args.no_submit)
    if not args.run:
        print(record["prompt"], end="")
        _print({"dispatch": record["dispatch"]["id"], "command": record["command"],
                "note": record["note"]})
    else:
        _print({k: v for k, v in record.items() if k not in {"prompt"}})
    return 0


def cmd_hunt(args) -> int:
    orch = _orchestrator(args)
    from .campaign import run as run_campaign
    _print(run_campaign(orch, args.role, args.agent, max_dispatches=args.max_dispatches,
                        run=args.run, submit=not args.no_submit, timeout=args.timeout,
                        auto=args.auto_property,
                        max_consecutive_deferrals=args.max_deferrals))
    return 0


def cmd_escalate(args) -> int:
    orch = _orchestrator(args)
    from . import escalate

    if args.plan:
        _print(escalate.plan(orch, limit=args.limit))
    else:
        _print(escalate.run(orch, args.agent, limit=args.limit, run=args.run,
                            respond=not args.no_respond, timeout=args.timeout))
    return 0


def cmd_blindspots(args) -> int:
    orch = _orchestrator(args)
    from . import blindspot
    from . import properties as P
    if args.apply:
        proposals = blindspot.propose(orch)
        _print(P.append_many(orch.root, proposals, target_root=orch.target_root))
        return 0
    _print(blindspot.report(orch, Path(args.out).expanduser() if args.out else None))
    return 0


def cmd_sweep(args) -> int:
    orch = _orchestrator(args)
    from .variants import run as run_sweep
    _print(run_sweep(orch, args.pattern, claim_id=args.claim, name=args.name,
                     apply=args.apply))
    return 0


def _statement(root) -> str:
    from . import properties as P
    return P.read_statement(root)


# ---------------------------------------------------------------------------- parser

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="streatham", description=__doc__)
    parser.add_argument("--version", action="version", version=f"streatham {__version__}")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--engagement", required=True, help="path to engagement.json")
    common.add_argument("--home", default=str(DEFAULT_HOME), help="Streatham home (roles/, engagements/)")
    common.add_argument("--state", default=None, help="override the engagement state directory")
    common.add_argument("--dry-run", action="store_true", default=False,
                        help="mark this as a synthetic dry run")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="write an engagement template")
    p.add_argument("directory")
    p.add_argument("--id", default="engagement-1")
    p.add_argument("--program", default="private")
    p.add_argument("--target", default="")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("sign-scope", parents=[common], help="print the scope digest to sign")
    p.set_defaults(func=cmd_sign_scope)

    p = sub.add_parser("validate", parents=[common], help="load and validate configuration")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("preflight", parents=[common], help="run the fixed preflight")
    p.set_defaults(func=cmd_preflight)

    p = sub.add_parser("dryrun", help="run a whole synthetic scenario with no execution")
    p.add_argument("--scenario", required=True)
    p.add_argument("--home", default=str(DEFAULT_HOME))
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_dryrun, dry_run=True)

    p = sub.add_parser("run", parents=[common], help="run a scenario (dry-run driver only for now)")
    p.add_argument("--scenario", default=None)
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("status", parents=[common], help="show and verify store state")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("report", parents=[common], help="render report.md from the store")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("brief", parents=[common], help="emit a role brief for a pass")
    p.add_argument("--role", required=True)
    p.add_argument("--pass", dest="pass_no", default="1")
    p.set_defaults(func=cmd_brief)

    p = sub.add_parser("submit", parents=[common], help="submit one claim for a role")
    p.add_argument("--role", required=True)
    p.add_argument("--file", required=True)
    p.add_argument("--manifest", default=None,
                   help="PoC manifest to freeze with the claim (hash recorded before challenge)")
    p.set_defaults(func=cmd_submit)

    p = sub.add_parser("attach-poc", parents=[common],
                       help="freeze a PoC manifest on an unverified claim before challenge")
    p.add_argument("--claim", required=True)
    p.add_argument("--actor", required=True, help="the claim's produced_by role")
    p.add_argument("--manifest", required=True)
    p.set_defaults(func=cmd_attach_poc)

    p = sub.add_parser("challenge", parents=[common], help="file an adversarial challenge")
    p.add_argument("--claim", required=True)
    p.add_argument("--challenger", default=None)
    p.add_argument("--assign", action="store_true", help="let rotation pick the challenger")
    p.add_argument("--round", default="1")
    p.add_argument("--attack-type", default="wrong_precondition")
    p.add_argument("--argument", required=True)
    p.add_argument("--basis", required=True)
    p.set_defaults(func=cmd_challenge)

    p = sub.add_parser("respond", parents=[common], help="answer an open challenge")
    p.add_argument("--challenge", required=True)
    p.add_argument("--responder", required=True)
    p.add_argument("--outcome", required=True, choices=["rebut", "concede"])
    p.add_argument("--argument", required=True)
    p.set_defaults(func=cmd_respond)

    p = sub.add_parser("triage", parents=[common], help="rerun a PoC and issue a verdict")
    p.add_argument("--claim", required=True)
    p.add_argument("--spec", required=True, help="JSON with severity/justification/impact/...")
    p.add_argument("--manifest", default=None)
    p.set_defaults(func=cmd_triage)

    p = sub.add_parser("static-triage", parents=[common],
                       help="confirm by source proof, without executing the target")
    p.add_argument("--claim", required=True)
    p.add_argument("--spec", required=True, help="JSON with severity/argument/refs/falsification/...")
    p.set_defaults(func=cmd_static_triage)

    p = sub.add_parser("theoretical", parents=[common], help="catalogue a theoretical claim")
    p.add_argument("--claim", required=True)
    p.add_argument("--confidence", default="0.4")
    p.add_argument("--reason", required=True)
    p.set_defaults(func=cmd_theoretical)

    p = sub.add_parser("correlate", parents=[common], help="propose compound claims")
    p.set_defaults(func=cmd_correlate)

    p = sub.add_parser("guardrails", parents=[common], help="generate control-bypass hypotheses")
    p.set_defaults(func=cmd_guardrails)

    p = sub.add_parser("patterns", parents=[common], help="synthesise systemic patterns")
    p.set_defaults(func=cmd_patterns)

    p = sub.add_parser("signals", parents=[common], help="show an agent's learning signals")
    p.add_argument("--role", required=True)
    p.set_defaults(func=cmd_signals)

    p = sub.add_parser("next", parents=[common], help="plan the next required action from store state")
    p.add_argument("--limit", type=int, default=50)
    p.set_defaults(func=cmd_next)

    p = sub.add_parser("confirm-plan", parents=[common],
                       help="describe a sandboxed confirmation strategy (executes nothing)")
    p.add_argument("--claim", required=True)
    p.add_argument("--target", default=None)
    p.set_defaults(func=cmd_confirm_plan)

    p = sub.add_parser("dashboard", parents=[common],
                       help="serve the engagement graph viewer on 127.0.0.1")
    p.add_argument("--port", type=int, default=8787)
    p.add_argument("--feed", default=None, help="JSONL feed file (default: passes.jsonl)")
    p.add_argument("--verbose", action="store_true")
    p.set_defaults(func=cmd_dashboard)

    p = sub.add_parser("cve", help="enrich a graph document's services with CVE intelligence")
    p.add_argument("--graph", required=True)
    p.add_argument("--online", action="store_true", help="query NVD/EPSS/KEV/OSV (default: offline)")
    p.add_argument("--api-key", default=None)
    p.add_argument("--min-cvss", type=float, default=None)
    p.add_argument("--write", action="store_true")
    p.set_defaults(func=cmd_cve)

    p = sub.add_parser("codegraph", help="static call graph, sinks and taint paths")
    p.add_argument("--src", default=None, help="Python source tree to analyse")
    p.add_argument("--rust-scan", default=None, help="Rust audit-scan JSON to ingest")
    p.add_argument("--out", default=None, help="write the document here instead of stdout")
    p.set_defaults(func=cmd_codegraph)

    p = sub.add_parser("parse", help="parse one security tool's output file into nodes/edges")
    p.add_argument("--tool", required=True, choices=PARSER_TOOLS)
    p.add_argument("--file", required=True)
    p.set_defaults(func=cmd_parse)

    p = sub.add_parser("integrity", parents=[common],
                       help="assess the whole engagement for internal consistency")
    p.set_defaults(func=cmd_integrity)

    p = sub.add_parser("verify-refs", parents=[common],
                       help="re-check every stored evidence ref against the target root")
    p.set_defaults(func=cmd_verify_refs)

    p = sub.add_parser("dispatch", parents=[common],
                       help="hand a brief to an independent agent CLI (dry run by default)")
    p.add_argument("--role", required=True)
    p.add_argument("--pass", dest="pass_no", type=int, default=1)
    p.add_argument("--agent", required=True, choices=sorted(AGENT_CLIS))
    p.add_argument("--run", action="store_true", help="actually launch the agent")
    p.add_argument("--submit", action="store_true",
                   help="submit the returned claims through the normal store gates")
    p.add_argument("--timeout", type=int, default=900)
    p.add_argument("--task", choices=["analyze", "challenge", "respond"], default="analyze",
                   help="analyze the brief, attack a claim, or answer a challenge on it")
    p.add_argument("--claim", default=None, help="claim to attack (with --task challenge)")
    p.add_argument("--challenge", default=None,
                   help="challenge to answer (with --task respond)")
    p.set_defaults(func=cmd_dispatch)

    p = sub.add_parser("review", parents=[common],
                       help="record target files that were read and produced no claim")
    p.add_argument("--role", required=True)
    p.add_argument("--path", action="append", required=True,
                   help="file or directory prefix (repeatable)")
    p.add_argument("--note", required=True,
                   help="what was read and why it produced no claim (>=20 chars)")
    p.set_defaults(func=cmd_review)

    p = sub.add_parser("surface", help="inventory a target tree as graph-ready nodes")
    p.add_argument("--target", required=True)
    p.add_argument("--merge", action="append", default=[],
                   help="parsed tool output JSON to merge into the manifest")
    p.add_argument("--diff", default=None, help="print added/removed/changed against an old manifest")
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_surface)

    p = sub.add_parser("graph", parents=[common], help="project claims and relations as a graph")
    p.add_argument("--format", choices=["json", "dot"], default="json")
    p.set_defaults(func=cmd_graph)

    p = sub.add_parser("knowledge", parents=[common],
                       help="inspect the vendored knowledge corpus")
    knowledge = p.add_subparsers(dest="knowledge_command", required=True)
    knowledge.add_parser("counts")
    q = knowledge.add_parser("search")
    q.add_argument("--query", required=True)
    q.add_argument("--kind", default="all",
                   choices=["all", "checklist", "item", "vector", "tool", "reference"])
    q.add_argument("--limit", type=int, default=20)
    q = knowledge.add_parser("brief")
    q.add_argument("--role", required=True)
    q.add_argument("--items", type=int, default=12)
    q.add_argument("--vectors", type=int, default=6)
    q.add_argument("--intrusive", action="store_true",
                   help="include intrusive tools in the advisory catalog")
    knowledge.add_parser("coverage")
    p.set_defaults(func=cmd_knowledge)

    p = sub.add_parser("adjust", parents=[common], help="record a mid-engagement adjustment")
    p.add_argument("--file", required=True)
    p.set_defaults(func=cmd_adjust)

    p = sub.add_parser("adjust-review", parents=[common], help="triager review of adjustments")
    p.set_defaults(func=cmd_adjust_review)

    p = sub.add_parser("chain", parents=[common], help="chain interactions and proposals")
    chain = p.add_subparsers(dest="chain_command", required=True)
    q = chain.add_parser("interact")
    q.add_argument("--claim", required=True)
    q.add_argument("--from-agent", required=True)
    q.add_argument("--question", required=True)
    q = chain.add_parser("answer")
    q.add_argument("--interaction", required=True)
    q.add_argument("--responder", required=True)
    q.add_argument("--verdict", required=True, choices=["confirms", "denies", "qualifies"])
    q.add_argument("--answer", required=True)
    q.add_argument("--basis", required=True)
    q = chain.add_parser("propose")
    q.add_argument("--file", required=True)
    q = chain.add_parser("project")
    p.set_defaults(func=cmd_chain)

    p = sub.add_parser("property", parents=[common],
                       help="write and inspect the property tree (the scope boundary)")
    prop = p.add_subparsers(dest="property_command", required=True)
    q = prop.add_parser("init", help="write the security-property paragraph")
    q.add_argument("--statement", default=None)
    q.add_argument("--file", default=None)
    q.add_argument("--auto", action="store_true",
                   help="derive a paragraph from the signed assets (review it afterwards)")
    q.add_argument("--out-of-scope", action="append", default=[])
    q.add_argument("--replace", action="store_true")
    q.set_defaults(func=cmd_property)
    q = prop.add_parser("add", help="append one validated list item")
    q.add_argument("--list", required=True,
                   choices=["property", "failure_mode", "code_location", "spec_statement"])
    q.add_argument("--text", required=True)
    q.add_argument("--parent", default=None)
    q.add_argument("--path", default=None)
    q.add_argument("--line", default=None, type=int)
    q.add_argument("--symbol", default=None)
    q.add_argument("--quote", default=None)
    q.add_argument("--doc", default=None)
    q.add_argument("--risk", default=3, type=int)
    q.add_argument("--attack-class", dest="attack_class", default=None)
    q.set_defaults(func=cmd_property)
    q = prop.add_parser("list")
    q.set_defaults(func=cmd_property)
    q = prop.add_parser("render")
    q.set_defaults(func=cmd_property)
    q = prop.add_parser("digest")
    q.set_defaults(func=cmd_property)

    p = sub.add_parser("enumerate", parents=[common],
                       help="generate one lens from the corpus, the surface and the target docs")
    p.add_argument("--list", required=True,
                   choices=["property", "failure_mode", "code_location", "spec_statement"])
    p.add_argument("--max-files", dest="max_files", default=None, type=int)
    p.set_defaults(func=cmd_enumerate)

    p = sub.add_parser("coverage", parents=[common],
                       help="show, batch, or verify the per-item coverage ledger")
    p.add_argument("--ledger", action="store_true", help="print the markdown ledger")
    p.add_argument("--verify", action="store_true", help="audit the ledger itself")
    p.add_argument("--batch", action="store_true", help="print the next labeled batch")
    p.add_argument("--list", default=None)
    p.add_argument("--limit", default=3, type=int)
    p.set_defaults(func=cmd_coverage)

    p = sub.add_parser("dispatch-batch", parents=[common],
                       help="launch one labeled coverage batch and fold in its readback")
    p.add_argument("--role", required=True)
    p.add_argument("--agent", required=True, choices=sorted(AGENT_CLIS))
    p.add_argument("--item", action="append", default=None,
                   help="item id to audit (repeatable); default is the next planned batch")
    p.add_argument("--list", default=None)
    p.add_argument("--limit", default=3, type=int)
    p.add_argument("--why", default=None, help="one specific sentence on why this batch now")
    p.add_argument("--run", action="store_true", help="actually launch the agent")
    p.add_argument("--no-submit", dest="no_submit", action="store_true",
                   help="do not submit the findings the agent returns")
    p.add_argument("--timeout", default=900, type=int)
    p.set_defaults(func=cmd_dispatch_batch)

    p = sub.add_parser("escalate", parents=[common],
                       help="challenge unverified claims and have their authors answer (dry run)")
    p.add_argument("--agent", required=True, choices=sorted(AGENT_CLIS))
    p.add_argument("--limit", default=5, type=int, help="most claims to challenge in one run")
    p.add_argument("--run", action="store_true", help="actually launch the agents")
    p.add_argument("--no-respond", dest="no_respond", action="store_true",
                   help="challenge only; do not dispatch the authors' answers")
    p.add_argument("--plan", action="store_true", help="show what escalation would do")
    p.add_argument("--timeout", default=900, type=int)
    p.set_defaults(func=cmd_escalate)

    p = sub.add_parser("hunt", parents=[common],
                       help="run the campaign loop: enumerate, batch, dispatch, read back, tick")
    p.add_argument("--role", required=True)
    p.add_argument("--agent", required=True, choices=sorted(AGENT_CLIS))
    p.add_argument("--max-dispatches", dest="max_dispatches", default=10, type=int)
    p.add_argument("--run", action="store_true", help="actually launch agents")
    p.add_argument("--auto-property", dest="auto_property", action="store_true",
                   help="derive the property paragraph from the signed assets if none exists")
    p.add_argument("--no-submit", dest="no_submit", action="store_true")
    p.add_argument("--max-deferrals", dest="max_deferrals", default=3, type=int)
    p.add_argument("--timeout", default=900, type=int)
    p.set_defaults(func=cmd_hunt)

    p = sub.add_parser("blindspots", parents=[common],
                       help="measure what the campaign is not looking at")
    p.add_argument("--apply", action="store_true", help="append the proposed list additions")
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_blindspots)

    p = sub.add_parser("sweep", parents=[common],
                       help="enumerate every instance of a confirmed finding's construct")
    p.add_argument("--pattern", required=True, help="the construct: a literal or regex")
    p.add_argument("--claim", default=None, help="the confirmed finding the sweep starts from")
    p.add_argument("--name", default=None)
    p.add_argument("--apply", action="store_true",
                   help="add each unclassified hit to the code lens")
    p.set_defaults(func=cmd_sweep)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except StreathamError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
