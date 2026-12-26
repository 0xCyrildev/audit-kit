# v2 Phase A — fix the known defects first

Written 2026-12-02. Base: `main` at `f7f0613` (after the Phase A, B0, C0 and
rg-ir test PRs). Every number below states its binary and command.

## PRs

| PR | Title | Merged as | What it fixed | New tests |
|---|---|---|---|---|
| [#71](https://github.com/KhomDev/realism-gate/pull/71) | `fix(cli): compare policy paths case-insensitively on Windows` | `1d208e6` | a policy file inside the repo was accepted when the cwd casing differed (pre-existing security defect found while running the gate) | `policy_path_tests` (2) |
| [#73](https://github.com/KhomDev/realism-gate/pull/73) | `fix(rules): RG09 must not substitute a snapshot taken before a state change` | `b48fa22` | A1: 669 RG09 false positives in one source | `tests/rg09_state_change.rs` (11), 4 fixtures, `rules.rs` case |
| [#72](https://github.com/KhomDev/realism-gate/pull/72) | `docs(eval): Correction (v2) sections for the M1 report and mutation README` | `dd16bd7` | A3: withdraws the synthetic "recall", the held-out labels and the outcome numbers | — |
| [#74](https://github.com/KhomDev/realism-gate/pull/74) | `fix(eval): honour only_new_vs in the end-to-end corpus run` | `6436a62`, `134d051` | A2: the "later" row counted 944 files instead of 70 | — |

Each PR merged only after all 22 checks were green. No tag, release, crate
publish or `v1` move was made.

## A1 — RG09 snapshot false positive

**Defect.** The 1.5.4 change "a local assigned the same expression is compared
as that expression" resolved a local to its initializer's text without asking
whether state could change in between. The common Solana assertion

```rust
let market_before = svm.get_account(&market).unwrap();
send(&mut svm, ix, &[&attacker]);
assert_eq!(svm.get_account(&market).unwrap(), market_before);
```

was reported as "both sides are `svm.get_account(&market).unwrap()`". It can
fail: it is the check that a rejected transaction left state unchanged.
Reproduced on the corpus at
`programs/percolator-prog/tests/v16_cu.rs:3489` and in a 20-line synthetic
file.

**Fix.** A local is substituted only when (a) its initializer is a
compile-time constant, or (b) no state-changing op lies between the binding
and the assertion. Calls belonging to the binding or the assertion itself are
not state changes; every other call is, conservatively. Solidity's RG09 did
not have the substitution; a good fixture pins that.

**Corpus counts, before → after** (frozen binary `96ffbcf9…`, command
`realism-gate check DIR --no-declaration --no-config --format json`):

| Corpus | findings before → after | RG09 before → after |
|---|---:|---:|
| in_sample (891 files) | 658 → 658 | 0 → 0 |
| later (70 new files) | 8 → 8 | 0 → 0 |
| fresh (57 files) | 64 → 64 | 0 → 0 |
| solana-poc-v6 (45 sources) | 1133 → 460 | 693 → 20 |
| — of which the percolator source | 788 → 123 | 669 → 4 |

The percolator file alone went from 143 RG09 findings to 1.

**Model-labelled review of the 20 RG09 findings after the fix** (all of them;
fewer than 30 exist). Seeded order `rg-v2-rg09-after-2026-12-02`.

| # | Finding | Label | Reason |
|---|---|---|---|
| 1, 4, 5, 6, 13, 14, 16, 17, 18, 20 | `assert.ok(true, ...)` / `assert.isTrue(true, ...)` | true | literal `true` |
| 2 | `expect(MIN_OUTPUT_AMOUNT).to.equal(1000)` with `const MIN_OUTPUT_AMOUNT = 1000` | true | the test's own constant |
| 3, 15 | `assert!(buggy_accepts)` with `let buggy_accepts = true` | true | the test's own constant |
| 7, 8 | `assert_eq!(secure_k, correct_k)`, both computed from literals | true | the test's own arithmetic |
| 9, 10, 12 | `assert_eq!(dust, 0)`, `delta_dust`, `dust_before == dust_after`, all literals/local zeros | true | the test's own constants |
| 11 | `assert_ne!(per_leg_rounded, round_once)`, both constants (47618 vs 47619) | true | the test checks its own arithmetic, not the program |
| **19** | `let failed; try { ... } catch { failed = true }; assert.isTrue(failed, ...)` | **false** | `failed` is assigned only in `catch`; the assertion fails when the call succeeds |

19/20 true, Wilson 95% `[0.764, 0.991]`; model labels, not human labels.

**New defect found by that review (not fixed, listed).** Finding 19 is a
RG09 false positive of a different class: a local with a single assignment
inside a `catch` branch is treated as a constant. The IR flattens branches,
so the fix needs a frontend branch/declaration marker; it is not a severity or
meaning change and is left as a maintainer decision.

## A2 — `only_new_vs`

`eval/e2e-v1/run.py` passed the whole checkout to the checker. The corrected
row, next to the old one (post-A1 binary, `--check` reproduces):

| later | old | corrected |
|---|---:|---:|
| files | 944 | 70 |
| suites | 922 | 70 |
| tests | 948 | 79 |
| parse errors | 2 | 0 |
| findings | 665 | 8 |

`in_sample` (891/658) and `fresh` (57/64) are unchanged.

## A3 — report corrections

`eval/M1_REPORT.md` and `eval/recall-mutation-v1/README.md` now begin with a
dated **Corrections (v2)** section. It records that the 14 cases are a
synthetic regression suite (not recall), withdraws the "held-out" labels and
the outcome-study numbers 21/22 and 3/7 (folder union, 13/95 PoC ids,
title-matched "exact", approval not waited for), and marks D1/D2 as
pre-existing `#[ignore]`d cases.

## The gate on this host

`cargo test --locked --no-fail-fast` on main before Phase A: **696 passed, 0
failed, 0 ignored** only when the checkout is entered with the on-disk casing.
Entered as `desktop` instead of `Desktop`, the golden manifest's declaration
cases failed: `is_inside` compared paths case-sensitively, so a
`realism.yaml` inside the repo was accepted. That is the defect #71 fixes; it
is class (e), pre-existing, and would have blocked every PR on this host.
