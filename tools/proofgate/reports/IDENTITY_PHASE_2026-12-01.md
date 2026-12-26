# Identity and phase model (Part A)

Branch `p4/identity-phase`, based on `origin/main` (`5888284`). Local only:
**not pushed, no PR** — that is a Yura gate. Written 2026-12-01
(Europe/Budapest).

## What the prompt asked, and what the tree already held

The prompt (`PROMPT-IDENTITY-PHASE-V6-2026-11-30.md`, Part A) was written
against an older tree. On `origin/main` at `5888284`:

- **A2 (the identity/authority graph) is already implemented.** The model
  carries `Binding`, `BindingStatus`, `BindingBasis` (`Declared`, `Grant`,
  `ConfiguredByOther`, `AttackerIdentity`, `AttackerOwned`, `DefaultSigner`,
  `Generated`, `HeldWithoutRole`, `NoOrigin`) and binds every signer of every
  step (`bind_signers`, `bind`). The F1 binding suite
  (`tests/f1_binding.rs`, 26 tests) is green on `origin/main`.
- **`p3/precision-fixes` is already merged.** `origin/main`'s tree is
  byte-identical to `p3/precision-fixes` (`git diff 5888284 07954ad` is empty),
  so Part A does not redo RG09/RG10/RG04/RG06.
- **The phase logic was split**, exactly as the prompt describes: the model had
  a data-dependency window, and `rules.rs` kept its own `first_exploit_step`,
  `step_says_setup`, `says_setup`, `find_exploit_start`, `instruction_words`
  and `SETUP_TX_WORDS`, and compared op indices.

So Part A reduced to: give the model a public phase API (A1), centralise the
setup-word fallback (A1), rewire the rules onto the model (A3), delete the
rule-level duplicates (A4), and add the evidence test (A5). A2 needed no new
work beyond wiring the existing binding graph into the rule queries, which it
already was.

## A1 — the phase API

`crates/rg-model/src/exploit/mod.rs`:

- `TestModel` now stores the window and position start it computes
  (`window: Option<(usize, usize)>`, `position_start: Option<usize>`), both
  `#[serde(skip)]` so `--dump-model` is unchanged.
- `TestModel::phase_at(op) -> (Phase, PhaseBasis)`. A step reports its own
  phase; a non-step op inherits the phase of the step that encloses it (a write
  belongs to the transaction before it, an assertion reads the state that
  transaction left); an op before the first step falls back to the window and
  position rules.
- `TestModel::op_is_exploit(op) -> bool` — `phase_at(op).0 == Phase::Exploit`.
  `Phase::Check` is **not** exploit.
- `TestModel::exploit_transactions()` — the exploit-phase transaction steps,
  the attack window RG10 needs.
- `TestModel::enclosing_step(op)`.
- **The setup-word fallback moved into the model.** `says_setup_words(entry_point,
  instruction_text)` and `SETUP_TX_WORDS` are now in the model, and
  `finish_step` applies it: a step whose own resolved name says it builds the
  world (`init`, `create`, `fund`, `update config/max/operator`, …) is `Setup`
  even when the position rule called it the exploit start.

## A3/A4 — the rules use the model; the duplicates are gone

`crates/rg-rules/src/solana/rules.rs`:

- Deleted: `Ctx::first_exploit_step`, `Ctx::step_says_setup`, `says_setup`,
  `find_exploit_start`, the `exploit_start` field, the rule-level
  `SETUP_TX_WORDS`, and `instruction_words` (its last user was `says_setup`).
- `Ctx::txs` is now `Vec<Tx>` with only `op` and `signers`: the one remaining
  question that is not a phase question is RG01's grant timing ("who signs the
  first transaction at or after the grant").
- `Ctx::is_exploit(i)` delegates to `model.op_is_exploit(i)`. It keeps one
  private, documented shim: when the model has **no** exploit step at all (a
  TypeScript assertion-only test whose every step is module-level provider
  setup), it reproduces the trace boundary (`!op.in_setup_helper`). This is the
  `tests/typescript.rs` RG09 doc case, which needs a rule to fire on a test the
  model cannot place; the shim is the only compatibility path and it is
  documented in place.
- RG01: unchanged in behaviour. A grant signed by a role holder still fires;
  the L19-vs-F1 disagreement is an adjudication, not a code change (see below).
- RG02: filters on `step.phase == Phase::Exploit`, `required_authority` gate,
  the binding (`is_bound` when the program model resolved the entry point), and
  `!attacker_owned`. The setup-word check is gone because the model already
  applied it.
- RG03: same, on the identity graph (`env.privileged`, `class_of`) plus the
  `ProgramModel` binding basis.
- RG04/RG06: use `ctx.is_exploit(op)` for the write's phase; the owner and
  assertion conditions from `p3` are unchanged.
- RG10: the attack window is `model.exploit_transactions()`; if the model has
  none, the trace transactions (a bare `svm.send_transaction(tx)` the model
  cannot place). Jupiter Lend L-07 stays a rubric question; no special case.
- RG08/RG09: use `ctx.is_exploit` for assertion scope.

## The phase/identity table (evidence)

`tests/phase_identity.rs` (12 tests), run against the model the binary builds
(`solana::dump_model`), not a re-implementation:

| Fixture | Step (entry point) | Phase | Basis |
|---|---|---|---|
| `regression/RG01_exploit_grant.rs` | `init` | setup | position |
| | `set_operator` | exploit | position |
| | `collect_fees` | exploit | position |
| `regression/RG01_exploit_grant.ts` | `initialize` | setup | position |
| | `pause_protocol` | exploit | position |
| | `set_operator` | exploit | position |
| `rust_shared/exploit.rs` | `setup()` | setup | data dependency |
| | `pause` (test 1 only) | exploit | — |

Asserted by the test:

- `the_phase_table_of_the_rg01_exploit_grant_fixtures` — both fixtures.
- `a_non_step_op_inherits_the_phase_of_the_step_that_encloses_it` — ops between
  `init` and `set_operator` are setup; an op after `set_operator` is exploit.
- `a_setup_helper_transaction_is_setup_whatever_its_position` — `setup()` is
  setup in both tests; every step agrees with `phase_at` / `op_is_exploit`.
- `check_after_the_measured_window_is_not_the_exploit` — a step after the
  measured window is `Phase::Check` and `!op_is_exploit`.
- `the_setup_word_fallback_is_the_model_that_decides_it` — a `fund_attacker_ix`
  step inside the window is setup.
- `the_identity_graph_records_who_each_signer_is` — the attacker is the
  attacker; the loaded admin's binding is decided.
- `every_step_phase_agrees_with_phase_at` — for five fixtures, `phase_at` and
  `op_is_exploit` agree with every step.
- `the_serialised_model_still_has_the_same_schema` — `--dump-model` keeps
  `realism-gate.exploit-model/v1`; the internal window/position do not leak.

## The F1 binding result

`cargo test --test f1_binding` — **26 passed, 0 failed**. The pre-registered
binding contract holds; nothing in it was weakened to satisfy a label. The
binding graph (A2) is unchanged.

## A5 — the three disputed cases (recorded, not changed)

| Case | Rule | L19 label | F1 contract | Current default |
|---|---|---|---|---|
| arena-45 `setOperator` grant | RG01 | FP ("the grant is the exploit") | must fire | **RG01 fires** |
| arena-45 wallet-admin `pause` | RG03 | FP ("the pause is setup") | must fire | **RG03 fires** |
| jupiter L-07 reserve | RG10 | FP (absolute threshold) | not covered by F1 | **RG10 fires** |

- `arena_45_setoperator_grant_is_recorded_as_an_adjudication_not_changed`
- `arena_45_wallet_admin_pause_is_recorded_as_an_adjudication_not_changed`
- `jupiter_l07_reserve_is_recorded_as_a_rubric_question_not_changed`

The lavarage 26/28 shape is the clean case:
`a_precondition_read_between_setup_and_the_exploit_is_a_baseline` — RG10 stays
silent when a read precedes the first exploit transaction.

**These are Yura's decisions.** The default output on the three disputed cases
is unchanged. The adjudication table is written for the gate; it is not coded
away.

## Verification

Toolchain: `cargo +1.95.0-x86_64-pc-windows-gnu`, `CARGO_BUILD_JOBS=2`, `-j 2`,
a private target dir (`_p4-target`) because a concurrent session was building
`release/1.5.4` into the shared target dir.

```
cargo +1.95.0-x86_64-pc-windows-gnu test --locked --workspace -j 2
cargo +1.95.0-x86_64-pc-windows-gnu clippy --all-targets --all-features -- -D warnings
cargo +1.95.0-x86_64-pc-windows-gnu fmt --all -- --check
```

- Full workspace: all suites green (`tests/phase_identity.rs` 12; `f1_binding`
  26; `rules` 52; `p1c_fixes` 24; `exploit_model` 19; `golden` 2; `rust` 19;
  `typescript` 16; and the rest).
- Golden: byte-identical. The rewiring changed no measured output, so the
  manifest was **not** regenerated.
- Clippy and fmt: clean.

## Remaining ambiguities (for the gate)

1. The `is_exploit` shim for a no-transaction TypeScript assertion-only test.
   It is the only test shape where the model has no placement; documented and
   private. A cleaner model would give such a test an implicit exploit phase.
2. The three L19-vs-F1 disputes above are product decisions, not code.
3. A2 was already present; the identity graph is consumed, not rebuilt. The
   `tests/f1_binding.rs` contract is what pins it, and it is green.

## Files changed

- `crates/rg-model/src/exploit/mod.rs` — phase API, stored window/position,
  centralised `says_setup_words`.
- `crates/rg-rules/src/solana/rules.rs` — rules rewired onto the model; the
  rule-level phase helpers deleted.
- `tests/phase_identity.rs` — new: the phase/identity evidence and the
  adjudication/rubric records.
