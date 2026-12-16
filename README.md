# audit-kit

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

Say **"I want to hunt this target with max intensity"** - the agent runs
`make hunt TARGET=/path/to/target` (or `audit.py run <target> --out <dir> --intensity max`),
which routes the stack, inventories the surface, stages Pashov/FVS/differential and writes
a report plus a result zip.

```bash
make status                       # engines and sandbox images
make plan TARGET=engagements/x/target
make formal TARGET=engagements/x/target
make differential OUT=engagements/x/differential
```

Engagement flow: route -> property tree -> source audit -> formal/differential
-> claims -> package. See `pipeline/pipeline.md`.

Engine trees are symlinks to the live installs unless this kit was built with
`--copy`. A symlinked tree must not be committed; a copied one can be.
