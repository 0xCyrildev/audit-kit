# Contributing

Start with [ARCHITECTURE.md](ARCHITECTURE.md): the components, what crosses each
boundary, and where to change things.

The most valuable contribution is **a false positive or false negative reduced
to a synthetic test**. The second most valuable is a rule with a test that
fires and a sound test that must not. The third is a report that a number in
the docs is wrong.

## Ground rules

1. **No PoCs for live findings.** Not in an issue, a fixture, a commit message
   or a discussion. Reduce it: rename the contracts, drop the addresses, keep
   only the lines the rule looks at.
2. **No targets.** Fixtures, examples and rule pages are synthetic. They name
   no protocol, chain deployment or bug-bounty platform.
   `python scripts/check_hygiene.py` checks this in CI.
3. **No invented numbers.** Every figure in the docs comes from a command, and
   the command is next to it. The corpus numbers are re-measured in CI.
4. **Never weaken a test to make it pass.** If a rule change breaks a fixture,
   either the change is wrong or the fixture is. Say which in the commit
   message.
5. **Every rule documents how it can be wrong.** A rule page without known
   false-positive modes is a page that has not been tested against real PoCs.

## Setup

```bash
git clone https://github.com/KhomDev/realism-gate
cd realism-gate
cargo test
```

## Adding or changing a rule

1. Metadata and documentation go in `src/rules/catalog.rs`. It is the only
   place rule text lives.
2. The check goes in `src/rules/privilege.rs`, `injection.rs` or
   `evidence.rs`, depending on what it is about; declaration rules go in
   `src/declaration.rs`.
3. Add `tests/fixtures/bad/RGxx_<slug>.t.sol` that fires exactly the new rule,
   and extend a `tests/fixtures/good/` file with the sound version. Add the
   expectation to `tests/rules.rs`.
4. If the rule checks Solana tests, add `tests/fixtures/bad/RGxx_<slug>.rs`
   and `tests/fixtures/bad/RGxx_<slug>.ts`, each firing exactly it, keep the
   `tests/fixtures/good/` Rust and TypeScript files clean, and fill in the
   rule's `solana` notes in the catalog, with a Rust and a TypeScript example
   of each kind. `tests/rust.rs` and `tests/typescript.rs` run the notes'
   "fires on" and "does not fire on" examples and fail if one does the
   opposite. The Solana pipeline is in `src/solana/`: the two frontends
   (`parse_rust.rs`, `parse_ts.rs`) lower into one model, and nothing after
   them depends on the language.
5. Regenerate the docs: `REALISM_GATE_BLESS=1 cargo test --test docs`.
6. Re-measure the corpus: `cargo build --release && bash scripts/bench-corpus.sh`.
   If the numbers move, run it with `--write` and explain the change in
   `docs/benchmark.md`.

Test-suite measurements (line coverage and mutation status) are in
[docs/test-quality.md](docs/test-quality.md). They are a snapshot, not a CI gate.

A pull request that changes `crates/rg-model` or `crates/rg-rules` runs
`cargo mutants --in-diff` on the changed lines (`mutants.yml`), and a mutant
that no test kills fails the job. Either add the missing test or, when the
mutant is genuinely equivalent, exclude it in `.cargo/mutants.toml` with a
comment that says why. The weekly run in the same workflow is a measurement,
not a gate.

## Before you open a pull request

```bash
cargo fmt --all
cargo clippy --all-targets --all-features -- -D warnings
cargo test
python scripts/check_hygiene.py
```

## Releasing

Releases follow [RELEASING.md](RELEASING.md): patch releases for fixes, at
most one minor per week, a named milestone and a changelog entry for a minor,
and a published tag is never moved. A version tag is created only after the
release workflow's dry run (`gh workflow run release.yml --ref main`) passes
every job, including the install tests on Linux, macOS and Windows.
