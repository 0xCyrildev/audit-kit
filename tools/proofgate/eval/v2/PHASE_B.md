# v2 Phase B — engineering and testing

Written 2026-12-02. Baseline and after-numbers are in `eval/v2/BASELINE.md`
and below. **Most of B1 was not done.** This file says exactly what was and
was not, so no gap is read as a pass.

## B0 — baseline (PR #77, merged `f7f0613`)

- **Coverage: not measurable.** No installed toolchain (stable 1.95 GNU,
  nightly GNU, nightly MSVC) ships the coverage profiler runtime;
  `cargo llvm-cov` stops with `E0463: can't find crate for
  profiler_builtins`, and `--branch` additionally needs nightly. No coverage
  number is claimed.
- **Mutation (`cargo-mutants` 27.1.0, `9c52586`):** rg-ir 4 caught / 42
  missed / 1 unviable; frontend-sol 31/4/11; frontend-rust 90/55/3;
  frontend-move 72/38/10 (+16 timeouts); frontend-ts 298/144/20 (+10
  timeouts); rg-model shard 1/4 155/212/8 (375 mutants); rg-rules 1246
  **not run**.
- **Tests:** 696 passed on `9c52586`, 710 on `134d051`. Per-crate
  `#[test]` function counts are in the baseline; the brief's figures counted
  `#[test]` inside doc comments (rg-ir is 1 function, not 4).

## B1.1 — kill or justify missed mutants

Done for **rg-ir only** (PR #76, merged `104051f`).

| rg-ir mutants | before | after |
|---|---:|---:|
| caught | 4 | **42** |
| missed | 42 | 3 |
| unviable | 1 | 2 |

The three remaining: two are caught when applied by hand (cargo-mutants
reused a stale build for same-size mutations on this host; 5 tests fail
each), and one is an **equivalent mutant** (`start <= len` can only push the
empty word the final filter removes).

**Not done:** the misses in rg-model (212 in the 1/4 shard), rg-rules (not
run), frontend-rust (55), frontend-move (38), frontend-ts (144), frontend-sol
(4). Each is a real test gap; none is killed or justified here. This is the
largest gap in Phase B.

## B1.2 — rule × language matrix

**Not done.** The matrix would be 68 documented rule/language cells (RG01–RG20
against Solidity, Rust, TypeScript, JavaScript and Move where
`checks_solana`/`checks_move` says so), each needing a true-positive,
near-miss true-negative and adversarial fixture, plus a generator test over
`tests/RULE_MATRIX.md`. That is ~204 fixtures; none were written this round.
The existing `tests/rules.rs` and per-rule fixtures remain the only matrix,
and several cells have no fixture in some language.

## B1.3 — frontend unit tests

**Not done beyond what exists.** No new parser/lowering tests for
macro-generated code, `cfg`'d code, nested modules, unicode identifiers, long
or partial files, invalid UTF-8, `#[should_panic]`, Anchor `describe/it`
nesting, or Move `#[test]`/`#[expected_failure]`. The mutation numbers
(frontend-rust 55 missed, frontend-move 38, frontend-ts 144) show the gap.

## B1.4 — model unit tests

**Partly done.** A1's tests cover RG09 substitution, phase, and the no-change
window (`tests/rg09_state_change.rs`); rg-ir's new tests cover `words`,
`Severity`, `Finding::is_active`, `Expr` helpers, `Contract::function` and
`Function::accepts`. **Not done:** every `PhaseBasis`, every word in
`SETUP_TX_WORDS` in first/middle/last position, baseline detection, and
`Ctx::is_exploit` as a model unit.

## B1.5–B1.10 — integration, property, metamorphic, differential, adversarial, fuzzing

**Not done.** The two proptests added by A1 (state-change insertion silences
RG09; a pure local still fires) are the only new property tests. There is no
new CLI integration matrix over every output format/`--fail-on`/exit code, no
real part-based PoC generator, no metamorphic relation over the corpus
(alpha-renames, setup-word renames, reorders, inline/extract, moves), no
differential harness, no new adversarial cases, and no new fuzz seeds or
time-boxed fuzz runs. The M1 `tests/metamorphic.rs` (7 relations) and
`eval/invariance-v1` (comments and blank lines) are unchanged.

## B1.11 — corpus anomaly review (done for the Solana corpus)

Frozen binary, 45 sources, 460 findings.

| Rule | Findings | Share of corpus | Top-source share | Reviewed | Model labels |
|---|---:|---:|---:|---|---|
| RG08 | 257 | 55.9% | 3.5% | 20 (seeded) | 18 true, 2 false |
| RG18 | 5 | 1.1% | 100% | all 5 | 5 true |
| RG01 | 2 | 0.4% | 50% | all 2 | 2 true |
| RG05 | 2 | 0.4% | 50% | all 2 | 2 true |
| RG17 | 4 | 0.9% | 50% | all 4 | 4 true |
| RG10 | 56 | 12.2% | 30.4% | — | C1 tuning misses reviewed instead |
| RG03 | 19 | 4.1% | 26.3% | — | below the >50% concentration rule |
| RG04 | 3 | 0.7% | 33.3% | — | below the >50% concentration rule |

- **RG08 (18/20, Wilson [0.699, 0.972]).** The count is real: tests that
  print and assert nothing. The two false positives are **top-level scripts**
  (`script (top level)`) that are not tests; the rule reads them as tests.
  This is a new false-positive class, listed, not fixed.
- **RG18 (5/5).** All five are tests whose only assertion is
  `vm.expectRevert(...)`; the rule's consequence holds.
- **RG01/RG05/RG17 (2/2, 2/2, 4/4).** All true by the rule's meaning; tiny
  counts.
- **Rule count moved by >2x:** RG09 693 → 20 on the same corpus, explained by
  A1. No other rule's count was compared to a same-corpus baseline this round
  (the committed `v1.5.4` flags file is a different, much smaller set).

## B2 — phase signals

**Not done.** No `docs/design/phase-signals.md`, no setup-word-dependence
measure beyond the M1 relation, and no implementation. The setup-word
fallback is unchanged.

## B3 — acceptance

No target is set. The honest picture: rg-ir is strong after #76; the four
frontends and rg-model are weak on mutation. Caught as a share of tested
(caught + missed) mutants: frontend-sol 31/35 (89%), frontend-rust 90/145
(62%), frontend-move 72/110 (65%), frontend-ts 298/442 (67%), rg-model
155/367 (42%, 1/4 shard). rg-rules was not measured. Coverage is not
measurable on this host. The rule matrix is absent. These are listed as gaps,
not as passes.
