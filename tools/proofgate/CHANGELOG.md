# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[semantic versioning](https://semver.org/). Until 1.0, the JSON and SARIF
output (schema 1) is the stable interface; the library API and the text output
may change in any minor release.

## [Unreleased]

### Changed (licence)

- **The licence is now MITNC-1.1 (MIT + No Capture) instead of MITNC-1.0.** The
  exclusion no longer names one company: it covers any AI developer whose conduct
  meets the test in Section 2 of `LICENSE`. Versions 1.8.0 and 1.8.1 stay
  MITNC-1.0, and versions up to 1.7.0 stay MIT. The library crates' READMEs still
  said MIT; they now name the licence.

### Added

- **`realism-gate trace` runs a PoC once and reports the cheatcodes that did the
  attacker's work.** It reads forge's call trace, so it sees a cheatcode however
  the source spelled it: in a helper contract, encoded into a low-level call, or
  left active by `setUp`. It covers `store` (RG04), `etch` (RG05) and `deal` or a
  written token balance on the target (RG06). Pranks as the target's deployer,
  owner or a contract (RG02) are listed for you to check and do not change the
  verdict: on 47 real PoCs from accepted findings, 45 of the 46 distinct steps it
  listed were fair and 1 was unclear, as labelled by one AI reader. It is opt-in
  and runs only in a container, which has no network, so a fork test cannot be
  traced. A run that failed, was skipped or used something it does not judge is
  `INCOMPLETE` (exit 2), never clean. See [docs/trace.md](docs/trace.md).
  `check` is unchanged and still never runs a test.

## [1.8.1] - 2026-12-24

Patch release: a security fix for `verify-fix --allow-host`. No rule, severity,
flag or default gate changed, and `check` is unchanged.

### Security

- **A project could run programs on your machine through `verify-fix`, although
  its `foundry.toml` passed every check.** With `--allow-host`, a PoC project
  could do it by inheriting `ffi` from a second config file, by naming a file in
  the project as its Solidity or Vyper compiler, or by using the old `[default]`
  section. A `forge-config:` comment could also give the test write access to
  files outside the project. All of these work in 1.8.0; earlier versions with
  `verify-fix` were not tested, and should be treated as affected. In a container
  the same project could do this only inside the container.

  `verify-fix` no longer runs forge with the project's config. It writes one that
  carries over a list of allowed settings, and refuses a `forge-config:` comment
  that sets anything else. `check` never runs forge and is not affected.

  If you ran `verify-fix --allow-host` on a project you did not trust, treat that
  machine as one that ran its code.

### Changed

- `verify-fix` names the `foundry.toml` settings it did not use. A project that
  needs one of them to compile now fails with an error that lists it.

### Not fixed

- With `--allow-host`, a PoC can still read your environment variables, and any
  file its `fs_permissions` name for reading, and it has the network. Fork PoCs
  often take their RPC URL from a variable, so hiding them needs a new flag,
  which a patch release does not add. Use a container for a PoC you do not trust.

## [1.8.0] - 2026-12-24

Minor release, milestone "hidden pranks". **Two things to check before you
upgrade:** the licence changed, and a PoC that hides a prank in a low-level call
now fails the default gate. No rule id, flag, default `--fail-on`, JSON field or
archive layout changed.

Not fixed in this release: the same prank written as `vm.prank(owner)` still
raises warn, so the default gate passes it. Use `--fail-on warn` to block both.

### Changed (licence)

- **The licence is now MITNC-1.0 instead of MIT** (#112): MIT with an exclusion
  for Anthropic, PBC and its affiliates. The text is in `LICENSE`. It has no SPDX
  identifier, so licence scanners will report it as custom. Versions up to 1.7.0
  stay MIT. Every library crate carries the new file, so all of them move to
  1.8.0.

### Changed (severity)

- **A prank hidden in a low-level call now fails the default gate. This is a
  behaviour change.** RG02 raised warn for
  `address(vm).call(abi.encodeWithSignature("prank(address)", owner))`, as it
  does for `vm.prank(owner)`, so `check` exited 0 under the default
  `--fail-on error`. It now raises error for the encoded form, in the test and in
  a contract the PoC defines. When one address is pranked both ways, the finding
  is an error and points at the encoded call. `vm.prank(owner)` and a prank
  through an alias of the interface (`Vm z = Vm(address(vm))`) still raise warn.
  No finding is added or removed. None of the 1,021 distinct test files in
  the three opened Solidity corpora uses the encoded form, so its precision is
  unmeasured.
  To keep the old result: `--severity RG02=warn`.

### Fixed

- **RG02 sees `vm.startPrank(owner)` inside a contract the PoC defines.**
  `vm.prank`, `hoax`, `startHoax` and `changePrank` there were read, but
  `startPrank` was left out, so the step raised nothing. **This is a
  rule-behaviour change**: RG02 can now fire on such a test. It raises warn, so
  the default gate still passes.

### Library API

- `rg_model::cheatcall::is_low_level` is new.

## [1.7.0] - 2026-12-22

Minor release, milestone "single-file PoCs". **Runs that passed on 1.6.0 can
fail on 1.7.0**: a Foundry test that only logs now fails the default gate, and
four ways to hide a fake from the rules are closed. No rule id, flag, default
`--fail-on`, JSON field, exit code or archive layout changed.

Not fixed in this release: an address passed to a helper function is not
followed, and a contract variable named like a user (`Vault victim`) is read as
a user's account (`docs/limitations.md`).

### Changed (severity)

- **A Foundry test that only logs now fails the default gate. This is a
  behaviour change.** RG08 raised warn when a test printed values and asserted
  nothing, so `check` exited 0 under the default `--fail-on error`, while the
  README listed RG08 as error. It now raises error with or without logs, as it
  already did on Move. The findings and their shipped level (`note`) are the
  same; the raised level and the exit code change. On DeFiHackLabs, 595 of 886
  tests are affected. To keep the old result: `--severity RG08=warn`. Solana is
  unchanged and still raises warn (`docs/precision.md`). The measured
  reason is in-sample: 30 of 30 sampled RG08 findings on DeFiHackLabs were
  right, 100% [89-100].

### Fixed

- **A contract under test declared in the test's own file is no longer exempt.**
  Every contract written next to the test was read as the PoC's own helper, so
  `vm.deal` into it, `vm.store` over its owner slot and calls made as its
  deployer raised nothing, and the run exited 0. The same PoC with the contract
  imported from `src/` was caught. The tool now reads what the contract's code
  does to tell the contract under test from an attack contract, a mock or a
  receiver, and a finding says so when that is uncertain
  (`docs/how-it-works.md`). **This is a rule-behaviour change**: RG03, RG04,
  RG05, RG06, RG07, RG17 and RG19 can now fire on single-file PoCs, and a run
  that passed can fail.

- **RG02 recognises the target's deployer by what it did, not by its name.** An
  exploit that pranked the address that deployed the target raised nothing
  unless that address was called `owner`, `admin` or similar. RG02 now also
  fires when the exploit pranks the address that deployed the target and makes
  a call whose name reads as access-controlled. An ordinary call from that
  address is still silent. **This is a rule-behaviour change**; RG02 raises
  warn, so the default gate still passes.

- **A cheatcode sent through a low-level call is read as that cheatcode.**
  `address(vm).call(abi.encodeWithSignature("prank(address)", owner))` was read
  as a call to an unknown contract, so no rule saw it. `encodeWithSignature`,
  `encodeWithSelector`, `encodeCall` and a selector packed in front of
  `abi.encode` are now resolved when they go to `vm`, to the literal cheatcode
  address or to a variable that holds either. When the payload cannot be read,
  RG04 says so, because the call can be any cheatcode. **This is a
  rule-behaviour change**: every rule that reads cheatcodes can now fire on
  this form, and an unreadable payload raises error.

- **A copy of the target's address no longer hides it.** With
  `address target = address(v)`, `vm.deal(target, ...)` raised nothing, because
  the rules read `target` without looking at what it was assigned. A copied
  address is now read as the contract it came from. **This is a rule-behaviour
  change**: RG06 can fire on such a test, and an alias of the PoC's own helper
  is now exempt from RG04, RG05 and RG06 like the helper itself.

- **The GitHub Action works on `windows-latest` again.** The image no longer has
  `unzip` in Git Bash, so unpacking the release failed. The action falls back to
  7z and then to PowerShell.

### Library API

- `rg_model::same_file` is new, and `rg_model::identity::Env` gains a public
  `same_file` field. `Sender`, `replay_senders` and `is_read_method` moved from
  `rg-rules` to `rg-model`; the old paths still work.

- `rg_model::cheatcall` is new. `rg_model::trace::Call` gives a resolved call
  the cheatcode's name, arguments and class; `Call::expr` is still the call as
  written.

## [1.6.0] - 2026-12-09

Minor release, milestone "C1 v2 setup gate and --fail-on gate". Two changes
are visible to users. First, the TypeScript setup gate now reads which
instructions a test sends, so rule findings on TypeScript tests change.
Second, `--fail-on` now fails on findings that it could not fail on before.
No rule id, rule severity, flag, default `--fail-on`, JSON field or archive
layout changed. The exit code changes only where `--fail-on` was broken.

### Changed

- **C1 v2: the TypeScript setup gate reads the instructions a test sends**
  (`crates/rg-frontend-ts/src/parse_ts.rs`, PR #90). A test counts as setup for
  later tests only when every `program.methods.<ix>(..)` call it makes is a
  configuring instruction. The match is on whole words, so `asset`, `offset`,
  `refund` and `settle` no longer match `set`. A test whose title says
  exploit, attack, insecure, vulnerable, drain or steal is never setup. A body
  with no `program.methods` call keeps the old reading. This is a
  rule-behaviour change. It was pre-registered in
  `eval/recall/AMENDMENT-R5-C1-V2-PREREG.md` and measured in
  `eval/recall/B3-C1-V2-EVALUATION-2026-12-03.md`:
  - Ungated mutation recall, TypeScript: RG08 48/68 to 49/68, RG09 38/68 to
    49/68.
  - 708-file corpus delta, blind labels: 16 findings added (4 TP, 12 FP) and
    7 removed (1 TP, 6 FP). Most added FPs come from the tool flagging
    functional and integration tests that are not PoCs (RG02, RG03). The
    removed TP is `1_woofi_swap.ts:354` `swap_from_usdc_to_sol`. That test
    makes real swaps with no assertion of its own, and the asserts it inherits
    now suppress RG08.
  - Blind-spot set: the three new gate pairs are caught 5/6, up from 0/6.
    Across the whole set, direct is 14/20 to 17/20 and blind is 13/20 to
    15/20.

### Fixed

- **`--fail-on` now gates on the severity a rule raised, not the
  floor-capped level it prints.** Since the RG-A5 precision floor every
  unmeasured rule ships `note`, so `--fail-on warn`/`error` (and the default
  `--fail-on error`) could never fail a build. A planted fake PoC passed the
  gate while the finding printed "raised error, shipped note". A
  finding now carries a gate severity — its raised level, or its `--severity`
  override — and `Report::fails` compares that, so `--fail-on warn` fails on a
  raised-`warn` or `error` finding even though it prints as a note. The printed
  severity and the JSON `measured` record are unchanged, and `--severity
  RULE=LEVEL` still overrides both the printed level and the gate. Exit codes
  in `tests/golden/manifest.json` move accordingly; no stdout byte changes.

### Library API

- `rg_ir::finding::Finding` gains a public `gate: Severity` field. It is
  `#[serde(skip)]`, so no report output changes. Code that builds a `Finding`
  with a struct literal must set it. The library crates carry no API stability
  guarantee outside `realism-gate` (see RELEASING.md).

## [1.5.9] - 2026-12-04

Patch release. No rule, severity, flag, default, exit code or archive layout
changed, and no existing report field changed. The visible output change is
the new `skipped` report: a `note`-level line per skipped test, a text-summary
suffix, and two added JSON fields (`summary.skipped` and a top-level
`skipped_tests` array). By design it changes no finding and no `--fail-on`
outcome. The setup gate itself is
**not** changed in this release (C1 v2 is measured in PR #90, awaiting
approval); it is listed under Known limits.

### Added

- **A test the rules do not read is reported, not dropped in silence.** When
  `check` skips a Solana test — the frontend read it as setup for the tests
  after it, or it drives no harness — it now prints a `note`-level
  `skipped` line per test with the reason, the JSON summary gains a `skipped`
  count and a top-level `skipped_tests` array (`file`, `suite`, `test`,
  `reason`), and the text summary counts them (`2 tests, 1 not read`). Before,
  such a test was silently removed from the test count, so a run on a PoC that
  calls `initialize` and is misclassified as setup showed `0 findings` with no
  hint that no rule looked at it. It changes no finding and no exit status:
  `--fail-on` ignores a skipped note. `check_test` now shares one gate with
  `rg_rules::solana::gate`, and that gate builds the `Env` with the declared
  actors, as `check_test` does (review item 5). Covered by
  `a_setup_test_that_later_tests_build_on_is_their_setup`,
  `a_test_that_drives_no_harness_is_reported_with_its_reason` and
  `the_text_report_names_the_skipped_tests_and_the_summary_line` in
  `tests/typescript.rs`. The 708-file solana-poc-v6 corpus finding count is
  unchanged (319 = 319, 759 skipped tests now reported).

- **`realism-gate mutate --no-gate`** (hidden, development only): the recall
  generator's second pass edits the tests the rules do not read too, and labels
  each such mutant `gated: true` with the gate's reason. The first pass — over
  the tests the rules read — is unchanged, so the gated recall table cannot
  move. `eval/recall/run.py --no-gate` writes `results-r4-ungated.*`, which the
  committed `--check --no-gate` reproduces. The old ungated table (RG08
  TypeScript 22/22, Rust 8/8, vs 43/43 and 7/7 gated) came from the generator
  before the gate reached `mutate` (`b61e18c`): its file-wide RG08 predicate
  refused a setup test's mutant whenever a sibling PoC test kept an assertion,
  so turning the gate "off" dropped mutants instead of adding them. Explained
  and reproduced in `eval/recall/AMENDMENT-R4-2026-12-02.md` ("R5
  reproduction").

### Changed

- **A file with broken line endings is reported, not read in silence.** A
  source that uses `CR CR LF` (what a naive Windows text-mode rewrite of a
  CRLF file produces) or a lone `CR` with no `LF` is now reported as a
  `warning` naming the ending and the number of lines it reads as on `LF`, in
  the same list as an unparseable file. Before, such a file parsed as one long
  line and the tool said nothing, so "0 findings" looked clean. Standard `LF`
  and `CRLF` are unchanged and stay silent. It changes no finding and no exit
  status (the warning is a parse-level note, not a finding). Covered by
  `a_cr_cr_lf_or_lone_cr_file_records_a_warning` and
  `the_warning_reaches_the_report_and_changes_no_finding` in
  `crates/rg-model/src/project.rs`.
- **`scripts/check-crate-versions.sh` also catches a workspace-dependency
  bump.** A crate that uses `dep.workspace = true` now fails the release check
  when `dep`'s version in the root `[workspace.dependencies]` changed since the
  base tag and the crate was not bumped — the `syn` 3 case (found in R4) was
  caught before only because `parse_rust.rs` also changed. An internal crate's
  path dependency bump does not force its dependents to republish. Verified on a
  throwaway branch: a `syn` bump flags `rg-frontend-rust` and `rg-program`; an
  `rg-ir` (path) bump flags neither.
- **`RELEASING.md` step 9** now says to commit on a release branch, open the
  PR, and merge when green (`main` is protected; a direct push is refused),
  instead of "commit, push `main`".

### Tests

- **The setup gate's mutants are all killed.** `cargo-mutants` over
  `crates/rg-rules/src/solana/mod.rs` with the workspace test target reports
  0 missed, 0 timeout (12 caught, 8 unviable). Recorded with the four R4
  `cargo-mutants` CI run ids — all four were **cancelled**, so the CI had no
  mutation outcome to record — in `eval/mutation/BASELINE.md` ("cargo-mutants on
  the R4 pull requests"). `src/mutate.rs`'s ~250 mutants are recorded, not
  individually justified, by the same rule as the `rg-rules` survivors.

### Known limits

- **The TypeScript setup gate is unchanged and is the largest known recall
  limit.** A TypeScript test whose body calls `program.methods.initialize(..)`
  and names no attacker is read as setup for the tests after it, so every rule
  skips it. On the recall corpus this silences real exploit tests. With the
  gate as shipped, RG09 TypeScript mutation recall on the ungated table is
  **38/68** rather than the gated 41/41; the gated number is conditional on the
  tool reading the test. A measured fix (C1 v2: read the instructions a test
  sends, whole-word, and never treat an exploit-titled test as setup) is in PR
  #90 with the B3 evaluation; it is not merged. Skipped tests are now reported
  (see Added), so a user sees what was not read.
- The `skipped` field and `skipped_tests` array are new output; a consumer that
  validated JSON against `docs/output-schema.json` strictly (`additionalProperties:
  false` at the summary level) must accept the new `skipped` property. It is
  additive within schema 1.

## [1.5.8] - 2026-12-02

### Fixed

- **The policy-file containment check resolves symlinks, junctions and `..`,
  and probes the file system for case sensitivity.** `--declaration` and
  `--config` must live outside the tree under review. The check compared
  absolute spellings, so a symlink or Windows junction from outside the
  checkout into it, or a `..` segment, could name a policy file inside the
  repository and have it applied; on macOS, where APFS is case-insensitive by
  default, a differently-cased path was treated as outside too. Both paths are
  now canonicalized (symlinks and junctions resolved, `.`/`..` removed) before
  the comparison, and case is ignored exactly when the file system holding the
  checkout is probed to be case-insensitive. Covered by the filesystem tests
  in `policy_path_tests` (`src/cli.rs`): a symlink file and directory from
  outside into the repo, a Windows junction, `..` in both directions, a
  sibling with the same prefix, and a casing variant checked against the
  probe. `SECURITY.md` now states the threat model of the check.

- **RG02 is silent on a file the tool, not the author, made a test.** The same
  rule RG08 has had since 1.5.7: a top-level script or an unasked fragment has no
  `it()`/`#[test]`; the frontend supplies the boundary, and RG02 no longer
  judges the "test" it drew. No finding changes on the 708 `.rs`/`.ts` files of
  the solana-poc-v6 corpus (319 findings before and after). Covered by
  `tests/typescript.rs`.
- **`rg-frontend-rust` is republished as 1.5.1.** The syn 3 match-guard change
  was in the 1.5.7 tag but the crate stayed at 1.5.0, so crates.io served the
  old source under that number. `scripts/check-crate-versions.sh` now fails the
  release `verify` job when a crate's source changed under an unchanged version.

### Added

- **`realism-gate mutate`** (hidden, development only): generates structural
  mutants of a PoC test (drop an assertion, make it same-valued, drop a
  baseline, unpin a fork) for the recall harness in `eval/recall`. It does not
  change `check` output. The harness was corrected after review
  (`eval/recall/AMENDMENT-R4-2026-12-02.md`, `eval/recall/R4-FINDINGS.md`):
  negated assertions and matcher chains are no longer rewritten, tests the
  rules do not read are refused and counted, and every miss is read before a
  number is reported. Also `eval/blindspot`, 34 hand-built blind-spot cases.
- `rg-model` 1.5.8 and `rg-rules` 1.5.8 republish with a test and the RG02 change
  respectively; `rg-model` has no behaviour change.

## [1.5.7] - 2026-12-02

### Fixed

- **RG09 does not treat a local assigned only in a `catch` or branch as a
  constant.** `let failed; try { .. } catch { failed = true }; assert.isTrue(failed)`
  was reported as "`failed` is a constant", although the assertion fails when
  the call succeeds: the assignment runs only in the branch. The IR flattens
  branches and the constant check read the single assignment. A local is now a
  constant only when its value is the declaration's initializer
  (`let a = 1; assert_eq!(a, 1)` still fires); an assignment after the
  declaration is not, even when it is the only one and its value is a literal.
  Covered by `a_local_assigned_only_in_a_catch_is_not_a_constant` and
  `a_local_initialized_with_a_constant_is_still_a_tautology` in
  `tests/typescript.rs`.
- **RG08 is silent on a file the tool, not the author, made a test.** A
  top-level script (`scripts/setup.ts`, `solve.ts`) has no `it()`/`#[test]`;
  the frontend read it as one script test, and RG08 then reported that the
  "test" asserts nothing. The suite name made the false positive visible as
  `setup::fragment` or a script's `main`. A test whose boundary the tool
  supplied is now marked synthetic, and RG08 skips it. `--fragment` is the
  operator saying the file is a test body, so that boundary is theirs and RG08
  still fires there; a `.rs`/`.ts`/`.js` file given explicitly without the flag
  is still read as a fragment, but RG08 does not judge it. Covered by
  `a_top_level_script_with_no_test_is_not_flagged_for_asserting_nothing` and
  `an_auto_detected_fragment_is_not_flagged_for_asserting_nothing` in
  `tests/typescript.rs`.
- **A policy file inside the repository is refused regardless of path
  casing on Windows.** `--declaration` and `--config` must live outside the
  tree under review, but the containment check compared paths
  case-sensitively. `git rev-parse --show-toplevel` reports the on-disk
  casing while the process's current directory can be spelled differently, so
  entering the checkout with a different case (for example `desktop` for
  `Desktop`) let a `realism.yaml` inside the repository be applied. The check
  now compares case-insensitively on Windows. Covered by
  `policy_path_tests` in `src/cli.rs`.
- **RG09 no longer calls a snapshot taken before the attack a tautology.**
  The 1.5.4 change "a local assigned the same expression is compared as that
  expression" substituted a local's initializer without checking whether state
  could change in between. `let before = svm.get_account(&market).unwrap();
  send(..); assert_eq!(svm.get_account(&market).unwrap(), before)` was reported
  as "both sides are `svm.get_account(&market).unwrap()`", although the
  transaction may have changed the account and the assertion can fail. A local
  is now substituted only when its initializer is a compile-time constant, or
  when no state-changing op lies between the binding and the assertion. The
  snapshot shape accounted for 669 of the 693 RG09 findings on the pinned
  Solana corpus, all 669 in one source; RG09 is now silent on it. A constant
  local such as `let a = 1; assert_eq!(a, 1)` is still reported. Covered by
  `tests/rg09_state_change.rs`, the RG09 snapshot fixtures in Rust, TypeScript
  and Solidity, and a property test that inserts a state-changing call between
  the binding and the assertion.
- **RG02 now sees a privileged prank inside a function of a contract the PoC
  defines in its own file.** `op.act()` where `act` does
  `vm.prank(owner); vault.setFee(0)` used to stop at the external call, so only
  RG08 fired. RG02 now reads that function's body (and same-contract calls it
  makes) for a sender switch to a privileged address, and reports it at the
  prank's own line. Only contracts defined in the test's own file are read; an
  imported dependency's body is never followed. RG02 is the only rule that
  changes: the test's other findings do not move. Covered by
  `privileged_address_aliased_through_a_helper_contract` in
  `tests/adversarial.rs` (previously `#[ignore]`d). The golden manifest is
  byte-identical, and the corpus counts are unchanged (no committed fixture,
  DeFiHackLabs file or DeFiVulnLabs file has this shape).
- **A privileged prank reached through `abi.encode`/`abi.decode` is reported as
  RG02.** `address who = abi.decode(abi.encode(admin), (address)); vm.prank(who)`
  was not treated as a prank to the privileged `admin`: the identity pass
  followed a plain alias to another variable but not the ABI wrapper around the
  same value, so only RG08 fired. `rg-model`'s alias follow now peels
  `abi.encode(x)`, `abi.encodePacked(x)` and `abi.decode(x, (T))` down to the
  value they carry; a call that combines several values is left alone. Covered
  by `privileged_address_round_tripped_through_abi_encode_decode` in
  `tests/adversarial.rs` (previously `#[ignore]`d) and a unit test in
  `rg-model`. The golden manifest is byte-identical: no committed fixture uses
  the shape.
- `rg-model` changed and is re-published at the next release. `rg-ir` gains
  `Function::synthetic` and `Op::decl`, `rg-frontend-ts` sets the synthetic
  boundary on a script, and `rg-rules` reads both; all four move to 1.5.7
  (`rg-ir` and `rg-frontend-ts` to 1.5.1, `rg-rules` to 1.5.6).
  `rg-render` moves with the tool version.

### Changed

- **`syn` 3.0.10** (from 2.0.119) parses Rust tests. syn 3 removes
  `Arm::guard` and carries a match guard as `Pat::Guard` on the arm's
  pattern; `rg-frontend-rust` now reads it from there, so guards are lowered
  as before. No output change: every golden case is byte-identical. syn 3.0.10
  declares rust-version 1.71, so the MSRV stays 1.95. Supersedes Dependabot
  PR #56, which did not compile.
- `rg-frontend-rust` changed, so it is re-published at the next release
  (its own version is still 1.5.0).

## [1.5.6] - 2026-12-01

Fixes only. No new rule, flag, default, severity or archive layout. Output
changes only on tests whose last exploit transaction is named with a setup
word; every committed golden case other than the two new fixtures is
byte-identical.

### Fixed

- **The setup-word fallback no longer demotes the attack itself.** A step
  whose instruction name carries a setup word (`init`, `create`, `fund`,
  `update config`, ...) is treated as setup even when the position rule put
  it in the exploit. Applied per step, that also moved the *last* exploit
  transaction into setup when its name happened to carry such a word, and
  RG10 went silent on a PoC with no before-value: in 1.5.4 when the renamed
  call was the test's only transaction, and in 1.5.5 once an ordinary setup
  call preceded it (1.5.5's no-exploit-step fallback hid the first shape, not
  the cause). The fallback now runs once every step exists, in
  `rg_model::exploit::apply_setup_words`, and demotes a transaction only when
  an exploit transaction follows it; a non-transaction step keeps the old
  behaviour. A setup-word step before the attack (`fund_attacker`, then
  `withdraw`) is still setup.
- **What else changes on those tests.** The same demotion could leave a test
  with no exploit step at all, and the rules then fell back to treating
  every op as the exploit. Such tests now get the phase the model computes:
  a spurious RG08 on a test whose renamed last call was demoted goes away,
  and an RG04 that fired only through that fallback (a write after a
  `fund_*` step, then a renamed last call) no longer does. That second
  result matches what every 1.5.x release already reports when the last call
  is not renamed: since 1.5.4, a write after a setup-word step is a setup
  write and RG04 does not report it. That narrowing can miss a state cheat
  placed right after a `fund_*`-named step; it is a known limitation of the
  1.5.4 RG04 change, not introduced here.
- Regression coverage: `tests/fixtures/bad/RG10_setup_word_exploit.ts` and
  `RG10_setup_word_exploit_after_setup.ts` (RG10 must fire on both), and
  `a_setup_word_never_demotes_the_last_exploit_transaction` in
  `tests/phase_identity.rs`. The golden manifest gains the two fixtures'
  cases and the `tests/fixtures/bad` directory cases that now include them;
  every other golden case is byte-identical.

### Library crates

- `rg-model` changed and is re-published at 1.5.6; `rg-render` moves with the
  tool version. `rg-rules` did not change and stays at 1.5.5.

## [1.5.5] - 2026-12-01

One phase/identity source of truth. No new rule, flag, default, severity,
archive layout or output change: the golden manifest is byte-identical before
and after.

### Changed

- **The exploit model is the one phase source.** `TestModel::phase_at(op)`
  returns a step's own phase, or, for a write or an assertion, the phase of
  the step it sits inside; `op_is_exploit(op)` is the single question a rule
  asks (`Phase::Check`, after the measured window, is not the exploit);
  `exploit_transactions()` is RG10's attack window. The setup-word fallback
  (`init`/`create`/`fund`/`update config`/…) moved into the model and is
  applied once, where the phase is computed.
- **The Solana rules read the model instead of re-deriving the phase.**
  `Ctx::first_exploit_step`, `Ctx::step_says_setup`, `says_setup`,
  `find_exploit_start`, the rule-level `SETUP_TX_WORDS` and `instruction_words`
  are deleted; RG02/RG03/RG04/RG06/RG08/RG09/RG10 call `model`'s phase. One
  documented private shim reproduces the trace boundary only when the model
  has no exploit step at all (an assertion-only TypeScript test).
- **The disputed RG01/RG03/RG10 cases are unchanged.** An admin grant that is
  the exploit, a wallet-admin `pause`, and an absolute-threshold reserve claim
  keep their current outcomes; the disagreement with a single human label is
  recorded in `tests/phase_identity.rs`, not coded away. The pre-registered
  binding contract (`tests/f1_binding.rs`, 26 tests) is untouched.

### Library crates

- `rg-model` and `rg-rules` changed, so both are re-published at 1.5.5 (their
  code changed; the internal API has no stability guarantee). `rg-render`
  moves with the tool version as always. The other libraries stay at 1.5.0.

## [1.5.4] - 2026-11-30

Fixes only. No new rule, flag, default, severity or archive layout.

### Fixed

- **RG09 evaluates a constant comparison instead of treating any two
  constants as a tautology.** `assert_eq!(1, 0)` and `expect(1).toBe(0)` can
  fail and are no longer reported; `assert_ne!(1, 0)` can never fail and now
  is. A named constant is evaluated through its single assignment where the
  value is known, and a local assigned the same expression is compared as
  that expression.
- **RG10 records a baseline assigned directly from a measurement call.**
  `let before = svm.get_balance(..)` and
  `const before = await provider.connection.getBalance(..)` are reads, not
  invisible setup. The read log uses the full expression, so a baseline that
  is a direct call is no longer reported as missing.
- **RG10, RG04 and RG06 use the exploit model's transaction phase.** A step
  whose own name says `fund`/`init`/`update config` is setup; a call that is
  not a transaction no longer becomes the exploit boundary. This removes the
  direct-baseline and setup-write false positives without changing the binding
  rules' true positives.
- **RG04 and RG06 report only fabricated protocol state, not setup fixtures.**
  RG04 requires an exploit-phase write that a later assertion reads. RG06
  suppresses a balance whose token owner is a user or victim, and a
  one-lamport fixture written in setup. A token balance of the protocol's own
  account is still reported in setup, because the fabricated vault balance is
  the cheat the rule is for. The setup-write expectations in `class3`,
  `class4` and the inline-allow fixture were updated to the narrowed meaning.

### Also in 1.5.4 (recorded late)

These shipped in v1.5.4 but were listed under Unreleased until
2026-12-01. They change only the Anthropic Directory plugin, not the CLI.

#### Added

- **Anthropic Directory plugin** at `plugin-directory/`: the skill (worded so
  the agent does not run the CLI) and read-only commands (`allowed-tools` is
  only Read, Grep, Glob and LS). No hooks, no `bin/` installer. A 1024×1024
  icon sits at `plugin-directory/.claude-plugin/icon.png`. The full plugin in
  `plugin/` is unchanged. `tests/plugin_directory.rs` pins the Directory
  rules. The marketplace lists it as `realism-gate-lite`.

#### Fixed

- **The Directory plugin README no longer names the icon file.** The
  Anthropic Directory validator treats an image path in `README.md` as
  "an image or font file that the plugin's code could run" and refuses the
  listing. The README is plain text; the required icon remains at
  `.claude-plugin/icon.png` and is not referenced from other files in that
  tree. A privacy policy is in `plugin-directory/PRIVACY.md` (no data is
  collected, stored or sent). `plugin.json` sets `privacyPolicyUrl`,
  `documentationUrl` and `supportUrl` to GitHub URLs on `main`.
- **The Directory plugin no longer mentions adding a local server.** The
  validator refuses text that tells the user to add a server the plugin
  does not declare. `plugin-directory/` is CLI-only: it covers installing
  and running `realism-gate` and reading its output. `documentationUrl`
  points at `plugin-directory/README.md`. `tests/plugin_directory.rs`
  fails if any file in that tree contains `mcp`.

## [1.5.3] - 2026-11-27

Metadata only. No rule, CLI flag, default, report field, MCP tool or archive
layout changed. The library crates stay at 1.5.0, except `rg-render` 1.5.3
(same code; it carries the tool version). 1.5.2 cannot be listed on the
GitHub Actions Marketplace: its action description was 136 characters, and
the form requires fewer than 125.

### Changed

- **The action's description is 113 characters** (was 136), so the GitHub
  Marketplace accepts it (the limit is fewer than 125). `tests/docs.rs` now
  checks the name, description length, branding and that `action.yml` is the
  only action metadata file at the root. `server.json` versions are pinned
  to the crate version in the same test file.

## [1.5.2] - 2026-11-27

Metadata only. No rule, CLI flag, default, report field, MCP tool or archive
layout changed. The library crates stay at 1.5.0, except `rg-render` 1.5.2
(same code; it carries the tool version).

### Changed

- **MCP Registry name is `io.github.KhomDev/rgate`** (was
  `io.github.khomdev/rgate`). The registry namespace follows the GitHub login
  and is case-sensitive, so the lowercase name could not be published. The
  name changed in `server.json`, the README `mcp-name:` line, the
  `realism-gate-mcp --help` text and the docs. 1.5.1 is not in the registry.

## [1.5.1] - 2026-11-27

This is a patch release on the MCP server only. No rule, rule severity, CLI
flag, default, report field or archive layout changed; the new MCP tools and
settings wrap existing CLI commands. 1.5.0 shipped the broken transport, and
1.5.1 supersedes it for MCP use. The library crates are unchanged and stay at 1.5.0,
except `rg-render` 1.5.1 (same code; it carries the tool version printed in
reports, SARIF and cards).

### Fixed (MCP)

- **`realism-gate-mcp` speaks the MCP stdio transport.** Up to and including
  1.5.0 it wrote every response with an LSP-style `Content-Length` header.
  MCP's stdio transport is one JSON message per line, so current clients did
  not connect: the MCP Inspector timed out after 15 s on `tools/list` against
  the 1.5.0 binary. Responses are now one line each. A request framed with
  `Content-Length` is still read and answered in that framing
  (`src/mcp.rs` `serve`, `read_message`; `docs/agents.md`).
- `initialize` echoes the client's protocol revision when it is `2025-06-18`,
  `2025-03-26` or `2024-11-05` (it always said `2024-11-05`).
- JSON-RPC error codes: unknown method `-32601`, bad arguments `-32602`,
  invalid request `-32600` (batches, a null or fractional id, a missing
  `jsonrpc`), unreadable JSON `-32700`. A complete line that is not JSON no
  longer stops the server. Every error used to be `-32601`.
- A checker that cannot start is a tool result with `isError: true` and the
  reason, not a protocol error.

### Added (MCP)

- **Three more tools:** `dump_program` (`check --dump-program`), `list_rules`
  (`rules --format json`) and `explain_rule` (`explain -- RULE`). All five
  tools carry `readOnlyHint` annotations and `additionalProperties: false`
  schemas; an argument a tool does not list is refused. `check_poc` takes
  `fragment`.
- **Limits the operator sets:** `REALISM_GATE_MCP_ROOT` (every path argument
  must resolve inside it, symlinks followed), `REALISM_GATE_MCP_TIMEOUT_SECS`
  (default 120; the run is killed past it), a 4 MiB cap per output stream
  (refused, not cropped), a 4096-byte cap per argument. The checker's stdin is
  closed.
- `realism-gate-mcp --version` and `--help`. `serverInfo` is `rgate` /
  `realism-gate`, and `initialize` returns `instructions` that carry the
  DEV-ONLY caveat.
- **MCP Registry metadata:** `server.json` (`io.github.khomdev/rgate`,
  `registryType: cargo`) and a visible `mcp-name:` line in the README, which
  is how the registry checks a crates.io package.
- Tests: `tests/mcp_props.rs` (9 proptest properties), `tests/mcp_bounded.rs`
  (deadline, cap, closed stdin, against a real child process),
  `tests/mcp_stdio.rs` (a real newline-delimited client session whose tool
  text is compared byte for byte with direct CLI runs), and 38 unit tests in
  `src/mcp.rs` (was 11).
- The skill names the five tools and says the `measured` numbers are
  DEV-ONLY.

## [1.5.0] - 2026-11-27

### Added (P2)

- **Claude Code plugin.** `plugin/` and the root `.claude-plugin/marketplace.json`.
  The plugin version is the crates.io release `realism-gate-ensure` installs.
  A release bumps `plugin/.claude-plugin/plugin.json` and the marketplace
  entry with `Cargo.toml`; `tests/plugin.rs` fails if they disagree. The
  SessionStart hook only reports a missing or mismatched CLI. The plugin does
  not register `realism-gate-mcp` (see `plugin/README.md`).
- **Program model (RG-A1).** `check --dump-program DIR` reads a protocol
  working tree and reports, per entry point, the authority it requires
  (`Signer(account)`, `Role(name)`, `Owner`, `None`, `Unknown(reason)`) with
  source spans. Anchor `#[derive(Accounts)]` constructs, native `is_signer` /
  owner / key checks and Solidity modifiers and body guards are resolved; an
  IDL fills gaps but the source wins and records the conflict; a resolution
  failure is `Unknown`, never a guess. The model reads only the target tree.
- **Exploit model (RG-A2).** Actors carry provenance (generated, loaded,
  derived PDA, funded, granted, deployer); steps carry program, entry point,
  signers, a separate payer and the required authority; mutations, assertions
  and data-dependency phases are recorded, with position only a tiebreaker.
  An authority over an account the attacker created or funded is
  attacker-owned, and a payer is never a role signer. `--dump-model FILE`
  writes the model deterministically with no absolute paths;
  `--model-target DIR` supplies the protocol checkout the rules read.
  On the opened v2 corpus the model removes all 28 RG02 and 8 RG03 false
  positives with no other rule moved and readability unchanged (in-sample;
  not a fresh precision claim).

### Changed (build)

- **The crate is a Cargo workspace.** `rg-ir`, `rg-frontend-sol`,
  `rg-frontend-rust`, `rg-frontend-ts`, `rg-frontend-move`, `rg-program`,
  `rg-model`, `rg-rules`, `rg-exec` and `rg-render` are separate library
  crates; the `realism-gate` package keeps its name, its three binaries, its
  CLI flags and exit codes, the `report/v1` and `card/v1` schemas and the
  SARIF output. A golden test pins the CLI output over every committed
  fixture to prove the split changed no bytes.
- **The ten library crates are published to crates.io**, each at the same
  version as `realism-gate` (`rg-ir`, `rg-frontend-sol`, `rg-frontend-rust`,
  `rg-frontend-ts`, `rg-frontend-move`, `rg-program`, `rg-model`, `rg-rules`,
  `rg-exec`, `rg-render`), in the dependency order of PACKAGING.md, because
  `realism-gate` cannot be packaged without them. They are internal: no API
  stability guarantee outside `realism-gate`. `publish = false` is removed;
  each carries a README, the MIT LICENSE and keywords.
- **`tests/golden.rs` restores the recorded tool version** before hashing
  the CLI output, so a version bump no longer changes all 109 recorded hashes;
  every other byte is still compared.
- **Release cadence exception.** 1.5.0 is the fourth release in three days
  (1.1.0, 1.2.0 and 1.4.0 shipped on 2026-11-25), which RELEASING.md's
  one-minor-per-week rule does not allow. It is a recorded exception
  decided by the maintainer; see RELEASING.md.

## [1.4.0] - 2026-11-25

### Changed (severity)

- **RG02 and RG03 ship at `note` on Solana.** The 1.3.0 fresh held-out round
  measured RG02 at 0/16 and RG03 at 0/5: the remaining flags are the fee payer
  of an instruction whose accounts mark the role account non-signing, the
  attacker's own fixture key, or a setup helper. A rule at `warn` with zero
  fresh precision is noise. RG01, RG04 and RG06 were already notes. The
  Solidity severities are unchanged.
- **RG08 and RG09 ship at `warn` on Solana; no Solana rule ships at `error`
  in this release.** The floor is a fresh held-out Wilson lower bound of at
  least 0.80. RG08 is right 10/10 on the v2 held-out split, but 10/10 has a
  lower bound of 0.7225, so `error` is not supported yet; it returns there at
  16/16, where the lower bound reaches 0.8064. RG09's only fresh flag was
  labelled unclear, so it has no rate at all. `warn` is reported and is not a
  CI failure under the default `--fail-on error`.
- The floor is now enforced against the fresh measurement: `measure.py` in
  `eval/solana-poc-v2/` regenerates `measured.json` from the committed
  held-out labels, and `tests/precision_floor.rs` reads it. A Solana rule at
  `error` with no fresh cell of n >= 5 fails the test, so an unmeasured error
  rule cannot ship. Previously the test read a file with no fresh cells and
  passed vacuously.

### Fixed (CI)

- **The weekly `fuzz` workflow names the GNU triple.** The prebuilt
  cargo-fuzz installed by `install-action` is a musl binary, and cargo-fuzz
  derives its default build target from its own triple; a musl target links
  libc statically, which the sanitizer refuses ("sanitizer is incompatible
  with statically linked libc"). `cargo fuzz run --target
  x86_64-unknown-linux-gnu` pins the dynamic-libc target. The workflow now
  builds and fuzzes again (run 45690709031). On that first run the TypeScript
  target found an input that trips a `debug_assert!` inside the upstream
  `oxc_parser` 0.146.0 lexer (`trivia_builder.rs:62`, `comment.is_pure()`).
  Release builds compile debug assertions out, so the shipped binaries do not
  panic on it; the weekly job stays red until the upstream assertion is fixed
  or the input is handled, and this entry does not call the fuzz job green.

### Fixed (P1-C precision round, proposed 1.3.0)

- **A helper file with no test is no longer read as a fragment.** The script
  reader wrapped every import-only helper passed alongside the PoC as
  `it("fragment")` and flagged RG08 on it. Script mode now requires an
  executable top-level statement (or a `main` call), and auto-detection only
  wraps the unit's first file, not its imported helpers.
- **A test title that says the attack is blocked is a control test.** Titles
  with `blocks`, `blocked`, `denies`, `cannot`, `does not allow`, `not
  allowed` or `must fail` join the existing `secure`/`control`/`prevents`/
  `rejects`/`fails when` class, so RG01/RG02/RG03/RG04/RG06 do not fire on
  them. A leading ✓/✔ (the secure-suite convention) is included.

## [1.2.0] - 2026-11-25

### Added (P1-C, 1.2.0)

- **Four readers for the PoCs judges receive.** A Rust `#[test]` that calls
  program functions directly is checked (the direct call is modelled as the
  exploit transaction); a Rust `fn main` that drives a PoC framework
  (`poc-framework`, `LocalEnvironment`, `Environment::…_client`) is read as one
  test; a TypeScript script that drives an Anchor/web3.js/LiteSVM client is read
  as one test, with `main()` inlined; and `check --fragment <file>` wraps a
  pasted fragment as one test body. A `.rs`/`.ts`/`.js` file given explicitly
  that has no top-level test is auto-detected. The report gains
  `fragment: true` when the boundary is the tool's.
- **`tests/precision_floor.rs`** enforces the severity floor in
  `docs/precision.md`: a rule ships at `error` on Solana only when its fresh
  held-out Wilson lower bound is at least 0.80.
- **`eval/solana-poc-v2/`** is the sealed fresh corpus: 81 counted units (28
  judged, 53 exploit-by-construction), pinned before the first `src/` change.

### Changed (P1-C, proposed 1.2.0)

- **RG01, RG04 and RG06 ship at `note` on Solana.** Their P1 PoC held-out
  precision was 16.7%, 0% and 0%; a rule at `error` now needs a fresh held-out
  lower bound of at least 0.80. The Solidity severities are unchanged. The
  catalog gains `solana_severity()`; the generated rule pages say which ids
  moved.
- **RG01 no longer counts an attacker-signed grant as a harness grant.** An
  attacker that initialises the program as its own admin, or re-initialises
  itself, took the role through the bug; that is the exploit, not the harness.
- **RG04/RG06 fixtures and preconditions.** A write of an account a later
  initialise/create instruction sets up is not reported. A precondition
  written while setting up is reported at `note` with `Precondition
  fabricated:` and says the drained balance never passed through the program.
- **RG10** accepts a read of the same account before the attack as a baseline,
  whatever the local is called, not only a name like `before`.
- **Control tests** (expects failure, or a title saying `secure` / `control` /
  `prevents` / `rejects` / `fails when`) no longer fire RG01, RG02, RG03, RG04
  or RG06; RG08 still applies.
- **A fresh keypair** the test never gives a role (by a grant, a role field, an
  initialise/configure call, or a declaration) is not privileged. A role
  granted by another signer, or shown by a role-named signer of a gated
  instruction, still is.

### Fixed (P1-C, proposed 1.2.0)

- **Fragments**: bare statements and `it()` blocks pasted into an issue parse.
- **Scripts**: an Anchor script with `main()` is no longer silent.
- **PoC-framework binaries**: `execute_as_transaction` is a transaction with
  its signers and instructions; `LocalEnvironment` is a harness and
  `Environment::devnet_client` is a live cluster.
- **RG08**: the rule's scope is the exploit part of the trace, matching its own
  definition; the study rubric is updated to agree.
- **Docs**: the rule pages and README example blocks are regenerated for the
  1.2.0 severities and the four readers.

## [1.1.0] - 2026-11-25

### Added

- **`rules` and `explain` print measured precision per language.** The rule
  catalog embeds `eval/solana/measured.json`; a rule with no fresh or held-out
  label prints `unmeasured`, never 100%. The JSON rule rows gain a `measured`
  object keyed by language with `status`, `tp`, `fp`, `labelled`, `precision`,
  `wilson95`, `split`, `population` and, for cells with fewer than five labels,
  `count_only` (printed as `k/n (n<5, count only)`, never a percentage). The
  Rust and Anchor TypeScript numbers are the held-out split of the Solana PoC
  study (`eval/solana-poc/`), not the earlier test-suite measurement, which
  stays published in `eval/solana/RESULTS.md`; the Solidity number uses only the
  fresh (out-of-sample) corpus. `docs/precision.md` states the population and
  the limits, and the generated rule pages carry the same line.

### Changed

- **`rules --format json`: `languages` lists `javascript`** for every rule
  that checks Solana tests. The tool already read JavaScript Anchor/web3.js
  tests; the list said only `rust` and `typescript`. `eval/results/rules-v0.6.0.json`
  is regenerated (only `languages` and the new `measured` objects change; the
  precision tables and the R3 check are unchanged).

### Fixed

- **Release workflow:** the `checksums` job did not list `verify` in `needs`, so
  the version it repacks with was empty; and `scripts/package-release.sh` wrote
  the zip to a relative output directory from inside the staging directory.
  Both were caught by the 1.1.0 dry runs, before any tag. A regression case in
  `scripts/test-package-release.sh` covers the relative output directory.
- **Attestation test on Linux/macOS:** the fake `gh` in
  `scripts/test-verify-attestation.sh` was not executable, so `command -v gh`
  found the runner's real `gh`. The Action itself runs the script with `bash`
  and was not affected.
- **CI package check** now allows `eval/solana/measured.json`, which the crate
  embeds for `rules`/`explain`.

### Documentation

- **Solana PoC measurement (P1-A redo, 2026-11-25).** `eval/solana-poc/`
  measures the frozen 1.0.4 rules on 99 public Solana PoC units (12 judged,
  82 exploit-by-construction, 5 patched negative controls) from 45 pinned
  sources, preregistered before any run or label. The tool reads 1 of 12
  judged PoCs (8.3% [1.5-35.4]) and 72 of 82 exploit-by-construction ones;
  held-out precision over all rules is 46/106 = 43.4% [34.4-52.9], with RG08
  29/30 and RG09 7/7 against RG01 2/12, RG02 8/30, RG04 0/16 and RG06 0/6.
  `docs/precision.md` carries the summary (checked by `tests/docs.rs`).
  No rule logic changed.
- **Correction.** `eval/solana/{README,RESULTS}.md` and `docs/precision.md`
  said a public Solana PoC corpus does not exist in a form the tool reads.
  That was wrong: the search checked three repositories and stopped, and the
  Neodyme workshop PoCs it cited are unsolved templates. The text now says so
  and links the PoC measurement.
- **P1 Rust/Anchor TypeScript measurement.** Four pinned public test suites,
  174 flags, 133 sampled, 63 held-out labels, Wilson 95% intervals per rule and
  language. The report says plainly that the corpus is test suites, not PoCs,
  and records the missing PoC corpus as a gap rather than widening the claim.
- **Correction.** `docs/precision.md` said the `264ca72` solana-program-library
  pin had five `program/tests` directories; at that commit only `token-lending`
  and `governance` have one. The text is corrected.

## [1.0.4] - 2026-11-22

A security and robustness release, from a self-review of 1.0.3. No rule id,
flag, default or output field changed; the JSON and SARIF formats are
unchanged. Reporter: self-review.

### Security

- **`verify-fix` reads `ffi` from TOML under a conservative key
  normalization.** Foundry resolves case and separator aliases: `FFI`, `Ffi`,
  `ffi_` and `ffi__` all set `ffi` (verified against forge 1.5.1). The guard
  applies a deliberately coarser normalization than Foundry (lowercase ASCII;
  keeps ASCII alphanumerics only, dropping Unicode too), which catches every alias Foundry
  resolves and also refuses some spellings Foundry treats as unknown (`f_f_i`). Only
  exactly `ffi` with the boolean value `false` is accepted, a boolean `true`
  is refused, any other value is refused conservatively, and every
  non-canonical spelling is refused whatever its value. The scan is document-wide: spacing, tabs, quoted keys,
  dotted keys, inline tables, the top-level table and profiles the program has
  never heard of are all covered. Foundry's global config (`~/.foundry/foundry.toml`, or
  `%USERPROFILE%\.foundry\foundry.toml`), the root tree, the `--patched` tree
  and the copy after `--patch` are checked before the tree is used, with the
  global config and both copies parsed again immediately before each forge
  start. A `foundry.toml` that does not parse is
  refused rather than assumed off. A config in an ancestor directory of the
  temp copy is **not** checked; on Windows Foundry may resolve the OS known
  profile folder while this check uses `USERPROFILE`/`HOME`, so the two can
  differ; `docs/threat-model.md` H5 records both residuals.
  `FOUNDRY_FFI=false` is not described as a control: Foundry documents the
  variable as an explicit exception to its environment overrides. Tests:
  `ffi_is_seen_however_toml_spells_it`,
  `foundry_key_aliases_and_non_boolean_ffi_values_are_refused`,
  `ffi_is_refused_in_the_root_the_patched_tree_and_after_a_patch` (17 exact
  and alias spellings),
  `a_global_config_with_an_ffi_alias_is_refused_before_forge_starts`,
  `a_minimal_top_level_ffi_alias_is_refused_before_forge`
  (`src/verify_fix.rs`, `tests/verify_fix_ffi.rs`).
- **Write `fs_permissions` and its aliases are refused, closing the
  config-rewrite path.** A PoC could set `fs_permissions = [{ access =
  "read-write", path = "C:/" }]` and use `vm.writeFile` to rewrite the other
  copy's or the global config to an ffi alias between the two runs; the key
  itself has aliases too (`FS_PERMISSIONS`, `FS-PERMISSIONS`, `fsPermissions`,
  `fs_Permissions`, `Fs-Permissions`, `fs__permissions`, the quoted key
  `"fs.permissions"`, and spaces), which Foundry resolves to the same setting.
  The unquoted dotted form `fs.permissions = ...` parses as nested
  `fs`/`permissions` keys; neither Foundry nor the guard resolves it as
  `fs_permissions`, so there is no gap. Any key normalized to `fs_permissions` must be
  the exact spelling, and every entry in every checked config must grant
  exactly `access = "read"`; a write or read-write entry, a missing or
  non-string access, a non-array value, a non-table entry, or an alias is
  refused before any forge run. Both copies and the global config are also
  re-parsed immediately before each run, which catches a simple rewrite; the
  `fs_permissions` refusal is the primary control. Tests:
  `fs_permissions_must_be_read_only`,
  `write_fs_permissions_are_refused_in_every_config_the_guard_reads`,
  `fs_permissions_aliases_are_refused_in_every_config_the_guard_reads`,
  `a_global_config_with_a_fs_permissions_alias_is_refused_before_forge_starts`,
  `the_alias_cross_run_combination_is_refused_before_forge`,
  `read_only_fs_permissions_reach_forge`,
  `a_rewritten_tree_or_global_config_is_refused_before_the_next_run`,
  `a_global_config_rewritten_by_the_first_run_is_refused_before_the_second`.
- **The dotenv redirect is closed.** Foundry loads a `.env` after it starts,
  and dotenvy does not override an already-set variable. Removing
  `FOUNDRY_CONFIG` therefore let a `--patch` that created `.env` +
  `evil.toml` point forge at an unparsed `ffi = true` config. `FOUNDRY_CONFIG`
  is now pinned to the absolute path of a config the guard checked inside the
  copy (a minimal `[profile.default]` file is created when the tree has none),
  and any `.env` in a copied tree is refused before each forge run. Tests:
  `a_patch_that_adds_dotenv_and_an_evil_config_is_refused`,
  `a_clean_dotenv_is_still_refused`,
  `the_forge_child_gets_the_pinned_absolute_config` (`src/verify_fix.rs`,
  `tests/verify_fix_ffi.rs`).
- **Relative `--patch` and `--forge` paths are resolved before the copy's
  working directory applies.** `--patch ../fix.diff` (outside `--root`) and a
  `--forge` value containing a separator keep working; a bare `forge` keeps
  PATH lookup (`src/verify_fix.rs`, `tests/verify_fix_paths.rs`).
- **The host policy is enforced in the library.** `verify` refuses a request
  with no `HostPolicy` before copying a tree or starting forge, so a library
  caller is covered like the CLI (`src/verify_fix.rs`,
  `no_attestation_is_refused_before_forge_is_started`).
- **`--patch` requires git.** `git apply --check` runs first and the
  hand-written fallback applier is gone, so a tree the patch does not describe
  is never run (`src/verify_fix.rs`, `docs/verify-fix.md`).
- **A Foundry config is size-checked before it is parsed.** A tree or global
  `foundry.toml` must be a regular file of at most 1 MiB; a larger one is
  refused before the read (`src/verify_fix.rs`,
  `an_oversized_foundry_toml_is_refused_before_forge_starts`).
- **Each forge run is time- and output-bounded.** A run longer than 10 minutes,
  or one that prints more than 64 MiB of stdout or 1 MiB of stderr, is killed
  and is a `VerifyError` (exit 2), never a fail verdict; the verdict is not
  taken from a truncated log (`wait_forge`,
  `a_forge_that_runs_past_the_timeout_is_killed_and_is_not_a_verdict`,
  `a_forge_that_floods_stdout_is_killed_and_is_not_a_verdict`).
- **The copied tree is bounded.** The project or `--patched` tree is
  attacker-controlled; the copy is capped at 50 000 files, 512 MiB in total,
  50 000 directories and 64 levels deep, checked from metadata while copying,
  so a hostile tree cannot fill the disk with files or empty directories before
  forge's own limits apply (`copy_tree`, `copy_tree_with_limits`,
  `the_copy_file_byte_and_directory_caps_are_enforced`,
  `a_tree_larger_than_the_copy_limit_is_refused_before_forge_starts`,
  `a_tree_deeper_than_the_copy_limit_is_refused_before_forge_starts`).
- **MCP framing is bounded.** `Content-Length` is refused above 8 MiB before
  any allocation. The server writes a JSON-RPC error and stops (exit 2): it
  does not claim to resynchronise past a body it refused, so a following ping
  is not served. A header line is capped at 8 KiB; empty lines are skipped in a
  loop instead of by recursion (`src/mcp.rs`, `tests/mcp_stdio.rs`).
- **Control characters and bidi formatting from source and claims do not
  reach terminal output.** The text, Markdown and evidence-card renderers
  replace newline, carriage return, tab and U+2028/U+2029 with a space, and
  drop other Unicode control characters plus the bidi controls U+061C, U+200E,
  U+200F, U+202A-U+202E and U+2066-U+2069, from finding messages, evidence,
  paths, suite and test names, claim text and evidence, suppression notes and
  parse errors, before any colour wrapper. A Linux file name containing a
  newline can no longer fabricate a report line. JSON and SARIF keep their
  serde escaping (`src/render/mod.rs`,
  `control_characters_in_source_never_reach_text_or_markdown_output`,
  `a_newline_or_bidi_in_a_path_cannot_fabricate_a_report_line`).

### Fixed

- **Input caps.** 8 MiB per source file (from metadata, before the read),
  128 MiB and 20 000 files per run, 64 levels deep, and 16 MiB for a
  `--report`, `--claims`, `--declaration` or `--config` file. Every error names
  the limit (`src/project.rs`, `an_oversized_source_file_is_refused_by_name_before_it_is_read`).
- **Policy inputs must be regular files.** The 16 MiB cap alone did not bound a
  FIFO: it has length zero, so `read_to_string` blocked forever. The type is
  now checked with `symlink_metadata`, a FIFO is refused before it is opened,
  and a symlink is refused too. The check is not atomic with the open; policy
  files must come from a trusted location (`src/project.rs`,
  `a_non_regular_policy_input_is_refused_by_name`,
  `a_fifo_policy_input_is_refused_without_blocking`).
- **The trace is no longer quadratic in test count.** A suite base (state
  initializers, constructors, `setUp()` and callbacks) and the RG15 whole-file
  fee-concession fact are computed once per suite; the test-function
  duplicate check uses a set. The 5 MB / 40 000-function adversarial case is
  enabled instead of ignored, and a 12 000-function case (serialised with the
  other size tests so the measurement is stable) has a 5 s release bound and a
  120 s debug bound the old quadratic run cannot meet (`src/trace.rs`,
  `src/project.rs`, `src/engine.rs`, `tests/adversarial.rs`).
- Deleted the dead no-op context-line branch in the removed fallback applier.
- `verify-fix` config errors name the offending alias key and display paths
  with one separator style on Windows.

### Changed

- `verify_fix::Request::host` is `Option<HostPolicy>`; `None` is refused by
  `verify`. The library API is documented as unstable, and this is the change
  that puts the host decision inside the library.
- `#![forbid(unsafe_code)]` on the library and all three binaries.
- CI has an MSRV job that reads `rust-version` from `Cargo.toml` (`1.95`, the
  1.95.0 minimum) and runs `cargo test --locked` on that toolchain. The weekly,
  non-gating `cargo-mutants` job over `src/rules/`, `src/claims/`, `src/bind/`
  and `src/verify_fix.rs` lives in its own `mutants.yml` workflow with a
  schedule and `workflow_dispatch`, so the regular CI jobs do not run weekly
  (`docs/test-quality.md`).

### Tests

- `tests/verify_fix_ffi.rs`: 17 exact and alias spellings × the root, the
  `--patched` tree and the post-patch tree, each asserting exit 2 and an
  absent fake-forge marker, plus a benign control that reaches forge; a fake
  HOME whose global config enables ffi, one per spelling; the
  `fs_permissions` alias matrix (root with write and read-only values,
  `--patched`, post-patch, global); the alias global-config cases; the
  minimal top-level `FFI = true` and the `FS_PERMISSIONS` + `FFI` combination;
  a first run that rewrites the global config, asserting exit 2 and exactly
  one forge invocation; a patch that adds `.env` + an ffi config (refused); a
  clean `.env` (refused by policy); the pinned absolute `FOUNDRY_CONFIG` the
  child actually receives; a 2 MiB sparse `foundry.toml` refused before the
  read; write/read-write `fs_permissions` refused in the root, `--patched`,
  post-patch and global configs; and a read-only control that reaches forge.
- `tests/verify_fix_paths.rs`: a relative `--patch` outside `--root`, a
  relative `--forge` with a separator, and a patch that `git apply --check`
  refuses (exit 2, no forge, original tree untouched).
- `tests/verify_fix_copy_limits.rs`: a sparse tree over 512 MiB and a tree 70
  levels deep, both refused before forge starts.
- `tests/mcp_stdio.rs`: the stdio binary answers a 9 MB `Content-Length` with
  a JSON-RPC error, stops on that refusal (not on the body's line cap), does
  not serve the following ping, and exits 2.
- Adversarial: raw ESC in a Solidity string literal, a 1 GiB sparse file, a
  non-regular policy input, a FIFO policy input with a deadline (Unix), the
  enabled 5 MB case and the 12 000-function bound, with the size/timing tests
  serialised.
- Unit tests for the TOML `ffi` scan under Foundry's key normalization, the
  alias and non-boolean refusal, the host refusal, the global config,
  `fs_permissions` read-only enforcement (including non-table entries and
  non-string access), per-run revalidation of a rewritten tree/global config,
  the copy file/byte/directory/depth caps, relative forge paths, regular-file
  inputs, the source count/total/depth caps, forge timeout and stdout flood,
  bounded frames, empty-line looping, newline/bidi sanitization and claim-cell
  sanitization.
- `docs/threat-model.md` guarantees and hypotheses, and `docs/limitations.md`,
  updated to what is now tested, with the remaining unverified items marked.

## [1.0.3] - 2026-11-21

A correctness release. Five of the eight adversarial cases recorded as ignored
in 1.0.2 now pass and are enabled; the parser no longer lowers statically dead
branches or statements after an unconditional `return`/`revert`, and a claim
field named in both places is the error docs/claims.md always said it was. No
rule id, flag, default or output field changed.

### Fixed

- **Statically dead code is not lowered.** `if (false) { vm.prank(admin); }`
  used to reach the trace, so a dead prank could contradict an attacker claim
  (RG02). A branch whose condition is a boolean literal is now lowered only when
  it runs; a dynamic condition keeps both sides, as before. `while (false)` and
  `for (…; false; …)` bodies are skipped too.
- **Statements after an unconditional `return` or `revert` are dropped.** An
  assertion after `return;` could count as impact evidence and mark a drain
  claim SHOWN. A return in one branch of a dynamic `if` still falls through, so
  the branch is not treated as ending the function.
- **A claim field named both inside and outside a nested `claims:` block is an
  error.** `Raw::flatten` silently preferred the outer value; docs/claims.md
  says the duplicate is an error, and now it is.
- **A `claims.yaml` that disagrees with the report's front matter is an error.**
  The file used to win silently, so one finding could state two claim sets.
  When both parse as claims and differ, `check` exits 2 naming both sources;
  agreement is accepted.
- **Source discovery is case-insensitive on Windows and elsewhere.** `.SOL`,
  `.Rs`, `.Move` and upper-case TypeScript extensions are found, and `.d.ts`
  declaration files remain excluded.
- Simplified the `vm.label` classification in `identity.rs` (clippy's
  `nonminimal_bool`).

### Tests

- Enabled five ignored adversarial cases: the dead prank, the assertion after
  `return`, the assertion inside `if (false)`, the duplicate claim field and
  the claims/front-matter disagreement.
- New parser unit tests for statically dead branches and unreachable code.
- New claims unit tests for the duplicate-field error.
- New property test: a literal-condition branch reaches the trace exactly when
  it can run.
- New unit test for case-insensitive source extensions.

Three tracked gaps remain ignored and unchanged: a privileged prank inside a
helper contract the test calls, an address round-tripped through
`abi.encode`/`abi.decode`, and super-linear time on very large files.

## [1.0.2] - 2026-11-19

A security and fix release. RG02 now catches a prank as a contract the PoC
deploys from its own file (#17). `--changed-since` and `verify-fix` no
longer let an untrusted repository or patch run a program or write outside
the copy. New adversarial, fuzz-corpus and property tests ship with it; eight
adversarial cases the checker gets wrong today are committed as ignored tests
with their inputs (`cargo test -- --ignored`), so the gaps are on record. No
rule id, flag, default or output field changed, and the published precision
numbers are unchanged (re-measured on this build).

### Security

- **`--changed-since` no longer lets a repository's own config run a program.**
  A `.git/config` in the working tree could set `core.fsmonitor`, which git
  runs on an index refresh, and a `filter` attribute in `.gitattributes` or
  `.git/info/attributes` could name a clean filter, which git runs for a
  worktree comparison. Both ran. Every git call now goes through one helper
  that turns `core.fsmonitor` off. git is no longer asked to compare the
  worktree: realism-gate lists the blob ids at the revision (`ls-tree`) and
  hashes the current files with `hash-object --no-filters`, then compares the
  ids itself. A file that differs from the revision only in line endings is
  listed, which is checked rather than missed; a symbolic link is listed
  without being read. `tests/security.rs` plants each program and asserts it
  does not run.
- **`--target-commit` and `--changed-since` values that start with `-` are
  refused** (exit 2). Tested; this was already enforced, and is now a regression
  test.
- **`verify-fix` refuses a patch that creates a symbolic link, and a patch
  over 8 MiB.** `git apply` turns a mode `120000` entry into a link whose target
  is not checked, so a later read could leave the temp tree. The check runs
  before any apply. The size cap stops a huge patch being read whole into
  memory, with a clear error. A project symlink is not copied (already true;
  now tested), and drive-letter, verbatim and UNC spellings of an absolute path
  are tested as refused.
- **The host decision for `verify-fix` is pinned by tests.**
  `REALISM_GATE_SANDBOX=1` (and the `/.dockerenv` and `/run/.containerenv`
  markers) still count as an attestation, and `docs/verify-fix.md` says so. The
  policy is unchanged; `tests/verify_fix_limits.rs` makes a change visible.
- **Every third-party action in the workflows and `action.yml` is pinned to a
  commit SHA.** Each `uses:` line names the commit and its version in a comment
  (`# v7.0.1`), and the major version is unchanged. Two `taiki-e/install-action`
  tags are named after the tool, with no version tag on the same commit, so
  their comment says `cargo-audit tag` and `cargo-binstall tag`. Local `./`
  references are not affected.

### Fixed

- **RG02 fires on a prank as a contract the test deployed from a type in its
  own file (#17).** `vm.prank(address(vault))` and `vm.startPrank(address(vault))`
  with `vault = new Vault()`, where `Vault` is defined in the PoC file, was
  read as a helper and not as the protocol, so the attacker claim was SHOWN.
  It is now flagged, and the claim is CONTRADICTED. Three cases stay quiet: a
  contract named for the attacker, a contract the attacker deploys under
  `startPrank(attacker)`, and a hard-coded literal address (unchanged, out of
  scope). The published measurements do not change; see the PR for the
  before and after numbers.

### Documentation

- **SECURITY.md states the guarantee per command.** It said the tool "runs no
  Solidity", which was true of `check` and false of `verify-fix`, which runs
  `forge` on the PoC. The table now says what each command executes and what
  it reaches on the network.
- **`docs/threat-model.md` is new.** A short STRIDE-light model: assets,
  attackers, trust boundaries with `file:line` references, the guarantees and
  what proves each one, and the open hypotheses with their status.

### Tests

- **`tests/adversarial.rs`: PoCs and reports written to fool the checker.** It
  covers a privileged address reached through a local variable, a helper
  contract, and an `abi.encode`/`abi.decode` round trip; a prank and an
  assertion inside `if (false)` or after `return`; a claims file and front
  matter that disagree; a non-ASCII identifier; a 5 MB file; and a deeply
  nested expression. Each case states what the tool should do. Eight cases fail
  today and are `#[ignore]`d with the reason, and the inputs are listed in the
  pull request. No rule changed.
- **Fuzz targets for every parser, in `fuzz/`.** One cargo-fuzz target each
  for the Solidity, Rust, TypeScript and Move frontends, the claims YAML and
  front matter (with the prose heuristics), and `realism.yaml`. The property is
  that no target panics. The crate is excluded from the main workspace, so a
  normal build needs no nightly. Its seed corpus is copied from the test
  fixtures and examples.
- **`tests/fuzz_corpus.rs` replays the corpus on every `cargo test`.** It runs
  the same target bodies over each seed and over a fixed set of deterministic
  mutations. cargo-fuzz does not run on Windows, so this is the check that runs
  everywhere.
- **`fuzz.yml`, a weekly five-minute fuzz run per target on Linux.** It uploads
  crashing inputs as an artifact.
- **Property tests (`proptest`) in `tests/properties.rs`.** For generated inputs,
  not only the fixtures: the JSON report does not depend on the order the files
  are given; adding an unrelated test function does not change the findings of
  the tests already in the file; every JSON report validates against
  `docs/output-schema.json`, and every SARIF log has the keys SARIF 2.1.0
  requires. The schema checker moved to `tests/support/` so both tests share it.
- **`docs/test-quality.md`: line coverage and the mutant count for the rule
  code.** Whole-crate line coverage is 87.77%; the least-covered rule files are
  listed. Mutation outcomes are not recorded yet: a full `cargo mutants` run
  takes hours here, so the page says so rather than estimating a survival rate.
  Linked from `CONTRIBUTING.md`. Nothing is gated on these numbers.

## [1.0.1] - 2026-11-19

A patch release: fixes, tests and documentation. No rule, flag, default or
output field changed.

### Changed

- **Claim-binding precision is quoted with its out-of-sample number first.**
  `docs/precision.md`, `docs/limitations.md`, the README and
  `eval/claims/REPORT.md` now state 91.0% (n=100, [83.8-95.2]) for the first
  1.0.0 build, before the nine misses this corpus exposed were fixed, next to
  the 98.9% (n=91) measured afterwards on the same pairs. The 1.0.0 entry below
  quoted only the second number. No code change.

### Fixed

- **The verify-fix tests no longer share a temporary directory.** A copy of a
  project tree now gets a name that no other copy in the process can have (the
  process ID and a counter), and `create_dir` refuses an existing directory.
  The verify-fix tests run in `tempfile` directories of their own. This is the
  cause of the intermittent `The current directory is invalid.` failure of
  `a_passing_poc_means_the_fix_does_not_hold` on windows-latest: a test could
  remove a directory another test's forge was running in. The retry around
  spawning forge is kept.
- **Stale version wording in the docs.** `docs/limitations.md` and
  `docs/declaration.md` said "in v0.1" about current behaviour. The statements
  are unchanged; only the version phrase is gone.
- **Empty claims are tested.** An empty `claims.yaml` and an empty front-matter
  block are refused as "no claims" (exit 2), as before, and the tests pin that.
  A privileged prank that contradicts an "any user" attacker claim is tested
  end to end on the command line.
- **Dependencies.** serde-saphyr 2.0.0 to 2.1.1 and toml (Dependabot #15).
  The empty-input tests above pass on both versions.

## [1.0.0] - 2026-11-13

The claim release. `check` still reads the test; with `--report` it now reads
the finding too and binds each claim it makes to the evidence the PoC does or
does not contain. The output is a claim table and, on request, a reproducible
evidence card. It is still not a validity oracle, and there is still no score.

### Added

- **Claim table with `--report`.** The finding's claims are resolved from
  `--claims FILE`, then `claims.yaml` next to the report, then a YAML
  front-matter block, then heuristics labelled inferred. One row per claim
  field, statuses `SHOWN`, `NOT SHOWN`, `CONTRADICTED`, `NOT CHECKABLE`. The
  predicate behind every field is documented in
  [docs/claims.md](docs/claims.md#the-predicate-table).
- **`claims.yaml` (schema `realism-gate.claims/v1`):** `attacker`, `impact`,
  `asset`, `amount`, `preconditions`, `cited`, `severity`, `fix`. The same
  block is accepted as front matter, flat or under a `claims:` key.
- **`realism-gate init-claims FINDING [--out FILE] [--force]`:** writes a
  commented template from the report's headings and backticked identifiers.
- **`--card FILE` and `--card-json FILE`:** the evidence card, schemas
  `realism-gate.card/v1` for the JSON twin. Tool version, rule-set hash, PoC
  sha256, report sha256, claims sha256, target commit, the claim table and the
  exact rerun command. Signed by nothing; reproducible by command. See
  [docs/evidence-card.md](docs/evidence-card.md).
- **The additive JSON fields `claims` and `claim_binding`** in
  `realism-gate.report/v1`; the schema's existing fields are unchanged. SARIF
  and Markdown keep their rule findings (claims are not SARIF results).
- **MCP `check_claims`**: takes a report, an optional claims file, an optional
  PoC and `fail_on`, and returns the full report JSON, whose `claims` field is
  the table. `check_poc` is unchanged.
- **Action inputs `report`, `claims` and `card`**, and outputs
  `claim-binding`, `claims-outcome`, `card`, `card-json`.
- **`examples/rain-usdr/`**: the RAIN-USDR case study as a runnable acceptance
  fixture — the report, its structured `claims.yaml`, the four-behaviour
  Foundry test, the cited target sources, `make-target-repo.sh`, and the golden
  `card.md`/`card.json` generated by `tests/docs.rs`.
- **Claim-binding precision published** in
  [docs/precision.md](docs/precision.md#claim-binding): impact field
  98.9% on 91 flagged rows, Wilson 95% [94.0-99.8], 120 public PoC +
  incident-record pairs. Corpus, rubric and freeze in
  [`eval/claims/`](eval/claims/REPORT.md).
- Regression tests for claims parsing, binding predicates, exit codes, the
  generated README block, the golden card and schema validation of real
  structured and inferred output.

### Changed

- **`check` exit status.** `1` now also means any `CONTRADICTED` claim or an
  inferred binding. `--fail-on` does not suppress a claim failure;
  `--no-fail-on-claims` is the documented escape hatch. `2` still means a
  usage, input, configuration or declaration error.
- **The `RESULT` line is claims-aware.** A claims failure prints
  `RESULT FAIL (claims: ...)` instead of `RESULT PASS`, even with
  `--fail-on never`.
- **MCP drops `check_finding` and the `vg` shell-out.** `VG_BIN` is gone. The
  server has `check_poc` and `check_claims`.
- **The action's floating tag target is `v1`**, and the action's default
  version is `v1.0.0`. The `v0` tag stays on the last 0.x release.
- **`combined/action.yml` and `examples/workflows/gates.yml` are deleted.**
  The combined action ran `viability-gate`; there is no cross-repo pin left.
- **`RELEASING.md` records the 1.0 criteria** (schema v1, stable rule ids,
  published claim-binding precision, crates.io equal to the GitHub release,
  Action tag `v1`) and has a checklist step for the precision page.

### Unchanged

- **Rule ids RG01-RG20, their slugs, severities and semantics.** No rule was
  added, removed, renamed or re-graded in 1.0.0.
- **JSON schema 1 and SARIF for rule findings**, additive fields aside.
- **`check` never runs a test, never builds one and never touches the
  network.** `verify-fix` is still the only command that runs forge.
- **No score.** Four claim statuses and a table, not a number.

### Not claimed

- **The 98.9% is one field.** It is impact (drain) on 91 flagged rows of 120
  public PoC + incident-record pairs. The corpus labels are a frozen mechanical
  rubric, not truth. The attacker field is **not interpretable** with those
  labels, so no attacker precision is claimed; `amount` is `NOT CHECKABLE` by
  design. There is no recall number and no overall-outcome number.
- **The three realism-gate-killed rejection rows (R-034/35/36)** are pointers
  plus expected status only. Their inputs are private and are not in this
  repo, so they are not run here.
- **A card is not a proof.** It binds files; it does not sign them, date them,
  or say the bug is real or payable.
- **A non-fix `NOT SHOWN` row does not by itself exit non-zero** in 1.0.0. The
  outcome says `INCOMPLETE`; gate on `claims.outcome` from the JSON if you need
  every claim shown.
- **A `SHOWN` row is not a validity verdict.** It means the evidence the
  predicate looks for is present, and no more.

## [0.6.1] - 2026-11-10

A packaging patch. 0.6.0 was tagged and its release workflow failed, so no
0.6.0 GitHub release exists; 0.6.1 ships the same checker with the archive
fixed. The v0.6.0 tag is not moved or deleted.

### Fixed

- **The release archives carry all three declared binaries.** 0.6.0's archives
  contained `realism-gate` and `rgate` but not `realism-gate-mcp`. The release
  run [42700992290](https://github.com/KhomDev/realism-gate/actions/runs/42700992290)
  passed `verify`, all five `build` jobs and `checksums`, then failed all three
  `install test` jobs with
  `cargo-binstall: ERROR resolve: When resolving realism-gate bin realism-gate-mcp is not found`;
  `publish the release` was skipped. `cargo binstall` installs every binary
  a crate declares, so an archive missing one is not installable. The build
  step now reads the binary list from `Cargo.toml` (`scripts/declared-bins.sh`)
  and packages every entry.
- **The install check asserts the binaries.** `scripts/install-check.sh` reads
  the same list from `Cargo.toml` and fails the run if an archive, or an
  install from it, is missing a declared binary. A dry run of the release
  workflow now catches this class of failure before a tag.
- The release notes said "Two binaries". They now name all three.

### Added

- **[RELEASING.md](RELEASING.md)**: the published cadence and compatibility
  policy. Patch releases for fixes only; at most one minor per week; a minor
  needs a named milestone and a changelog entry; the 1.0 criteria; the
  mandatory `workflow_dispatch` dry run before a tag; a published tag is
  never moved. Linked from the README and CONTRIBUTING.

### Changed

- `action.yml` and `combined/action.yml` default to `v0.6.1`, so `@v0` runs
  this release. `tests/docs.rs` keeps that equal to the crate version.

## [0.6.0] - 2026-11-09

The gate review. The checks are still a PoC-structure filter, not a validity oracle. What changed is the bypasses that filter used to miss, and the ways a repo under review could turn the filter off.

### Added

- **RG04** now flags `stdstore` (`checked_write` / `write`), `setArbitraryStorage` and `copyStorage` the same way as `vm.store`. A direct storage write is an error in the exploit and in `setUp()`.
- **RG09** flags `assertGt(balance + 1, before)` and the same shape through a local. The comparison passes when the balance did not fall.
- **RG19 `setup-hides-storage-write`.** `setUp()` pranks as a role and also writes protocol storage. Moving both out of the test body is an error.
- **RG20 `missing-citation`.** With `--target` and `--target-commit`, import paths, contract names and called functions have to exist in that tree at that commit. The check reads git and does not run the protocol. Without those flags it does not run.
- **`verify-fix` is two-sided.** The PoC must pass on a copy of the unpatched tree and fail on the patched tree. A PoC that fails on both sides is not reported as a fix. The verdict is forge's JSON plus its exit code.
- Regression fixtures for each of those bypasses.

### Changed

- Inline `realism-gate: allow` comments are ignored unless `--trust-inline-allows`. A `realism.yaml` or `realism-gate.toml` inside the repo under review is not applied. `--declaration` and `--config` have to point outside that tree.
- `verify-fix` refuses a patch path that is absolute or contains `..`, refuses `foundry.toml` with `ffi = true`, and refuses to run on the host unless `--sandbox` or `--allow-host`. See `docs/verify-fix.md`.
- The MCP server rejects a `path`, `poc`, `finding` or `declaration` that starts with `-`, puts paths after `--`, and does not load config or a declaration from the working tree. Tool output is fenced as data.
- The GitHub Action splits `args` without globbing and passes paths after `--`.
- RG02's fix text no longer says to move a privileged prank into `setUp()`.

### Not a validity oracle

A clean `check` still means no known pattern fired. `verify-fix` still only compares one forge test before and after a patch.

## [0.5.0] - 2026-11-09

Economic realism, less RG03 noise, Move tests, and an opt-in way to run the PoC against a patch. `check` still does not execute a test and still has no network code.

### Added

- **RG15 `profit-ignores-costs`.** A profit assertion that does not subtract a fee, slippage or gas cost the test itself computes, or that a sibling test shows disappears once a fee applies.
- **RG16 `implausible-amount`.** `deal` / `mint` of at least 10^30 raw units, or at least 10^27 on a fork pinned to a block. The bounds are fixed. The chain is not read.
- **RG17 `unevidenced-setup`.** `ship`, `dock`, `push`, or a stand-in deployment, with no `deployment.evidence` entry in `realism.yaml` for that contract or actor. `source` is required. The tool does not read protocol docs.
- **RG18 `revert-only`.** The only assertion is `vm.expectRevert`, or a Move `#[expected_failure]` with no `assert!`.
- **Move tests** (Sui `test_scenario` and Aptos `#[test(signer)]`): RG01, RG02, RG06, RG08, RG10, RG18. Not a compiler.
- **`verify-fix`.** Opt-in. Applies a patch to a copy of the tree, or uses a patched directory, runs `forge test`, and requires the PoC to fail. A compile error is not a failed PoC.
- **Combined action** (`combined/action.yml`) that runs realism-gate and `vg check`, writes one SARIF file and one pull-request comment. Example workflow in `examples/workflows/gates.yml`.
- **Agent integration.** `skills/realism-gate/SKILL.md` and `realism-gate-mcp` (`check_poc`, `check_finding`). Install notes in `docs/agents.md`.
- A vhs tape at `docs/demo.tape`.

### Changed

- **RG03** is a warning only when the deployer (or the Solana setup key) calls something named like an access-controlled function. The same pattern on an ordinary call is a note. On the six review PoCs that used to raise 9 RG03 warnings, all 9 are now notes.
- `deployment.evidence` in `realism.yaml` (version stays 1). An entry silences RG17 for that name.

## [0.4.0] - 2026-11-06

Anchor. realism-gate now checks Anchor's TypeScript proof-of-concept tests,
the mocha or jest suites `anchor test` runs, and the two Anchor test crates
in Rust, with the same rule ids, output and suppressions. The Solidity and
Rust findings, and the JSON/SARIF output, are unchanged.

### Added

- **Anchor TypeScript tests.** `.ts`, `.mts`, `.cts`, `.js`, `.mjs` and
  `.cjs` files that import a Solana package (`@coral-xyz/anchor`, anything
  under `@solana/`, bankrun, LiteSVM) are parsed with oxc. Other JavaScript
  in the tree, such as a Hardhat suite, is not read. Each `it(..)` /
  `test(..)` is checked when it drives a harness: an Anchor program client,
  web3.js, bankrun or LiteSVM.
- Mocha's order is part of the trace: the file's top level, `describe`
  bodies, `before` hooks and the tests above a test run before it, as mocha
  runs them, then `beforeEach`. A test whose title says it sets up
  (`it("is initialized")`) is the setup of the tests after it, not a PoC of
  its own. Helpers (functions, arrow functions bound to a name, class
  methods) are inlined from the test's file and TypeScript files under
  `tests/`.
- The TypeScript forms of the Solana rules: `.methods.x(..).signers([..]).rpc()`,
  the legacy `program.rpc.x(.., { accounts, signers })`, `sendAndConfirm`
  and `sendAndConfirmTransaction` as transactions with their signers; a role
  field in the `.accounts({ .. })` of an initializing instruction as a grant
  (RG01); `setAccount` and the accounts and programs handed to bankrun's
  `startAnchor` as writes and loads (RG04-RG06); chai, node and jest
  assertions (RG08-RG10); `new Connection(url)` as a live cluster (RG11).
- Anchor's provider wallet signs every `.rpc()` as the fee payer. It counts
  as a signer only when it is the only one or the instruction names it in
  its accounts, so a wallet that is the admin does not make every attacker
  transaction it paid for a privileged one (RG02), and an exploit signed by
  the wallet alone is RG03.
- **Rust:** anchor-client's `program.request()` .. `.signer(&kp)` .. `.send()`
  is a transaction signed by its signers and the client's payer, and
  `Client::new` for a public cluster is a live client (RG11); anchor-litesvm's
  `AnchorLiteSVM::build_with_program` and `execute_instruction(ix, signers)`
  are a program load and a transaction; an `assert_*` helper method
  (`svm.assert_token_balance(..)`) is an assertion.
- Every rule page and `realism-gate explain` show a TypeScript example next
  to each Rust one. `tests/typescript.rs` runs them and fails if one does not
  do what its page says.
- [`examples/anchor-vault-drain`](examples/anchor-vault-drain/tests/vault-drain.ts),
  the Rust example's PoC in Anchor TypeScript, with its output in the
  README.

### Changed

- The Solana pipeline moved from `src/rust/` to `src/solana/`, with the Rust
  frontend in `parse_rust.rs` and the TypeScript one in `parse_ts.rs`. The
  library API is not stable; the CLI and outputs are unaffected.
- `realism-gate rules --format json` lists `typescript` in the `languages`
  of every rule that checks Solana tests.
- `--match-contract` also matches TypeScript suite names, the `describe`
  titles (`vault > withdraw`), which are also the `suite` field.
- RG04 and RG06 name the method as the test spells it (`setAccount`).
- An account owned by the token program is read as a token account (RG06),
  and a value read through a cluster client's `getAccountInfo` or loaded
  with `readFileSync` / `JSON.parse` as copied state, not a write (RG04).
- RG09 no longer reports `assert!(false)` / `assert.ok(false)`, which always
  fails, nor a local that is assigned different values (a flag set in a
  callback).
- RG11 reads a URL held in a local or constant, so `new Connection(ENDPOINT)`
  with `ENDPOINT = "http://localhost:8899"` is local.
- RG10 treats calls that differ only in string arguments
  (`balances(payer, "before")`, `balances(payer, "after")`) as one reading
  taken twice.
- The Action's default release, the docs and the examples point at `v0.4.0`.

### Not covered

- RG07 is not checked in TypeScript either. `Anchor.toml`, tests generated
  in loops, and the signers of spl-token's JavaScript helpers are not read;
  the full list is in
  [docs/limitations.md](docs/limitations.md#in-anchor-typescript-tests).

### Measured

- The precision of the TypeScript rules is **not measured**, as for Rust. As
  a robustness check, Anchor (`33868ff`), solana-developers/program-examples
  (`c0cafc5`) and LiteSVM's Node tests (`c848c56`): 229 files, 292 tests,
  all parsed; reading their findings found five false-positive patterns,
  fixed and pinned by tests
  ([docs/precision.md](docs/precision.md#rust-solana-and-anchor-typescript-tests)).
- Rust: the LiteSVM and solana-program-library findings are identical to
  0.3.0's. Solidity: `scripts/bench-corpus.sh --check` matches
  `bench/defihacklabs.json`, and `eval/run.sh --check` reproduces the flags
  and precision tables on all three corpora unchanged.
- Release binary on the same Windows x86-64 laptop: 6,497,280 -> 7,243,776
  bytes (+11.5%), the TypeScript parser.
- The minimum supported Rust stays 1.95: oxc is pinned to 0.146, its last
  release that builds on it.
- One new licence in the dependency graph: `dragonbox_ecma`, through oxc, is
  under `Apache-2.0 WITH LLVM-exception OR BSL-1.0`. `deny.toml` allows
  BSL-1.0 for that crate alone.

## [0.3.0] - 2026-11-06

Solana programs. realism-gate now checks Rust proof-of-concept tests written
with solana-program-test, LiteSVM or Mollusk, with the same rule ids, the same
output and the same suppressions. The Solidity checks, findings and JSON/SARIF
output are unchanged.

### Added

- **Rust (Solana) tests.** `.rs` files are parsed with `syn`. A `#[test]`
  (`#[tokio::test]`, `#[rstest]`, `#[test_case]`, ...) is checked when it
  drives a Solana harness: it builds a `ProgramTest`, `LiteSVM` or `Mollusk`,
  builds or sends a transaction, or writes, loads or airdrops to an account.
  Other Rust tests in the tree are skipped and not counted.
- The Rust trace inlines helpers from the test's file and from shared test
  code (any `.rs` under a `tests/` directory, such as `tests/common/mod.rs`),
  binding each helper's parameters to the caller's arguments, so
  `send(&mut svm, ix, &[&admin])` is seen as signed by `admin`. Program
  source is never inlined.
- Ten code rules check Rust tests, RG01-RG06 and RG08-RG11, and the
  declaration rules RG12-RG14 apply unchanged. In a Solana test: RG01, the
  attacker is made `admin` or `authority` by an initializing instruction or
  `set_authority`; RG02, an exploit transaction is signed by a role holder;
  RG03, the exploit is signed only by the key that set the program up; RG04,
  `set_account` writes a program account; RG05, a mock program is loaded at a
  real program's address; RG06, `set_account` sets a program account's
  lamports or token balance; RG08, no assertion (`.unwrap()` on a transaction
  is not one); RG09, an assertion that cannot fail; RG10, a gain asserted
  without a before-value; RG11, accounts read from a live `RpcClient`.
- A transaction finding is placed at the call that sends it in the test, not
  inside a generic `send` wrapper, and quotes that call.
- Every rule page and `realism-gate explain` have an "In Rust (Solana) tests"
  section with the Rust fix, examples and false-positive modes. A Rust
  finding's `help` is the Rust fix. `tests/rust.rs` runs each page's Rust
  examples and fails if one does not do what the page says.
- `realism-gate rules --format json` lists each rule's `languages`.
- [`examples/solana-vault-drain`](examples/solana-vault-drain/tests/vault_drain.rs),
  with its output in the README, regenerated by `tests/docs.rs`.

### Changed

- Directories are searched for `.sol` and `.rs` files. Rust files that drive
  no Solana harness change nothing: the same Foundry run reports the same.
- Without paths, `check` reads `./test`, then `./tests` (Cargo's), then `.`.
- `--match-contract` also matches Rust suite names: the file stem and module
  path (`exploit`, `lib::tests`), which is also the `suite` field.
- The Action's default release, the docs and the examples point at `v0.3.0`.

### Not covered

- RG07 (mocked call) is not checked in Rust: Solana harnesses have no call
  mocking. The limits of the Rust frontend are listed in
  [docs/limitations.md](docs/limitations.md#in-rust-solana-tests).

### Measured

- The precision of the Rust rules is **not measured**: there is no labelled
  corpus of Solana PoCs yet, and the 0.2.0 precision figures are Solidity
  only. As a robustness check, LiteSVM (`c848c56`) and five
  solana-program-library test suites (`264ca72`), 164 Rust files and 451
  tests, all parsed and ran in under a second per repository; reading their
  findings found four false-positive patterns, fixed and pinned by tests
  ([docs/precision.md](docs/precision.md#rust-solana-and-anchor-typescript-tests)).
- DeFiHackLabs: `scripts/bench-corpus.sh --check` matches
  `bench/defihacklabs.json` unchanged.
- Release binary on the same Windows x86-64 laptop: 4,940,288 -> 6,497,280
  bytes (+31.5%), the Rust parser.

## [0.2.1] - 2026-11-05

A release-pipeline fix. The rules, the findings and the JSON/SARIF output are
unchanged from 0.2.0.

### Fixed

- The `release` workflow ran on the floating `v0` Action tag and failed its
  tag-matches-version check, leaving a red run every time `v0` moved. It now
  runs only on version tags (`vX.Y.Z` and `vX.Y.Z-*`).
- `verify release` run before the release was finished failed in every install
  job with a misleading `cargo-binstall` error. A new `preflight` job fails once,
  with a plain message, until the GitHub release has its `SHA256SUMS` and the
  version is on crates.io.

### Changed

- The Action's default release, the docs and the examples point at `v0.2.1`.

## [0.2.0] - 2026-11-04

Installable without Rust, usable in CI in one line, and measured: every
precision figure below is regenerated in CI by `eval/run.sh` from pinned
corpora and committed labels ([eval/README.md](eval/README.md)).

### Added

- Published on crates.io: `cargo install realism-gate --locked`.
- `cargo binstall realism-gate`: release archives follow the layout declared
  in `[package.metadata.binstall]`, and the release workflow installs through
  that metadata on Linux, macOS and Windows before publishing.
- Static musl Linux builds (x86-64 and arm64) replace the glibc builds.
- `uses: KhomDev/realism-gate@v0`: the action now writes the results to the
  job summary, keeps one pull-request comment edited in place, reports only
  files the pull request changes by default, takes `path`, `fail-on:
  none|note|warn|error`, `comment` and `sarif`, and degrades to the job
  summary on a fork's read-only token. See [docs/ci.md](docs/ci.md).
- `--format markdown`, for job summaries and PR comments.
- `realism-gate.toml`: per-rule level (`error|warn|note|off`) and path
  `exclude` globs; `--config`, `--no-config`, `--severity RULE=LEVEL`,
  `--exclude GLOB`. Flags win over the file.
- `--changed-since REF`: read everything, report only findings in files that
  differ from `REF` (committed, staged, unstaged or untracked).
- `docs/output-schema.json` describes JSON schema 1, and a test validates real
  output against it. New fields, all additive: `summary.suppressions_ignored`,
  `config`, `changed_since`.
- `// realism-gate: allow RG04 <reason>`, without parentheses, alongside the
  existing `allow(RG04) <reason>`.
- A labelled precision evaluation over three pinned corpora
  ([docs/precision.md](docs/precision.md)), checked in CI against the 0.1.0
  release binary.

### Changed

- **RG05 (code-replacement) is a warning, never an error.** It was right on 2
  of 5 labelled flags across the corpora, below the 80% floor for an error.
  Use `--severity RG05=error` or `realism-gate.toml` to restore it.
- The action's inputs are renamed `paths` -> `path` and `upload-sarif` ->
  `sarif`; the old names still work.
- An action run with no `version` and a non-release ref (such as `@v0`) now
  downloads the release that copy of the action belongs to instead of failing.

### Fixed

- RG10 (no-baseline) no longer flags an absolute balance read when the test
  fixed that balance itself: `deal`/`vm.deal`/`hoax` before the attack
  (including through a shared modifier and an internal getter), a contract
  the test deployed and funded with a different token, and the test
  contract's token balances. It still flags `> 0` over a funded balance and the
  test contract's ether.
- `scripts/bench-corpus.sh --check` passes on Windows (it failed on line
  endings alone).

### Measured, before -> after

From [eval/results/precision.md](eval/results/precision.md); precision is
TP / (TP + FP) on labelled flags, with Wilson 95% intervals there.

| | 0.1.0 | 0.2.0 |
|---|---|---|
| RG10, in-sample corpus | 2/5 correct | 2/2 correct |
| RG10, DeFiHackLabs files added later (seen during tuning) | 2/8 correct | 1/1 correct (one true positive lost) |
| RG10, corpus never used for tuning | did not fire | did not fire |
| RG05, all corpora | 2/5 correct, error | 2/5 correct, warn |
| RG01, RG02 (in-sample), RG04, RG07, RG08, RG11 | every labelled flag correct | unchanged |
| DeFiHackLabs tests with a finding other than RG08 | 23 | 20 |

Same Windows x86-64 laptop, both binaries built locally
([eval/perf](eval/perf)): binary 4,568,064 -> 4,940,288 bytes (+8.1%, mostly
the TOML parser); full in-sample corpus, median of 21 runs, 786 -> 722 ms,
within run-to-run noise. Recall is not measured: there is no labelled set of
defective PoCs to measure it against.

## [0.1.0] - 2026-10-30

First release.

### Added

- `realism-gate check`: parses Foundry tests with solar, rebuilds each test's
  execution order (initializers, constructors, `setUp`, the test wrapped in its
  modifiers, inlined helpers, callbacks), replays sender switches, and
  classifies addresses as attacker, privileged, user, mock, helper or protocol.
- Fourteen rules: RG01-RG11 on the code, RG12-RG14 on the declaration.
- `realism.yaml` declarations (schema version 1), with `realism-gate init`.
- Inline `realism-gate: allow(RULE) reason` suppressions; a suppression without
  a reason is ignored and reported.
- Text, JSON (schema 1) and SARIF 2.1.0 output; `--fail-on`, `--rules`,
  `--skip`, `--match-test`, `--match-contract`.
- `realism-gate rules` and `realism-gate explain`, generated from the same
  catalog as `docs/rules/`.
- A composite GitHub Action that downloads and checksum-verifies the release
  binary and can upload SARIF to code scanning.
- A pinned public-corpus benchmark (`scripts/bench-corpus.sh`,
  `bench/defihacklabs.json`, `docs/benchmark.md`), re-measured in CI.

[Unreleased]: https://github.com/KhomDev/realism-gate/compare/v1.8.1...HEAD
[1.8.1]: https://github.com/KhomDev/realism-gate/compare/v1.8.0...v1.8.1
[1.8.0]: https://github.com/KhomDev/realism-gate/compare/v1.7.0...v1.8.0
[1.7.0]: https://github.com/KhomDev/realism-gate/compare/v1.6.0...v1.7.0
[1.6.0]: https://github.com/KhomDev/realism-gate/compare/v1.5.9...v1.6.0
[1.5.9]: https://github.com/KhomDev/realism-gate/compare/v1.5.8...v1.5.9
[1.5.8]: https://github.com/KhomDev/realism-gate/compare/v1.5.7...v1.5.8
[1.5.7]: https://github.com/KhomDev/realism-gate/compare/v1.5.6...v1.5.7
[1.5.6]: https://github.com/KhomDev/realism-gate/compare/v1.5.5...v1.5.6
[1.5.5]: https://github.com/KhomDev/realism-gate/compare/v1.5.4...v1.5.5
[1.5.4]: https://github.com/KhomDev/realism-gate/compare/v1.5.3...v1.5.4
[1.5.3]: https://github.com/KhomDev/realism-gate/compare/v1.5.2...v1.5.3
[1.5.2]: https://github.com/KhomDev/realism-gate/compare/v1.5.1...v1.5.2
[1.5.1]: https://github.com/KhomDev/realism-gate/compare/v1.5.0...v1.5.1
[1.1.0]: https://github.com/KhomDev/realism-gate/compare/v1.0.4...v1.1.0
[1.0.4]: https://github.com/KhomDev/realism-gate/compare/v1.0.3...v1.0.4
[1.0.3]: https://github.com/KhomDev/realism-gate/compare/v1.0.2...v1.0.3
[1.0.2]: https://github.com/KhomDev/realism-gate/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/KhomDev/realism-gate/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/KhomDev/realism-gate/compare/v0.6.1...v1.0.0
[0.6.1]: https://github.com/KhomDev/realism-gate/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/KhomDev/realism-gate/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/KhomDev/realism-gate/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/KhomDev/realism-gate/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/KhomDev/realism-gate/compare/v0.2.1...v0.3.0
[0.2.1]: https://github.com/KhomDev/realism-gate/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/KhomDev/realism-gate/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/KhomDev/realism-gate/releases/tag/v0.1.0