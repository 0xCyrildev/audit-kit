# Workspace mutation baseline, 2026-12-02

`cargo-mutants` 27.1.0 on the MSRV toolchain `1.95.0-x86_64-pc-windows-gnu`,
per crate, with the crate's own test target (`--cargo-arg=--package
--cargo-arg=CRATE --cargo-arg=--locked`, `-t 120`). A mutant that survives is
a review lead; it is not a failed build. The commit measured is the one that
adds this file.

**Method caveat.** These runs test only the crate's own unit tests. Most rule
behaviour is tested from the root integration tests (`tests/rules.rs`,
`tests/rust.rs`, `tests/typescript.rs`), which a `-p CRATE` run does not
execute. The survival rate below is therefore an **upper bound** on the
crate's mutation score, not the score the project's own CI would see. The
`mutants-in-diff` job (`mutants.yml`) uses `--test-workspace=true` for exactly
this reason.

## Commands

```sh
# rg-rules, eight shards (shard k < n)
for k in 0 1 2 3 4 5 6 7; do
  CARGO_TARGET_DIR=target/mut-s$k \
    cargo +1.95.0-x86_64-pc-windows-gnu mutants -p rg-rules --shard $k/8 \
      -j 2 -t 120 --cargo-arg=--locked -o mutants/rules-s$k
done

# rg-model, the remaining shards of four; rg-exec and rg-render complete
CARGO_TARGET_DIR=target/mut-m2 cargo +1.95.0-x86_64-pc-windows-gnu mutants \
  -p rg-model --shard 2/4 -j 2 -t 120 --cargo-arg=--locked -o mutants/model-s2
# ... likewise 3/4 and 4/4
CARGO_TARGET_DIR=target/mut-e cargo +1.95.0-x86_64-pc-windows-gnu mutants \
  -p rg-exec -j 2 -t 120 --cargo-arg=--locked -o mutants/exec
CARGO_TARGET_DIR=target/mut-r cargo +1.95.0-x86_64-pc-windows-gnu mutants \
  -p rg-render -j 2 -t 120 --cargo-arg=--locked -o mutants/render

python eval/mutation/summary.py mutants/rules-s*   # table and the missed list
```

## rg-rules (complete, 8 shards)

| Shard | caught | missed | timeout | unviable |
|---|---:|---:|---:|---:|
| `mutants/rules-s0` | 11 | 128 | 0 | 19 |
| `mutants/rules-s1` | 0 | 151 | 0 | 7 |
| `mutants/rules-s2` | 32 | 105 | 0 | 21 |
| `mutants/rules-s3` | 24 | 127 | 0 | 7 |
| `mutants/rules-s4` | 12 | 142 | 0 | 4 |
| `mutants/rules-s5` | 0 | 150 | 0 | 8 |
| `mutants/rules-s6` | 0 | 149 | 0 | 9 |
| `mutants/rules-s7` | 57 | 97 | 0 | 4 |
| **total** | **136** | **1049** | **0** | **79** |

Survival rate: **1049 / 1185 = 88.5%** over the 1185 mutants that produced an
outcome. Shard 1, 5 and 6 caught nothing: every mutant in those shards is in
code with no crate-level test. That is the upper-bound caveat above, not a
claim that the rules are untested.

### Kill or justify, first pass

The rule's meaning lives in constant evaluation, phase and identity. The first
missed mutants killed by a new test (commit with this file):

| Function | Surviving mutants | New test |
|---|---|---|
| `drives_harness` (`solana/rules.rs`) | 3 (`\|\|`→`&&`, `==`→`!=`) | `phase_and_tautology_tests`: a harness event alone, a direct Rust program call alone, and a TypeScript direct call with no harness event |
| `tautology_of_condition` (`solana/rules.rs`) | 1 (delete `Lit(false)`) | `a_deliberate_false_assertion_is_not_reported_as_a_tautology` |
| `const_value` (`solana/rules.rs`) | division guard (`!=`→`==`, `!=`→`false`) | `a_constant_division_is_evaluated` |
| `says_setup_words` (`rg-model/exploit`) | every `SETUP_TX_WORDS` entry | `every_setup_word_is_recognised_in_every_position` |

The remaining 1040 survivors are recorded, not justified individually. The
`summary.py` output lists each one with its file, line and mutation; the next
pass works through them from the top of the list.

## Other crates

`rg-ir` was measured in the v2
baseline (42 of 47 caught after PR #76); the four frontends were complete there
too. `rg-program` is the largest remaining crate (732 mutants listed).

| Crate | Status |
|---|---|
| `rg-ir` | v2: 42/47 caught, 1 equivalent |
| `rg-frontend-sol` | v2: 31/35 |
| `rg-frontend-rust` | v2: 90/145 |
| `rg-frontend-move` | v2: 72/110 (+16 timeout) |
| `rg-frontend-ts` | v2: 298/442 (+10 timeout) |
| `rg-model` | shard 1/4 in v2; shards 2-3 started and were stopped under time pressure (19 and 20 outcomes), shard 4 not run; not claimed |
| `rg-rules` | this file |
| `rg-program` | not run in this pass; 732 listed |
| `rg-exec` | complete: 172 tested, 102 caught, 56 missed, 14 unviable (64.6% caught) |
| `rg-render` | partial: 35 outcomes before the run was stopped; not claimed |

## cargo-mutants on the R4 pull requests (R5 A4, 2026-12-03)

The R4 gate packet said the weekly `cargo-mutants` job was "still pending" on
PRs #80, #81, #82 and #84. It never finished: on all four runs the full
`cargo-mutants` job was **cancelled**, and only the fast `mutants (in diff)`
job completed (success). There is therefore **no CI mutation outcome** from
those runs to record — not a pass, not a survival count.

| Run | Branch | `mutants (in diff)` | `cargo-mutants` |
|---|---|---|---|
| 46976662779 | `r4/harness-correctness` (#80) | success | **cancelled** |
| 46976672495 | `r4/release-prep` (#81) | success | **cancelled** |
| 46978173423 | `r4/c3-blindspot-findings` (#82) | success | **cancelled** |
| 46980280658 | `release/1.5.8` (#84) | success | **cancelled** |

The per-PR "in diff" job also did not exercise the two modules this round
cares about: #80 changed `src/mutate.rs` and `rg_rules::solana::gate`, and the
`in-diff` job mutates only the diff's Rust, so a cancelled full run leaves
them unmeasured by CI. The outcomes used in this round are the local
`cargo-mutants` runs above, which are what `generator` and `gate` are judged
against.

### `rg_rules::solana::gate` — every mutant killed

`cargo-mutants` 27.1.0 on `crates/rg-rules/src/solana/mod.rs` (the gate,
`check_test`, `is_setup_for_later_tests`, `gate_with_trace`, `Gate::reason`,
`suites`, `dump_model`), with `--test-workspace=true` so the root integration
tests run against the mutated crate:

```sh
cargo +1.95.0-x86_64-pc-windows-gnu mutants -p rg-rules \
  --file crates/rg-rules/src/solana/mod.rs --test-workspace=true \
  -j 4 -t 400 --cargo-arg=--locked -o mutants/gate-r5b
```

Result: **0 missed, 0 timeout**. 12 caught, 8 unviable (the `Default::default()`
replacements of `check_test`/`gate_with_trace`/`dump_model`/`Gate` that do not
type-check). The 12 caught:

```
suites: vec![]                        | suites: == -> != (all 3) | suites: && -> ||
is_setup_for_later_tests -> true      | is_setup_for_later_tests -> false
is_setup_for_later_tests && -> ||     | is_setup_for_later_tests == -> !=
check_test: != -> ==
Gate::reason -> None | -> Some("") | -> Some("xyzzy")
```

Killed by the root tests because they exercise the gate end to end:
`a_setup_test_that_later_tests_build_on_is_their_setup`,
`a_test_that_drives_no_harness_is_reported_with_its_reason` (`tests/typescript.rs`,
which read the `skipped` reason), the whole Solana suite in `tests/rust.rs` and
`tests/typescript.rs` (which iterates `suites`), and `src/mutate.rs`'s
`the_gate_refuses_a_setup_test_and_edits_nothing_in_it`.

### `src/mutate.rs` — not individually justified

`src/mutate.rs` lists about 250 mutants (the operators plus the string/span
helpers `trimmed`, `matching_paren`, `arg_spans`, `find_span`, `line_start`,
`delete_line`, `mentions`, `compact`). Running `--test-workspace` mutants over
it is many hours, and the helpers are exercised only through the operators'
own `#[cfg(test)]` module (22 tests: one per operator, polarity, chain
preservation, the gate refusal, `--no-gate` labelling). The mutants there are
**recorded, not individually justified**, by the same rule as the 1040 `rg-rules`
survivors above: a survivor is a review lead, not a failed build. This is stated
rather than hidden. [Certain]
