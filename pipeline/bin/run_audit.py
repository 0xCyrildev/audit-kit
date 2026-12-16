#!/usr/bin/env python3
"""run - one command: a target in, a packaged result out.

Initializes an engagement directory from a target tree, routes the stack, runs
every engine that is automatable without further input, writes report.md and
zips the whole result.

    python3 bin/run_audit.py <target-dir> --out <dir> [--name NAME]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import formal_stage  # noqa: E402
import pashov_bundles  # noqa: E402
import route as router  # noqa: E402

HOME = Path.home()


def streatham_cmd(*args) -> list:
    for candidate in (HOME / "streatham",):
        if (candidate / "streatham").is_dir():
            return [sys.executable, "-m", "streatham", *args]
    return []


def run_step(name: str, fn) -> dict:
    try:
        rc = fn()
        return {"step": name, "rc": rc, "status": "ok" if rc in (0, None) else f"exit {rc}"}
    except SystemExit as exc:
        return {"step": name, "rc": exc.code, "status": f"exit {exc.code}"}
    except Exception as exc:  # noqa: BLE001 - a stage failure must not kill the run
        return {"step": name, "rc": None, "status": f"error: {exc}"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="run_audit", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target")
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", default=None)
    ap.add_argument("--intensity", choices=["standard", "intense", "max"], default="max",
                    help="how many stages run: standard=route+pashov+formal, intense=+differential plan, max=+surface always attempted")
    args = ap.parse_args(argv)

    root = Path(args.target).expanduser().resolve()
    if not root.is_dir():
        print(f"target must be a directory: {root}", file=sys.stderr)
        return 2
    out = Path(args.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    name = args.name or root.name or "engagement"
    engagement = out / "engagement"
    engagement.mkdir(exist_ok=True)

    plan = router.route(root)
    (out / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")
    stack = plan["stack"]
    steps = []

    # surface inventory through Streatham when its repo is available
    cmd = streatham_cmd("surface", "--target", str(root), "--out", str(out / "surface.json"))
    if cmd:
        proc = subprocess.run(cmd, cwd=str(HOME / "streatham"), capture_output=True, text=True)
        steps.append({"step": "surface", "rc": proc.returncode,
                      "status": "ok" if proc.returncode == 0 else f"exit {proc.returncode}"})
        if proc.returncode != 0:
            (out / "surface.err").write_text(proc.stderr[-4000:])
    else:
        steps.append({"step": "surface", "status": "skipped: streatham not installed"})

    # Solidity -> Pashov bundles
    if stack == "solidity":
        steps.append(run_step("pashov", lambda: pashov_bundles.main(
            ["--source-dir", str(root), "--out", str(out / "pashov")])))
    else:
        steps.append({"step": "pashov", "status": f"skipped: stack {stack}"})

    # differential plan (no commands yet) at intense and above: emits the native harness
    if args.intensity in {"intense", "max"}:
        import differential
        steps.append(run_step("differential", lambda: differential.main(
            ["--out", str(out / "differential"), "--target", str(root)])))

    # formal staging always tries; it exits 3 when no track is eligible
    steps.append(run_step("formal", lambda: formal_stage.main(
        ["--target", str(root), "--out", str(out / "formal")])))

    # build the engagement scaffold (property tree seeds) when Streatham is available
    eng_json = engagement / "engagement.json"
    if not eng_json.exists():
        eng_json.write_text(json.dumps({
            "id": name, "target": str(root), "metadata": {"target_root": str(engagement)},
        }, indent=2) + "\n")

    report = [
        f"# Audit result: {name}",
        "",
        f"- Target: `{root}`",
        f"- Stack: **{stack}**",
        f"- Engines: {', '.join(plan.get('engines', []))}",
        f"- Pashov: {'yes' if plan.get('pashov') else 'no'}",
        f"- Intensity: **{args.intensity}**",
        "",
        "## Stages",
        "",
        "| Stage | Status |",
        "|---|---|",
    ]
    for s in steps:
        report.append(f"| {s['step']} | {s['status']} |")
    report += [
        "",
        "## Outputs",
        "",
        "- `plan.json` - routed stack and engine plan",
        "- `surface.json` - target inventory (when Streatham is available)",
        "- `pashov/` - 12 Solidity audit bundles (Solidity only)",
        "- `formal/` - FVS track plan, scope template and commands",
        "",
        "Next: read `pipeline.md`, open the property tree, and feed the bundles to",
        "the agent roles. Claims go through the Streatham gates before anything is",
        "reported as a finding.",
        "",
    ]
    (out / "report.md").write_text("\n".join(report))

    archive = out.parent / f"{name}-result.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(out.rglob("*")):
            if item.is_file():
                zf.write(item, item.relative_to(out))
    print(json.dumps({"stack": stack, "out": str(out), "result": str(archive),
                      "stages": {s["step"]: s["status"] for s in steps}}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
