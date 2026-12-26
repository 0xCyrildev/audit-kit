# Freeze for the structural-mutation recall run (2026-12-02)

The plan requires a fresh freeze before the first recall number. This file
records what was frozen; `PREREGISTRATION.md` records the method.

## Measured binary

- Release: `v1.5.7`, commit `0fa6faf`.
- Release workflow run: 46930101750 (builds, checksums, three install tests).
- Reproducibility: `reproducible: YES` for
  `x86_64-unknown-linux-musl` (run 46933307122).
- crates.io: `rg-ir` 1.5.1, `rg-frontend-ts` 1.5.1, `rg-model` 1.5.7,
  `rg-rules` 1.5.6, `rg-render` 1.5.7, `realism-gate` 1.5.7, published before
  the tag was moved to `v1`. `verify-release.yml` run 46938371318 is green on
  all eight jobs (release + crate present, three archive installs, ARM install,
  three action runs).

Archive hashes (`SHA256SUMS` of `v1.5.7`):

```
63a8ce426c2bdc0e5072184175a640a1fad949d5bf2c040a15cc9be17a9d00ec  realism-gate-1.5.7-aarch64-apple-darwin.tar.gz
3783d46660eb7bb9fdc83c718f15c721d5bbe0bffaca2b079b3e8c978f847e5b  realism-gate-1.5.7-aarch64-unknown-linux-musl.tar.gz
b6ee1dd6839c775380c31c8215a8d96e1874391948f8225faf4ce0b07cad7024  realism-gate-1.5.7-x86_64-apple-darwin.tar.gz
39acbae957dc6fe1cd67e9fcd231a1d3d846ed611fc6ae2690a1be7eb110bafc  realism-gate-1.5.7-x86_64-unknown-linux-musl.tar.gz
59387d6aae6fa16bdd7d5dab283fffd914510b803dd80ef14f71dd245c9621d1  realism-gate-1.5.7-x86_64-pc-windows-msvc.zip
```

The measurement ran on this host, which has no MSVC linker, so it used a GNU
build from the same tag (`git worktree` at `0fa6faf`):
`realism-gate 1.5.7`, sha256
`58bc419d5dab68d6fcbde57a92f9e3fb2995e0bbb19ebe9b183286c73751d27a`
(`x86_64-pc-windows-gnu`, release profile, `--locked`). The release archives
above are msvc/musl/Apple builds and were verified by `verify-release.yml`;
the rule code is the same commit.

## Generator

`realism-gate mutate` first ships after 1.5.7, so the generator is commit
`b61e18c`, which adds `src/mutate.rs`. The generator never decides detection:
it emits a mutant only when it parses and a structural predicate finds the
defect.

This is the difference from C1: there, validity was "the tool fired", so a
reported recall could not fall below 100%. Here detection is a separate run
of the frozen 1.5.7 binary.

## What was not frozen

- The corpora are public and pinned elsewhere (`eval/corpus.json`,
  `eval/solana-poc-v6/corpus.json`); they are fetched into `.corpus/`, never
  vendored.
- No second labeller read the sample; see `PREREGISTRATION.md`.
