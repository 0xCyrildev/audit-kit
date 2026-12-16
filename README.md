# audit-kit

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
pipeline/bin/audit.py triage --engagement engagements/x   # stage the triage skill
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
  triage-skill/      red-team triage methodology (claims, verdicts, severity, dedupe)
  artex/             autonomous pentest platform - exploration graph + coverage tracking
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
