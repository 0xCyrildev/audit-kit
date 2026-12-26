# v2 baseline — coverage, mutation and test counts

Measured 2026-12-02 on this host. Two commits appear because Phase A landed
between measurements; each row names the commit and command it used. This is
the baseline against which `eval/v2/PHASE_B.md` reports after-numbers.

Toolchain: `cargo +1.95.0-x86_64-pc-windows-gnu` (MSRV 1.95), GNU linker.
`cargo-mutants` 27.1.0, `cargo-llvm-cov` 0.9.1, `cargo-fuzz` 0.13.2,
`cargo-nextest` not installed (not used). One `CARGO_TARGET_DIR` per worktree.

## 1. Coverage — not measurable on this host

Both the stable and a newly installed nightly GNU toolchain lack the coverage
profiler runtime. This is a host/toolchain limitation, not a zero.

```
cargo +1.95.0-x86_64-pc-windows-gnu llvm-cov --workspace --branch --locked --json
  -> error: -Z coverage-options=branch is unstable (stable rejects it)
cargo +1.95.0-x86_64-pc-windows-gnu llvm-cov --workspace --locked --json
  -> error[E0463]: can't find crate for `profiler_builtins`
cargo +nightly-x86_64-pc-windows-gnu llvm-cov --workspace --branch --locked --json
  -> same E0463 (the --branch flag is accepted; the link still needs the runtime)
```

`libprofiler_builtins*` is absent from the sysroot of every installed
toolchain (`1.95.0-x86_64-pc-windows-gnu`, `nightly-x86_64-pc-windows-gnu`,
`nightly-2025-06-23-x86_64-pc-windows-msvc`), and `rustup component list`
offers `llvm-tools` but no profiler runtime. `-C instrument-coverage` cannot
link a binary without it, so **line and branch coverage were not measured**.
No coverage number is claimed. The objective test-quality measure for this
round is mutation, below.

## 2. Mutation — `cargo-mutants` 27.1.0

Per crate, on the commit named, with the crate's own tests:

```
cargo +1.95.0-x86_64-pc-windows-gnu mutants -p CRATE -j N -t 120 \
  --cargo-arg=--package --cargo-arg=CRATE --cargo-arg=--locked -o OUT
```

| Crate | Commit | Mutants | Caught | Missed | Timeout | Unviable |
|---|---|---:|---:|---:|---:|---:|
| rg-ir | `9c52586` | 47 | 4 | 42 | 0 | 1 |
| rg-frontend-sol | `9c52586` | 46 | 31 | 4 | 0 | 11 |
| rg-frontend-rust | `9c52586` | 148 | 90 | 55 | 0 | 3 |
| rg-frontend-move | `9c52586` | 136 | 72 | 38 | 16 | 10 |
| rg-frontend-ts | `9c52586` | 472 | 298 | 144 | 10 | 20 |
| rg-model (shard 1/4) | `9c52586` | 375 | 155 | 212 | 0 | 8 |
| rg-rules | — | 1246 not run | — | — | — | — |
| rg-program | — | 732 not run | — | — | — | — |
| rg-exec | — | 172 not run | — | — | — | — |
| rg-render | — | 191 not run | — | — | — | — |

- `rg-model` is a **1/4 shard** (`--shard 1/4`), not a rate for the crate.
  `rg-rules` was **not run**: 1246 mutants at the observed build/test cost did
  not fit this session. Both are listed as not done, not as zero.
- The frontends are complete runs. `rg-frontend-move`'s 16 timeouts are
  mutations that make a test loop; they are counted separately by
  cargo-mutants, not as caught or missed.
- **Measurement caveat:** on this host cargo-mutants occasionally reused a
  stale build for a same-size mutation and reported it as missed. Each
  remaining `rg-ir` miss was re-run by hand: two are caught (5 tests fail
  each) and one is an equivalent mutant (`start <= len` can only push the
  empty word the final filter removes). See the `test/rg-ir-mutation-kills`
  PR. The other crates' numbers are cargo-mutants' raw output; a stale miss
  can only inflate "missed", not "caught".

## 3. Test counts

Two counts are given because they differ: `#[test]` **functions** (grep for a
line starting with `#[test]`) and the number of **compiled tests** reported by
`cargo test` across the whole workspace. The brief's figures (rg-model 91,
rg-frontend-move 5, rg-frontend-sol 7, rg-ir 4) came from a raw substring
grep that also counts `#[test]` inside doc comments and attributes of
non-test items; the function counts below are the stricter measure.

| Crate | `#[test]` functions | Compiled (workspace run) |
|---|---:|---:|
| rg-ir | 1 | — |
| rg-frontend-sol | 7 | — |
| rg-frontend-rust | 13 | — |
| rg-frontend-ts | 21 | — |
| rg-frontend-move | 3 | — |
| rg-program | 65 | — |
| rg-model | 89 | — |
| rg-rules | 18 | — |
| rg-exec | 28 | — |
| rg-render | 10 | — |
| root `src/` | 61 | — |
| `tests/` | 428 | — |

Whole workspace on `9c52586`: **696 passed, 0 failed, 0 ignored**.
Whole workspace on `134d051` (Phase A merged): **710 passed, 0 failed, 0
ignored**. The per-crate compiled split is not printed by `cargo test` in one
run; the function counts are the per-crate measure in this table.

## 4. How to reproduce

```
cargo +1.95.0-x86_64-pc-windows-gnu test --locked --no-fail-fast
cargo +1.95.0-x86_64-pc-windows-gnu mutants -p rg-ir -j 2 -t 120 \
  --cargo-arg=--package --cargo-arg=rg-ir --cargo-arg=--locked
cargo +1.95.0-x86_64-pc-windows-gnu llvm-cov --workspace --branch --locked --json
```
