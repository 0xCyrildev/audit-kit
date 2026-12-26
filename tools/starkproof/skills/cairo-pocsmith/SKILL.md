---
name: cairo-pocsmith
description: Use when auditing Cairo/Starknet contracts or triaging Cairo findings. Proves each suspected bug with a runnable snforge exploit test and reports only what the test confirms.
license: MIT
allowed-tools: [Bash, Read, Write, Edit, Glob, Grep]
---

# cairo-pocsmith

Evidence-first security review for Cairo / Starknet packages. A finding counts only when a Starknet Foundry (`snforge`) test that plays the attacker passes against the unmodified source. Everything else is labelled as unproven or refuted, with the reason.

You can feed it suspicions from anywhere: its own hunting pass, another AI auditor's report, a contest issue, or a note from a human reviewer.

## When to use

- Auditing a Scarb package (contest, bounty, pre-deploy review).
- Triaging a list of Cairo findings that nobody has reproduced yet.
- Deciding whether a reported issue is real before writing it up.

Not for: Cairo 0 code, deployment tasks, or contracts you cannot build locally.

## Ground rules (these are what make "confirmed" mean something)

1. **Never edit `src/`.** Exploits live only in `tests/pocsmith/`. If a PoC needs a source change to pass, the bug is not proven.
2. **Attacker = unprivileged address.** Cheat the caller only to the attacker or to addresses the attacker controls. Privileged setup (owner, admin, bridge, oracle) is allowed only to put the system into a normal, honest state before the attack, and must be marked `// setup:` in the test.
3. **No impossible state.** Do not use `store()` / `load()` cheats or `mock_call` to fake protocol state an attacker could not reach. Faking an *external* dependency (a token, an oracle reply) is fine when the dependency is out of scope, and must be stated as an assumption in the report.
4. **Assert impact, not reachability.** The test passes only if something bad and measurable happened: attacker balance up, victim balance down, owner changed, invariant broken, funds stuck. "The call did not revert" is not impact, and neither is a property of a primitive on its own (two valid encodings of one signature, a hash collision on paper): show the contract state that the property lets an attacker change, or drop the finding.
5. **One test per hypothesis**, named `poc_<id>_<short_slug>`, so it can be re-run alone.
6. **Three fix rounds, then stop.** A PoC that still fails after three revisions is reported as `UNPROVEN` with the last error and your best explanation. Do not keep bending the test until it passes.

## Workflow

### Phase 0: Setup check

```bash
scarb --version && snforge --version
scarb build
```

If the package does not build, stop and report that. Read `Scarb.toml` for the `snforge_std` version; the cheatcode API in `references/snforge-cookbook.md` was verified on snforge 0.64. If the project pins an older `snforge_std`, check the cookbook's notes on renamed cheatcodes.

Create `tests/pocsmith/` and a `tests/pocsmith.cairo` module file (or add `mod pocsmith;` to an existing `tests/lib.cairo`). Run `snforge test` once to confirm the existing suite state before adding anything.

### Phase 1: Map

Write `pocsmith/map.md` (outside `src/`) with:

- Every contract, its constructor, and each **externally reachable** function: all functions in `#[abi(embed_v0)]` impls, `#[external(v0)]` functions, `#[abi(per_item)]` items, `#[l1_handler]`s, and embedded component impls (any `#[embeddable_as]` impl embedded with `#[abi(embed_v0)]` is public, including one that holds internal helpers).
- Who is supposed to call each one (anyone / owner / self / protocol / L1 bridge) and the check that enforces it, with `file:line`.
- Storage variables that hold value or authority (balances, owner, keys, nonces, class hash).
- Every outbound call (`Dispatcher`, `call_contract_syscall`, `library_call_syscall`, `send_message_to_l1_syscall`, `deploy_syscall`, `replace_class_syscall`) and whether its target, selector or class hash is user-controlled.

### Phase 2: Hypotheses

Build a numbered list in `pocsmith/hypotheses.md`. Sources:

1. Walk `references/attack-vectors.md` against the map. For each vector, either write a concrete hypothesis (function, attacker action, expected impact) or skip it in one line.
2. Import any external findings the user gave you, keeping their original IDs.
3. Think about the protocol's own invariants (supply = sum of balances, one claim per allocation, only the bridge mints) and write a hypothesis for each way one could break.

Each hypothesis has: `id`, `title`, `function(s)`, `attacker steps`, `expected impact`, `severity if true`.

### Phase 3: Prove

For each hypothesis, highest severity first:

1. Copy `templates/poc_template.cairo` to `tests/pocsmith/poc_<id>.cairo` and register it in the module file.
2. Write the attack. Use `references/snforge-cookbook.md`; its pitfalls section lists the cheatcode mistakes that produce false confirms and false refutes.
3. Run only that test: `bash <skill_dir>/scripts/prove.sh <package_dir> poc_<id>`. It prints one line: `PASS`, `FAIL <reason>` or `BUILD_ERROR <first error>`.
4. Classify:
   - `PASS` and the ground rules hold: **CONFIRMED**.
   - `FAIL` on the contract's own guard (an `assert` in `src/` that stops the attack): **REFUTED**. Quote the guard, `file:line`.
     If the guard only holds for some values of owner-set parameters (factors, bonuses, fees, limits), read the setters' validation and retry at the edge of what they allow before refuting. If the attack works there, report it as CONFIRMED with the parameter precondition stated, and set severity for a protocol that would plausibly choose those values.
   - `FAIL` or `BUILD_ERROR` caused by the test itself: fix the test (counts as a round).
   - Needs something snforge cannot model (an L1 contract, an off-chain signer service, a sequencer behaviour, mainnet state you were not given): **UNPROVEN**, with what would be needed.
5. For every CONFIRMED finding, re-read the test once against the ground rules. A confirm that relied on a privileged cheat or a faked internal state is downgraded to UNPROVEN.

Run independent hypotheses one at a time; snforge runs in the same package share a `target/` dir and will clash if run in parallel.

### Phase 4: Report

Write `pocsmith-report.md` and `pocsmith-report.json` in the package root, following `references/report-format.md`. Lead with CONFIRMED findings, each with the exact command that reproduces it. Then REFUTED (one line each, with the guard that stops it) and UNPROVEN (what is missing). Do not include findings you never tried to prove.

Finish by running the whole PoC directory once more (`snforge test poc_`) and paste the summary line into the report, so the reader can see every confirm still passes together.

## Using it with another auditor

pocsmith does not need to find the bugs itself. A good pairing is a broad scanner first, then this skill as the filter:

1. Run your scanner (for example the `cairo-auditor` skill from keep-starknet-strange/starknet-skills) and save its report.
2. Ask: "Use cairo-pocsmith to prove or refute every finding in `<report path>`." Phase 2 then imports those findings instead of (or in addition to) its own.

## Files

- `references/attack-vectors.md`: Cairo/Starknet-specific bug classes with what to look for and how to prove each.
- `references/snforge-cookbook.md`: verified snforge snippets for attacker PoCs, plus the pitfalls that produce wrong verdicts.
- `references/report-format.md`: report layout and JSON schema.
- `templates/poc_template.cairo`: starting point for each PoC test.
- `scripts/prove.sh`: runs one PoC and prints a one-line verdict.
