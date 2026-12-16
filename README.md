# audit-kit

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
