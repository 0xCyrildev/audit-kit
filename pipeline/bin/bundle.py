#!/usr/bin/env python3
"""bundle - assemble the whole audit toolchain into one directory, repo-ready.

Puts the pipeline, its engines (pashov-skills, rouge-kali-oxjade, streatham,
fv-skills) and the engagement scaffolding into a single tree that can be
`git init`-ed and committed:

    python3 bin/bundle.py --out ~/audit-kit
    python3 bin/bundle.py --out ~/audit-kit --copy --init-repo

By default engine trees are symlinked (fast, always current). With --copy the
trees are copied without their git history, runtime state and caches, so the
result is self-contained and safe to commit.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
HERE = Path(__file__).resolve().parent.parent

ENGINES = {
    "pashov-skills": HOME / "audit" / "pashov-skills",
    "rouge-kali-oxjade": HOME / "rouge-kali-oxjade",
    "streatham": HOME / "streatham",
    "fv-skills": HOME / "audit" / "fv-skills",
}

COPY_IGNORE = shutil.ignore_patterns(
    ".git", "__pycache__", "*.pyc", "node_modules", ".venv", "venv", "target",
    "dist", "build", "engagements", "captures", "incoming", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", "*.egg-info",
)

README = """# audit-kit

**One command from a target to a packaged audit result.** The full toolchain in
one directory: the pipeline, four engines, and the engagement scaffolding.

```bash
make hunt TARGET=/path/to/target     # route -> inventory -> bundles/formal/diff -> report.zip
```

Or say: *"I want to hunt this target with max intensity"* - the agent runs it.

## What runs

| Stage | What it does |
|---|---|
| route | detects the stack (Solidity, Move, Rust/Solana, Go, web2) and the engine plan |
| surface | inventories the target tree (Streatham) |
| pashov | builds the 12 Solidity audit bundles (Solidity only) |
| formal | stages the FVS formal-verification track (Rust auto track / crypto track) |
| differential | plans a differential-test harness for the routed stack |
| package | writes `report.md` + `<name>-result.zip` |

`--intensity standard|intense|max` (default `max`) decides how many stages run.

## Layout

```
pipeline/                 the audit pipeline (audit.py, route, pashov, formal, differential, bundle)
engines/
  pashov-skills/          Solidity audit methodology (fizz, solidity-auditor, x-ray)
  rouge-kali-oxjade/      offensive security engine + playbooks
  streatham/              claim pipeline: property tree, challenge, triage, PoC tracks
  fv-skills/              Lean 4 formal verification (FVS 3.0.0)
engagements/              your engagements (gitignored)
Makefile                  hunt / plan / formal / differential / package
toolchain.json            engine locations and mode
```

## Requirements

- Python 3.10+ (the pipeline itself is stdlib-only)
- Optional per engine: Kali tooling, Docker (PoC sandboxes), Lean 4 + lake, Rust + Aeneas/Charon,
  Foundry, Sui/Aptos CLIs. Stages that need a missing tool report it and continue.

## How a hunt works

`make hunt` prepares the engagement; the reasoning stage (property tree, source
audit, claims, challenge, triage, PoCs) runs the bundled methodology on top.
Nothing is reported as a finding until a second role challenged it, the author
answered, and the triager confirmed it - that gate is inside Streatham.

Engagements live in `engagements/` and are never committed.

Engine licenses: pashov-skills MIT, fv-skills MIT, rouge-kali-oxjade Apache-2.0.
"""

GITIGNORE = """engagements/
_captures/
*.log
__pycache__/
*.pyc
.venv/
node_modules/
"""

MAKEFILE = """TARGET ?= engagements/example/target
INTENSITY ?= max
OUT ?= engagements/example
PIPELINE := pipeline/bin/audit.py

.PHONY: status plan hunt formal differential package

status:
\tpython3 $(PIPELINE) status

plan:
\tpython3 $(PIPELINE) plan $(TARGET)

hunt:
\tpython3 $(PIPELINE) run $(TARGET) --out $(OUT) --intensity $(INTENSITY)

formal:
\tpython3 $(PIPELINE) formal --target $(TARGET) --out $(OUT)/formal

differential:
\tpython3 $(PIPELINE) differential --out $(OUT)/differential --target $(TARGET) \\
\t\t--reference "$(REFERENCE)" --candidate "$(CANDIDATE)"

package:
\tpython3 $(PIPELINE) package --engagement $(OUT) --out $(OUT).zip
"""


def link_or_copy(src: Path, dst: Path, copy: bool) -> str:
    if not src.exists():
        return f"missing: {src}"
    if dst.exists() or dst.is_symlink():
        if dst.is_symlink() or dst.is_file():
            dst.unlink()
        else:
            shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if copy:
        shutil.copytree(src, dst, ignore=COPY_IGNORE, symlinks=False)
        return f"copied: {src} -> {dst}"
    dst.symlink_to(src)
    return f"symlinked: {src} -> {dst}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="bundle", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--copy", action="store_true", help="copy engine trees instead of symlinking")
    ap.add_argument("--init-repo", action="store_true", help="git init and make the first commit")
    args = ap.parse_args(argv)

    out = Path(args.out).expanduser().resolve()
    out.mkdir(parents=True, exist_ok=True)
    actions = []

    # the pipeline itself: always a real copy (it is small and the kit owns it)
    actions.append(link_or_copy(HERE, out / "pipeline", copy=True))
    for name, src in ENGINES.items():
        actions.append(link_or_copy(src, out / "engines" / name, copy=args.copy))

    (out / "engagements").mkdir(exist_ok=True)
    (out / "engagements" / ".gitkeep").touch()
    (out / "README.md").write_text(README)
    # A symlinked engine tree cannot be committed portably; only copied trees can.
    (out / ".gitignore").write_text(GITIGNORE + ("" if args.copy else "engines/\n"))
    (out / "Makefile").write_text(MAKEFILE)
    (out / "toolchain.json").write_text(json.dumps(
        {"engines": {k: str(v) for k, v in ENGINES.items()},
         "mode": "copy" if args.copy else "symlink",
         "pipeline": str(HERE)}, indent=2) + "\n")

    if args.init_repo:
        subprocess.run(["git", "init", "-q", str(out)], check=True)
        subprocess.run(
            ["git", "-C", str(out), "add", "-A"], check=True)
        subprocess.run(
            ["git", "-C", str(out), "-c", "user.email=pipeline@local",
             "-c", "user.name=pipeline", "commit", "-qm", "audit-kit: pipeline + engines"],
            check=False)

    print(json.dumps({"out": str(out), "mode": "copy" if args.copy else "symlink",
                      "repo": bool(args.init_repo), "actions": actions}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
