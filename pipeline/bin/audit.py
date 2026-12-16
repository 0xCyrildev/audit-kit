#!/usr/bin/env python3
"""audit - the primary audit pipeline entry point.

Routes a target to its stack, runs the stack's engines, packages the result,
and delegates hunt-owned stages to the hunt harness (~/hunt), which stays
usable standalone and is never modified from here.

    audit plan <target> [--json]
    audit pashov --source-dir <dir> --out <dir>     # Solidity only (exit 3 otherwise)
    audit package --engagement <dir> --out <zip>
    audit hunt <hunt.py args...>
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

import bundle as bundler  # noqa: E402
import differential  # noqa: E402
import formal_stage  # noqa: E402
import package_engagement  # noqa: E402
import pashov_bundles  # noqa: E402
import route as router  # noqa: E402
import run_audit  # noqa: E402

HOME = Path.home()
HUNT = HOME / "hunt"
ENGINES = {
    "rouge-kali-oxjade": HOME / "rouge-kali-oxjade",
    "pashov-skills": HOME / "audit" / "pashov-skills",
    "fv-skills": HOME / "audit" / "fv-skills",
    "triage-skill": HOME / "audit" / "triage-skill",
    "artex": HOME / "audit" / "artex",
    "streatham": HOME / "streatham",
    "hunt": HUNT,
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


def cmd_package(args) -> int:
    argv = ["--engagement", args.engagement, "--out", args.out]
    if args.name:
        argv += ["--name", args.name]
    return package_engagement.main(argv)


def cmd_hunt(args) -> int:
    entry = HUNT / "bin" / "hunt.py"
    if not entry.is_file():
        print(f"hunt harness not found at {entry}", file=sys.stderr)
        return 2
    return subprocess.run([sys.executable, str(entry), *args.hunt_args], cwd=str(HUNT)).returncode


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


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "hunt":
        # Everything after `hunt` belongs to hunt.py, including option-looking args.
        return cmd_hunt(argparse.Namespace(hunt_args=argv[1:]))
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

    p = sub.add_parser("package", help="zip one engagement")
    p.add_argument("--engagement", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--name", default=None)
    p.set_defaults(func=cmd_package)

    p = sub.add_parser("hunt", help="delegate to the hunt harness (~/hunt)", add_help=False)
    p.add_argument("hunt_args", nargs=argparse.REMAINDER)
    p.set_defaults(func=cmd_hunt)

    p = sub.add_parser("status", help="installed engines and sandbox images")
    p.set_defaults(func=cmd_status)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
