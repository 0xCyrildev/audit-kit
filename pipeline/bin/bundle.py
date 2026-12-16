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

One directory holding the full audit toolchain. Init a repo from it and commit
your engagements alongside the tools.

```
pipeline/            the audit pipeline (bin/, pipeline.md, templates/, sandboxes/)
engines/
  pashov-skills/     Solidity audit methodology (12-agent bundles)
  rouge-kali-oxjade/ offensive security engine (Kali tooling)
  streatham/         claim pipeline: property tree, challenge, triage, PoC tracks
  fv-skills/         FVS formal verification (Lean 4: Rust auto track, crypto track)
engagements/         your engagements live here (gitignored by default)
Makefile             plan / formal / differential / package helpers
```

## Quick start

Say **"I want to hunt this target with max intensity"** (or use the commands):

```bash
make hunt TARGET=/path/to/target    # one command: target in, report + zip out
make status                       # engines and sandbox images
make plan TARGET=engagements/x/target
make formal TARGET=engagements/x/target
make differential OUT=engagements/x/differential
```

Engagement flow: route -> property tree -> source audit -> formal/differential
-> claims -> package. See `pipeline/pipeline.md`.

Engine trees are symlinks to the live installs unless this kit was built with
`--copy`. A symlinked tree must not be committed; a copied one can be.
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
