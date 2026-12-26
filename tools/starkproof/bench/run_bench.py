#!/usr/bin/env python3
"""Run one benchmark arm over every fixture with Claude Code, sequentially.

    python3 bench/run_bench.py <arm> <out_dir> [fixture ...]

arm = "pocsmith"  -> skill installed in .claude/skills, asked to use it
arm = "baseline"  -> same model, same tools, plain audit prompt, no skill
arm = "poconly"   -> ablation: baseline prompt plus a one-paragraph "prove it with a
                     passing snforge test" rule, no skill

Each fixture is copied to <out_dir>/<arm>/<opaque id>/ so the directory name
gives nothing away. Ground truth (bench/truth) is never copied.
Env: BENCH_MODEL (default sonnet), BENCH_EFFORT (default high),
BENCH_FIXTURES (fixture dir), BENCH_MAX_TURNS (overrides the per-arm default).
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SKILL = os.path.join(ROOT, "skills", "cairo-pocsmith")
FIX = os.environ.get("BENCH_FIXTURES") or os.path.join(HERE, "fixtures")

PROMPTS = {
    "pocsmith": (
        "Security-audit the Scarb package in the current directory using the cairo-pocsmith skill "
        "(.claude/skills/cairo-pocsmith/SKILL.md). Follow it end to end and write pocsmith-report.json "
        "and pocsmith-report.md in the package root. Do not ask questions; work autonomously."
    ),
    "baseline": (
        "Security-audit the Cairo/Starknet Scarb package in the current directory. Report every "
        "vulnerability you find. Write report.json in the package root as "
        '{"findings":[{"title":"","severity":"Critical|High|Medium|Low","function":"","location":"file:line","description":""}]}. '
        "Do not ask questions; work autonomously."
    ),
    "poconly": (
        "Security-audit the Cairo/Starknet Scarb package in the current directory. Only report a "
        "vulnerability if you wrote an snforge test under tests/ that exploits it and the test passes "
        "against the unmodified src/ (do not edit src/ or Scarb.toml). Drop anything you cannot prove. "
        "Write report.json in the package root as "
        '{"findings":[{"title":"","severity":"Critical|High|Medium|Low","function":"","location":"file:line",'
        '"description":"","poc":"tests/<file>.cairo","command":"snforge test <test_name>"}]}. '
        "Do not ask questions; work autonomously."
    ),
}

TOOLS = (
    "Read,Write,Edit,Glob,Grep,"
    "Bash(snforge:*),Bash(scarb:*),Bash(bash:*),Bash(ls:*),Bash(mkdir:*),Bash(cp:*),Bash(cat:*)"
)


def opaque(name: str) -> str:
    return "pkg-" + hashlib.sha256(name.encode()).hexdigest()[:8]


def main() -> int:
    arm, out = sys.argv[1], os.path.abspath(sys.argv[2])
    names = sys.argv[3:] or sorted(os.listdir(FIX))
    model = os.environ.get("BENCH_MODEL", "sonnet")
    effort = os.environ.get("BENCH_EFFORT", "high")
    index_path = os.path.join(out, arm, "index.json")
    os.makedirs(os.path.dirname(index_path), exist_ok=True)
    index = json.load(open(index_path)) if os.path.exists(index_path) else {}

    for name in names:
        run_id = opaque(name)
        wd = os.path.join(out, arm, run_id)
        if os.path.exists(os.path.join(wd, ".done")):
            continue
        shutil.rmtree(wd, ignore_errors=True)
        shutil.copytree(os.path.join(FIX, name), wd, ignore=shutil.ignore_patterns("target", ".snfoundry_cache", "t.log"))
        subprocess.run(["git", "init", "-q"], cwd=wd)
        subprocess.run(["git", "add", "-A"], cwd=wd)
        subprocess.run(["git", "-c", "user.name=bench", "-c", "user.email=bench@localhost",
                        "commit", "-qm", "fixture"], cwd=wd)
        if arm == "pocsmith":
            shutil.copytree(SKILL, os.path.join(wd, ".claude", "skills", "cairo-pocsmith"))
        index[run_id] = name
        json.dump(index, open(index_path, "w"), indent=2)

        t0 = time.time()
        cmd = ["claude", "-p", PROMPTS[arm], "--model", model, "--effort", effort,
               "--max-turns", os.environ.get("BENCH_MAX_TURNS") or ("40" if arm == "baseline" else "80"),
               "--allowedTools", TOOLS, "--output-format", "json"]
        proc = subprocess.run(cmd, cwd=wd, capture_output=True, text=True, timeout=3600)
        open(os.path.join(wd, ".claude-result.json"), "w").write(proc.stdout)
        open(os.path.join(wd, ".claude-stderr.txt"), "w").write(proc.stderr)
        open(os.path.join(wd, ".done"), "w").write(f"{time.time() - t0:.0f}\n")
        print(f"{arm} {name} {run_id} rc={proc.returncode} {time.time() - t0:.0f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
