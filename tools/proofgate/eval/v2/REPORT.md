# v2 final report

Written 2026-12-02 by the implementing agent. This is the end-of-run report the
v2 brief asks for. It states what was done, what was measured, and plainly
what was not. Phase A, B0, C0 and C1 are merged or open; most of B1, all of
B2, C2's new corpora and C3 were not done; C4 stopped at its checkpoint.

Base: `main` at `f7f0613`. Frozen tool for Phase C: commit `134d051`, binary
sha256 `96ffbcf94a0524f1939d7bcf247e2cac3e7f15081399641214baffe4dd4d1fc7`.

## 1. PRs

| PR | Title | Merged as | What it fixed | New tests |
|---|---|---|---|---|
| [#71](https://github.com/KhomDev/realism-gate/pull/71) | `fix(cli): compare policy paths case-insensitively on Windows` | `1d208e6` | policy file inside the repo accepted when the cwd casing differed | 2 unit tests |
| [#73](https://github.com/KhomDev/realism-gate/pull/73) | `fix(rules): RG09 must not substitute a snapshot taken before a state change` | `b48fa22` | 669 RG09 false positives in one source | 11 integration/property tests, 4 fixtures, 1 rules case |
| [#72](https://github.com/KhomDev/realism-gate/pull/72) | `docs(eval): Correction (v2) sections` | `dd16bd7` | M1's synthetic "recall", held-out labels and outcome numbers withdrawn | — |
| [#74](https://github.com/KhomDev/realism-gate/pull/74) | `fix(eval): honour only_new_vs in the end-to-end corpus run` | `6436a62`, `134d051` | "later" counted 944 files instead of 70 | — |
| [#75](https://github.com/KhomDev/realism-gate/pull/75) | `eval(v2): pre-register mutation recall, corpus runs and invariance` | `8d60eb3` | C0 freeze before any result | — |
| [#76](https://github.com/KhomDev/realism-gate/pull/76) | `test(rg-ir): kill 42 of the 47 cargo-mutants in rg-ir` | `104051f` | rg-ir had one test | 18 unit tests |
| [#77](https://github.com/KhomDev/realism-gate/pull/77) | `eval(v2): baseline coverage, mutation and test counts` | `f7f0613` | B0 baseline | — |
| [#78](https://github.com/KhomDev/realism-gate/pull/78) | `eval(v2): mutation recall over real PoCs (tuning and held-out)` | `697766f` | C1, the real measurement | generator + results |

All checks were green before each merge (22/22 on the observed runs). No tag,
release, crates.io publish or `v1` move.

## 2. Defects

| # | Class | Found by | New? | Status |
|---|---|---|---|---|
| D1 | (b) false positive | M1 corpus anomaly; reproduced on `v16_cu.rs:3489` | pre-existing (1.5.4) | **fixed** (#73) |
| D2 | (e) harness contract | reading `e2e-v1/run.py` against `corpus.py` | pre-existing (M1) | **fixed** (#74) |
| D3 | (e) security contract | the golden test failing on this host | pre-existing | **fixed** (#71) |
| D4 | (b) false positive | model-labelled review of the 20 RG09 findings after A1 | **new** | not fixed |
| D5 | (b) false positive | B1.11 RG08 sample | **new** | not fixed |
| D6 | (c) false negative | C1 tuning mutants | **new** (latent) | not fixed; maintainer decision |
| D7 | measurement | cargo-mutants stale build | environment | handled by hand re-runs |

- **D1** RG09 called a snapshot taken before a transaction a tautology. The
  1.5.4 substitution is now limited to constants or a window with no
  state-changing op.
- **D2** `only_new_vs` was ignored by the e2e runner; the "later" row was the
  whole checkout. Corrected row: 70 files / 8 findings, not 944 / 665.
- **D3** `--declaration`/`--config` inside the repo were accepted when the
  process cwd used a different path casing (`desktop` vs `Desktop`), bypassing
  the policy containment check. Fixed and pinned.
- **D4** `let failed; try { ... } catch { failed = true }; assert.isTrue(failed)`
  is reported as "cannot fail"; it fails when the call succeeds. The IR
  flattens branches, so `failed` looks like a single constant assignment.
  Evidence: finding 19 of 20 in the A1 review.
- **D5** RG08 reports top-level setup scripts (`script (top level)`) as tests
  with no assertion. 2 of 20 sampled. Evidence: `solve.ts`, `01setup_oapp.ts`.
- **D6** RG10 loses a post-attack measurement that is computed inside an
  arithmetic expression. 6 of 7 tuning misses keep a measurement read but
  raise no RG10; held-out RG10 is 0/8 (Rust), 0/3 (TypeScript), 7/12
  (Solidity). This is the strongest false-negative lead in the round.

## 3. Baseline vs after

| Measure | Before | After |
|---|---|---|
| Whole-workspace tests | 696 (`9c52586`) | **728** (`f7f0613`) |
| rg-ir mutants caught / tested | 4 / 47 | **42 / 47** (2 caught by hand, 1 equivalent) |
| frontend-sol caught / tested | 31 / 35 | unchanged |
| frontend-rust caught / tested | 90 / 145 | unchanged |
| frontend-move caught / tested | 72 / 110 (+16 timeout) | unchanged |
| frontend-ts caught / tested | 298 / 442 (+10 timeout) | unchanged |
| rg-model caught / tested (1/4 shard) | 155 / 367 | unchanged |
| rg-rules | not run (1246 mutants) | not run |
| Line/branch coverage | not measurable | not measurable |
| Rule × language matrix | absent | **absent** (not done) |
| Metamorphic violations | 0 in M1's 2 relations | **not re-measured** |
| Fuzz | no new seeds/time box | **not done** |

Coverage is blocked on this host: no installed toolchain ships
`profiler_builtins`, and `cargo-llvm-cov --branch` also needs nightly. No
coverage number is claimed. Mutation is the objective measure.

## 4. Numbers

Frozen commit `134d051`; binary sha256
`96ffbcf94a0524f1939d7bcf247e2cac3e7f15081399641214baffe4dd4d1fc7`.

### 4.1 C1 mutation recall (model-generated mutants over real PoCs)

Tuning / held-out, detected / valid, Wilson 95% (`z = 1.959964`):

| Rule | Language | Tuning | Held-out |
|---|---|---|---|
| RG08 | solidity | 12/12 [0.758, 1.000] | 12/12 [0.758, 1.000] |
| RG08 | rust | 11/11 [0.741, 1.000] | 7/12 [0.320, 0.807] |
| RG08 | typescript | 7/7 [0.646, 1.000] | 6/7 [0.487, 0.974] |
| RG08 | move | 0/0 | 1/1 [0.207, 1.000] |
| RG09 | solidity | 11/12 [0.646, 0.985] | 11/12 [0.646, 0.985] |
| RG09 | rust | 12/12 [0.758, 1.000] | 8/12 [0.391, 0.862] |
| RG09 | typescript | 10/12 [0.552, 0.953] | 9/12 [0.468, 0.911] |
| RG10 | solidity | 5/12 [0.193, 0.680] | 7/12 [0.320, 0.807] |
| RG10 | rust | 0/2 count | 0/8 [0.000, 0.324] |
| RG10 | typescript | 0/3 count | 0/3 count |
| RG11 | solidity | 12/12 [0.758, 1.000] | 12/12 [0.758, 1.000] |

Cells with fewer than 10 valid mutants are counts. Pre-registration §5
failures (held-out Wilson lower bound < 0.50): RG08/rust, RG09/rust,
RG09/typescript, RG10/solidity, RG10/rust, RG10/typescript.

Reproduce: `python eval/v2/recall.py --binary <binary> --out
eval/v2/recall/results-tuning.json --md eval/v2/recall/results-tuning.md
--split tuning` (and `held-out`); `--check` reproduces both.

### 4.2 RG09 after A1 (model labels)

19/20 true, Wilson [0.764, 0.991]. The one false positive is D4.

### 4.3 Corpus counts (frozen binary)

in_sample 891 files / 658 findings; later 70 / 8; fresh 57 / 64; Solana 45
sources / 460 findings (RG09 20, down from 693). Reproduce:
`python eval/e2e-v1/run.py <binary> eval/e2e-v1/results.json
eval/e2e-v1/results.md --check`.

### 4.4 Anomaly samples (model labels)

RG08 18/20 [0.699, 0.972]; RG18 5/5 [0.566, 1.000]; RG01 2/2 [0.342, 1.000];
RG05 2/2; RG17 4/4.

## 5. Anomalies reviewed

- **RG08 = 55.9% of the Solana corpus.** Top source 3.5%. Sample 20: 18 true
  (prints but does not assert), 2 false (top-level scripts). Count is real;
  the script shape is D5.
- **RG18 = 100% in one source.** All five are revert-only assertions; true.
- **RG01 / RG05 / RG17 at 50% top-source share.** All findings reviewed; true.
- **RG03 26.3%, RG04 33.3%, RG10 30.4% top-source.** Below the >50% rule; RG10
  is covered by the C1 misses instead.
- **RG09 693 → 20.** Explained by A1; no other same-corpus >2x comparison was
  made (the committed 1.5.4 flags file is a different, smaller set).

## 6. Open maintainer decisions

1. **RG10 inline read (D6).** Fixing it changes RG10's findings on real PoCs.
   Evidence for: 6/7 tuning misses keep the read; 0/8 held-out Rust. Evidence
   against: it is a rule-model change that needs its own failing test and a
   fresh freeze. Not changed without approval.
2. **RG09 catch-branch constant (D4).** Needs a frontend branch marker; small
   false-positive class.
3. **RG08 top-level scripts (D5).** Do scripts count as tests? If not, the
   rule should exclude them.
4. **C4.** Written approval to run the attribution over the restricted archives
   and then the per-PoC comparison. The session's permission gate blocked the
   run; see `outcome-study/V2_FEASIBILITY.md` (restricted).
5. **Coverage.** Run `cargo llvm-cov --branch` in Linux CI (where
   `profiler_builtins` ships) if a coverage number is required.

## 7. What was not done or could not be verified

- **B1.2 rule × language matrix:** absent (~204 fixtures).
- **B1.3 frontend tests:** no new parser/lowering tests.
- **B1.4 model tests:** no `PhaseBasis`/`SETUP_TX_WORDS`/`is_exploit` tests.
- **B1.5 integration tests:** no output-format/`--fail-on`/MCP matrix.
- **B1.6 property tests:** only A1's two.
- **B1.7 metamorphic:** not re-run over the corpus; M1's 7 relations unchanged.
- **B1.8 differential:** none.
- **B1.9 adversarial:** none new.
- **B1.10 fuzzing:** no new seeds, no time-boxed runs.
- **B1.1 (rest):** only rg-ir's mutants are killed/justified. rg-model (212
  missed in a 1/4 shard), rg-rules (not run), and the frontends' misses are
  open.
- **B2 phase signals:** design doc and implementation absent.
- **C2:** no new public corpora; only the pinned ones. Concentration is
  reported for the Solana corpus; Solidity concentration was not computed.
- **C3:** no 50-file-per-corpus invariance run.
- **C4:** blocked at the checkpoint; no v2 attribution, hand-audit or
  contrast group.
- **Coverage:** not measurable on this host; no number.
- **Mutation:** rg-rules, rg-program, rg-exec, rg-render not run. The
  cargo-mutants stale-build caveat means "missed" may be overstated; the
  rg-ir misses were hand-checked, the rest were not.
- **Test counts:** per-crate *compiled* counts are not available; the table
  uses `#[test]` functions and whole-workspace totals.

A short list was expected here; this one is long because most of B1 was not
done. That is the run's result.
