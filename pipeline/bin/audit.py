#!/usr/bin/env python3
"""audit - the primary audit pipeline entry point.

Routes a target to its stack, runs the stack's engines, packages the result.
The hunt stages (scope, select, blindspot, hypotheses, reiteration runbook) are
owned here now — ~/hunt was deleted; audit-kit IS the hunt toolchain.

    audit plan <target> [--json]
    audit pashov --source-dir <dir> --out <dir>     # Solidity only (exit 3 otherwise)
    audit package --engagement <dir> --out <zip>
    audit hunt <target-dir> [--out engagements/<name>] [--intensity max]
    audit status
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import abstraction  # noqa: E402
import bundle as bundler  # noqa: E402
import dashboard  # noqa: E402
import differential  # noqa: E402
import fingerprint  # noqa: E402
import formal_stage  # noqa: E402
import benchmark  # noqa: E402
import opplan  # noqa: E402
import replay  # noqa: E402
import package_engagement  # noqa: E402
import pashov_bundles  # noqa: E402
import route as router  # noqa: E402
import run_audit  # noqa: E402
import blindspot_detector  # noqa: E402
import harpe_evaluate  # noqa: E402
import harpe_scout  # noqa: E402
import hunt as hunt_stage  # noqa: E402
import lead_agent  # noqa: E402
import ledger  # noqa: E402
import proofread  # noqa: E402
import reiterate  # noqa: E402

HOME = Path.home()
ENGINES = {
    "rouge-kali-oxjade": HOME / "rouge-kali-oxjade",
    "pashov-skills": HOME / "audit" / "pashov-skills",
    "fv-skills": HOME / "audit" / "fv-skills",
    "triage-skill": HOME / "audit" / "triage-skill",
    "artex": HOME / "audit" / "artex",
    "streatham": HOME / "streatham",
}


def git_head(path: Path) -> str:
    try:
        out = subprocess.run(["git", "-C", str(path), "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or "?"
    except Exception:  # noqa: BLE001 - status must never crash
        return "?"


def cmd_plan(args) -> int:
    target = Path(args.target).expanduser()
    if not target.is_dir():
        print(f"not a directory: {target}", file=sys.stderr)
        return 2
    plan = router.route(target)
    if args.json:
        print(json.dumps(plan, indent=2))
    else:
        router.print_plan(plan)
    return 0


def cmd_pashov(args) -> int:
    argv = ["--source-dir", args.source_dir, "--out", args.out]
    if args.skills:
        argv += ["--skills", args.skills]
    if args.name:
        argv += ["--name", args.name]
    if args.include_tests:
        argv.append("--include-tests")
    return pashov_bundles.main(argv)


def cmd_formal(args) -> int:
    argv = ["--target", args.target, "--out", args.out]
    return formal_stage.main(argv)


def cmd_differential(args) -> int:
    argv = ["--out", args.out]
    for flag, value in (("--reference", args.reference), ("--candidate", args.candidate),
                        ("--corpus", args.corpus), ("--target", args.target)):
        if value:
            argv += [flag, value]
    if args.generate is not None:
        argv += ["--generate", str(args.generate)]
    return differential.main(argv)


def cmd_bundle(args) -> int:
    argv = ["--out", args.out]
    if args.copy:
        argv.append("--copy")
    if args.init_repo:
        argv.append("--init-repo")
    return bundler.main(argv)


def cmd_run(args) -> int:
    return run_audit.main([args.target, "--out", args.out, "--intensity", args.intensity])


def cmd_triage(args) -> int:
    import shutil
    dest = Path(args.engagement).expanduser() / "triage"
    dest.mkdir(parents=True, exist_ok=True)
    src = ENGINES["triage-skill"] / "SKILL.md"
    if not src.is_file():
        print(f"triage skill not found at {src}", file=sys.stderr)
        return 2
    shutil.copy2(src, dest / "SKILL.md")
    (dest / "BRIEF.md").write_text(
        "# Triage brief\n\n"
        "Run the red-team-triage skill (triage/SKILL.md) over every report in this engagement.\n"
        "Doctrine: a report is a set of claims, not facts. Each claim ends PROVEN, DISPROVEN\n"
        "or UNPROVEN, with an artifact for every sentence. Cross-check against Streatham's\n"
        "claim store before adjudicating severity or dedupe.\n\n"
        "ARTEX exploration graph reference (for asset/traffic provenance):\n"
        "- engines/artex/db/exploration.go\n"
        "- engines/artex/web/src/components/exploration-graph.tsx\n")
    print(dest / "SKILL.md")
    return 0


def cmd_lead(args) -> int:
    return lead_agent.main([args.target, "--out", args.out])


def cmd_reiterate(args) -> int:
    return reiterate.main([args.engagement, "--max-iterations", str(args.max_iterations)])


def cmd_proofread(args) -> int:
    argv = [args.engagement, "--max-new", str(args.max_new)]
    if args.depth:
        argv += ["--depth", str(args.depth)]
    if args.json:
        argv += ["--json", args.json]
    return proofread.main(argv)


def cmd_abstraction(args) -> int:
    argv = [args.target]
    if args.engagement:
        argv += ["--engagement", args.engagement]
    if args.json:
        argv += ["--json", args.json]
    return abstraction.main(argv)


def cmd_fingerprint(args) -> int:
    if args.selftest:
        return fingerprint.main(["--selftest"])
    if not args.target:
        print("fingerprint needs a target (or --selftest)", file=sys.stderr)
        return 2
    argv = [args.target]
    if args.engagement:
        argv += ["--engagement", args.engagement]
    if args.json:
        argv += ["--json", args.json]
    return fingerprint.main(argv)


def cmd_benchmark(args) -> int:
    argv = []
    if args.fixtures:
        argv += ["--fixtures", args.fixtures]
    if args.json:
        argv += ["--json", args.json]
    return benchmark.main(argv)


def cmd_opplan(args) -> int:
    # passthrough: `audit.py opplan status engagements/x` -> `opplan status ...`
    return opplan.main(args.opplan_argv)


def cmd_replay(args) -> int:
    # passthrough: `audit.py replay run` -> `replay run ...`
    return replay.main(args.replay_argv)


def cmd_dashboard(args) -> int:
    argv = ["--port", str(args.port), "--host", args.host]
    if args.engagement:
        argv += ["--engagement", args.engagement]
    return dashboard.main(argv)


def cmd_blindspot(args) -> int:
    return blindspot_detector.main([args.target, "--out", args.out])


def cmd_harpe_scout(args) -> int:
    argv = []
    if args.list:
        argv.append("--list")
    if args.pick:
        argv += ["--pick", args.pick]
    if args.out:
        argv += ["--out", args.out]
    if args.min_score:
        argv += ["--min-score", str(args.min_score)]
    if args.stack:
        argv += ["--stack", args.stack]
    return harpe_scout.main(argv)


def cmd_harpe_evaluate(args) -> int:
    argv = [args.targets]
    argv += ["--top", str(args.top)]
    if args.platform:
        argv += ["--platform", args.platform]
    if args.min_tvl:
        argv += ["--min-tvl", str(args.min_tvl)]
    if args.need_code:
        argv.append("--need-code")
    if args.json:
        argv += ["--json", args.json]
    if args.report:
        argv += ["--report", args.report]
    return harpe_evaluate.main(argv)


def cmd_knowledge(args) -> int:
    kb = HOME / "audit-kit" / "knowledge"
    if not kb.is_dir():
        print(f"knowledge base not found at {kb}", file=sys.stderr)
        return 2
    if args.cat:
        p = kb / args.cat
        if not p.is_file():
            print(f"not found: {p}", file=sys.stderr)
            return 2
        print(p.read_text())
        return 0
    for p in sorted(kb.glob("*.md")):
        print(f"### {p.name}")
        print(p.read_text()[:2000])
        print("...")
    return 0


def cmd_package(args) -> int:
    argv = ["--engagement", args.engagement, "--out", args.out]
    if args.name:
        argv += ["--name", args.name]
    return package_engagement.main(argv)


def cmd_status(args) -> int:
    for name, path in ENGINES.items():
        if not path.exists():
            state = f"{path} (missing)"
        elif (path / ".git").exists():
            state = f"{path} @ {git_head(path)}"
        else:
            state = str(path)
        print(f"{name:20s} {state}")
    try:
        images = subprocess.run(
            ["docker", "images", "--format", "{{.Repository}}:{{.Tag}}"],
            capture_output=True, text=True, timeout=15,
        ).stdout.split()
        audit_images = sorted(i for i in images if i.startswith(("audit-", "nexis-")))
        print(f"{'sandbox images':20s} {', '.join(audit_images) if audit_images else '(none built)'}")
    except Exception:  # noqa: BLE001
        print(f"{'sandbox images':20s} (docker unavailable)")
    return 0


def cmd_hunt(args) -> int:
    argv = [args.target]
    if args.out:
        argv += ["--out", args.out]
    if args.intensity:
        argv += ["--intensity", args.intensity]
    return hunt_stage.main(argv)


def cmd_ledger(args) -> int:
    argv = [args.action]
    if args.target:
        argv += ["--target", args.target]
    if args.id:
        argv += ["--id", args.id]
    if args.state:
        argv += ["--state", args.state]
    if args.title:
        argv += ["--title", args.title]
    if args.refs:
        argv += ["--refs", *args.refs]
    if args.text:
        argv += ["--text", args.text]
    if args.by:
        argv += ["--by", args.by]
    if args.file:
        argv += ["--file", args.file]
    if args.verdict:
        argv += ["--verdict", args.verdict]
    if args.poc:
        argv += ["--poc", args.poc]
    if args.impact:
        argv += ["--impact", args.impact]
    if args.observation:
        argv += ["--observation", args.observation]
    if args.objective:
        argv += ["--objective", args.objective]
    return ledger.main(argv)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        prog="audit", description="The primary audit pipeline (routes, runs, packages).")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("plan", help="route a target and print the engine plan")
    p.add_argument("target")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("pashov", help="build the 12 Solidity bundles (Solidity only)")
    p.add_argument("--source-dir", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--skills", default=None)
    p.add_argument("--name", default=None)
    p.add_argument("--include-tests", action="store_true")
    p.set_defaults(func=cmd_pashov)

    p = sub.add_parser("formal", help="stage the FVS formal-verification track (Rust auto / crypto)")
    p.add_argument("--target", required=True)
    p.add_argument("--out", required=True)
    p.set_defaults(func=cmd_formal)

    p = sub.add_parser("differential", help="diff a corpus through reference vs candidate, minimize")
    p.add_argument("--out", required=True)
    p.add_argument("--reference", default=None)
    p.add_argument("--candidate", default=None)
    p.add_argument("--corpus", default=None)
    p.add_argument("--generate", type=int, default=None)
    p.add_argument("--target", default=None)
    p.set_defaults(func=cmd_differential)

    p = sub.add_parser("bundle", help="assemble the whole toolchain into one repo-ready dir")
    p.add_argument("--out", required=True)
    p.add_argument("--copy", action="store_true")
    p.add_argument("--init-repo", action="store_true")
    p.set_defaults(func=cmd_bundle)

    p = sub.add_parser("run", help="one command: target in, report + zip out")
    p.add_argument("target")
    p.add_argument("--out", required=True)
    p.add_argument("--intensity", choices=["standard", "intense", "max"], default="max")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("triage", help="stage the red-team triage skill into an engagement")
    p.add_argument("--engagement", required=True)
    p.set_defaults(func=cmd_triage)

    p = sub.add_parser("lead", help="lead agent: scope assess + select value targets")
    p.add_argument("target")
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_lead)

    p = sub.add_parser("blindspot", help="scan for AI & developer blindspot code shapes")
    p.add_argument("target")
    p.add_argument("--out", default=None)
    p.set_defaults(func=cmd_blindspot)

    p = sub.add_parser("reiterate", help="ruthless reiteration & escalation runbook")
    p.add_argument("engagement")
    p.add_argument("--max-iterations", type=int, default=20)
    p.set_defaults(func=cmd_reiterate)

    p = sub.add_parser("proofread", help="self-critique loop: attack prior conclusions to find MORE bugs")
    p.add_argument("engagement")
    p.add_argument("--depth", type=int, default=1)
    p.add_argument("--max-new", type=int, default=25)
    p.add_argument("--json", default=None)
    p.set_defaults(func=cmd_proofread)

    p = sub.add_parser("abstraction", help="abstract leads into bug classes; find every instance + co-occurrence escalation")
    p.add_argument("target")
    p.add_argument("--engagement", default=None)
    p.add_argument("--json", default=None)
    p.set_defaults(func=cmd_abstraction)

    p = sub.add_parser("fingerprint", help="deep codebase study: value/data-flow fingerprint before a hunt")
    p.add_argument("target", nargs="?", default=None)
    p.add_argument("--engagement", default=None)
    p.add_argument("--json", default=None)
    p.add_argument("--selftest", action="store_true",
                   help="assert fingerprint rule semantics (precision side)")
    p.set_defaults(func=cmd_fingerprint)

    p = sub.add_parser("benchmark", help="ground-truth scoreboard: detectors vs known-vuln fixture pairs")
    p.add_argument("--fixtures", default=None)
    p.add_argument("--json", default=None)
    p.set_defaults(func=cmd_benchmark)

    p = sub.add_parser("opplan",
                       help="objective DAG: init/status/dispatch/complete/block/retry/fact/revoke/propose/commit")
    p.add_argument("opplan_argv", nargs=argparse.REMAINDER)
    p.set_defaults(func=cmd_opplan)

    p = sub.add_parser("replay",
                       help="incident replay: real DeFiHackLabs hacks as ground truth "
                            "(index/fetch/run/score)")
    p.add_argument("replay_argv", nargs=argparse.REMAINDER)
    p.set_defaults(func=cmd_replay)

    p = sub.add_parser("dashboard", help="serve the real-time hunt dashboard + provenance web")
    p.add_argument("--engagement", default=None)
    p.add_argument("--port", type=int, default=8777)
    p.add_argument("--host", default="127.0.0.1")
    p.set_defaults(func=cmd_dashboard)

    p = sub.add_parser("harpe-scout", help="select targets from harpe-scout.pxxl.pro")
    p.add_argument("--list", action="store_true", help="list scout targets")
    p.add_argument("--pick", metavar="TARGET_ID", help="stage one target into engagements/")
    p.add_argument("--out", default=None)
    p.add_argument("--min-score", type=int, default=0)
    p.add_argument("--stack", default=None)
    p.set_defaults(func=cmd_harpe_scout)

    p = sub.add_parser("knowledge", help="show the distilled offsec knowledge base")
    p.add_argument("--cat", metavar="FILE.md", default=None)
    p.set_defaults(func=cmd_knowledge)

    p = sub.add_parser("harpe-evaluate", help="score harpe-scout targets and pick the best to hunt")
    p.add_argument("targets", help="path to targets.json (harpe-scout scrape)")
    p.add_argument("--top", type=int, default=25)
    p.add_argument("--platform", default=None, choices=["immunefi", "self-hosted"])
    p.add_argument("--min-tvl", type=int, default=0)
    p.add_argument("--need-code", action="store_true", help="only targets with readable code or live surface")
    p.add_argument("--json", default=None)
    p.add_argument("--report", default=None)
    p.set_defaults(func=cmd_harpe_evaluate)

    p = sub.add_parser("hunt", help="full OFFSEC_MODE hunt loop: scope→route→select→blindspot→hypotheses→runbook")
    p.add_argument("target")
    p.add_argument("--out", default=None, help="engagement dir (default engagements/<target>)")
    p.add_argument("--intensity", choices=["standard", "intense", "max"], default="max")
    p.set_defaults(func=cmd_hunt)

    p = sub.add_parser("ledger", help="claim store: add/note/review/promote/list/show (PoC-gated, non-author review)")
    p.add_argument("action", choices=["add", "note", "review", "promote", "list", "show"])
    p.add_argument("--target", required=True, help="engagement name")
    p.add_argument("--id", default=None)
    p.add_argument("--state", default=None)
    p.add_argument("--title", default=None)
    p.add_argument("--refs", nargs="*")
    p.add_argument("--text", default=None)
    p.add_argument("--by", default=None)
    p.add_argument("--file", default=None)
    p.add_argument("--verdict", default=None)
    p.add_argument("--poc", default=None)
    p.add_argument("--impact", default=None)
    p.add_argument("--observation", default=None)
    p.add_argument("--objective", default=None,
                   help="OPPLAN objective id this claim serves")
    p.set_defaults(func=cmd_ledger)

    p = sub.add_parser("package", help="zip one engagement")
    p.add_argument("--engagement", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--name", default=None)
    p.set_defaults(func=cmd_package)

    p = sub.add_parser("status", help="installed engines and sandbox images")
    p.set_defaults(func=cmd_status)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
