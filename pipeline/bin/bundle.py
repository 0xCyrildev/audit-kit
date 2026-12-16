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

**A complete, agent-driven security audit toolchain in one directory.**

Give it a target and it takes the engagement from routing to a packaged result:
it detects the stack, inventories the surface, prepares the audit bundles, stages
formal verification and differential testing, and writes a report plus a zip.

```bash
make hunt TARGET=/path/to/target     # or: pipeline/bin/audit.py run <target> --out <dir>
```

Or just tell your agent: *"I want to hunt this target with max intensity"*.

## Why it exists

A serious audit is not a chat with a scanner. It is a pipeline of claims that
survive adversarial review: a hypothesis is written down, another role attacks
it, the author answers, and only then does a triager confirm it with a rerun.
audit-kit packages that discipline together with the engines that feed it:

- **Streatham** - the claim pipeline: property tree, challenge/rebut, triage,
  executed and static confirmation tracks, budgets, append-only state.
- **zen** - the Solidity audit methodology (fizz, solidity-auditor, x-ray).
- **zed** - the offensive security engine and playbooks (Kali tooling).
- **fv-skills (FVS)** - Lean 4 formal verification: a Rust auto track via
  Aeneas and a crypto/paper track.

## Quick start

```bash
make hunt TARGET=/path/to/target    # default intensity: max
make status                        # engines and sandbox images
make plan TARGET=/path/to/target    # routing only
make formal TARGET=... OUT=...      # formal-verification staging
make differential TARGET=... OUT=... REFERENCE="cmd-a" CANDIDATE="cmd-b"
```

## What a hunt does

| Stage | Output |
|---|---|
| route | stack + engine plan (`plan.json`) |
| surface | target inventory (`surface.json`) |
| zen | 12 Solidity audit bundles (Solidity only) |
| formal | FVS track plan, scope template, ordered commands |
| differential | native harness plan for the routed stack |
| package | `report.md` + `<name>-result.zip` |

`--intensity standard|intense|max` decides how many stages run. Every stage is
mechanical: it leaves a file behind and never claims a finding by itself.

## What a finding requires

Nothing counts because an agent said so. A claim starts `unverified`, an
independent role challenges it, the author responds, and a triager confirms it -
on the executed track only after two distinct exploit variants and one clean
negative control were rerun from clean snapshots, or on the static track by
re-reading every cited line and recording a falsification attempt. Two tracks
never merge.

## Layout

```
pipeline/            the pipeline (audit.py, route, pashov bundles, formal, differential, bundle)
engines/
  streatham/         claim pipeline + knowledge corpus
  zen/               Solidity audit methodology
  zed/               offensive security engine + playbooks
  fv-skills/         Lean 4 formal verification
engagements/         your engagements (gitignored)
Makefile             hunt / plan / formal / differential / package
toolchain.json       engine locations and mode
```

## Requirements

- Python 3.10+; the pipeline itself is stdlib-only.
- Per engine, optional host tooling: Kali tools (zed scanners), Docker (PoC
  sandboxes), Lean 4 + lake and Rust + Aeneas/Charon (FVS proofs), Foundry,
  Sui/Aptos CLIs. Missing tools are reported and the stage continues.

## Notes

Engagements are never committed. Only test accounts you own; the report gate
keeps impact separate from likelihood, and severity follows the program's
taxonomy when there is one.

Engine licenses: zen MIT, fv-skills MIT, zed Apache-2.0.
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
