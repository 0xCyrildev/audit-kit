# What realism-gate cannot tell you

A tool that checks proofs should be exact about what it does not check.

## It reads the test, not the protocol

- It does not know the deployed contract's access control. "This address is
  privileged" is inferred from names, labels, getters and grants in the test.
  A role it cannot see is a role it cannot flag, and a name that merely sounds
  privileged will be flagged (`docs/rules/RG02.md` lists the known cases).
- It does not know whether the configuration a test sets up matches the real
  deployment. A privileged setter alone in `setUp()` is still read as
  configuration. A direct storage write is an error in `setUp()` and in the
  exploit, including when it is spelled `stdstore`, `setArbitraryStorage` or
  `copyStorage`. A privileged prank in `setUp()` next to that write is RG19.
  RG20, when `--target` and `--target-commit` are set, checks that cited
  names exist in that tree. It does not run the protocol.
- It does not know whether a mocked or etched dependency behaves differently
  from the real one. RG05 and RG07 report that the PoC stopped testing the real
  thing, not that the result is wrong.

## It reads Solidity, not the toolchain

- Fork settings in `foundry.toml` or on the command line are invisible, so a
  fork pinned there still trips RG11. Use an `allow` comment.
- Code in other contracts the test calls externally is not followed. An
  assertion inside an external helper contract does not count for RG08.
- `invariant_*` and stateful fuzz entry points are not checked.
- A contract declared in the test's own file is sorted into target or exploit
  helper by reading its code
  ([how it works](how-it-works.md#contracts-declared-in-the-tests-own-file)). A
  target named `Mock...` or `Attacker...` is still exempt by its name, whether
  it is declared in the file or imported. An interface declared in the test's
  file is not read as a contract under review, so RG06 is silent on it.
- An address copied into another variable is followed back to the contract it
  came from. An address passed to a helper function is not: `vm.deal(target)`
  inside `fund(address target)` raises nothing.
- A contract variable named like a user (`victim`, `user`, `alice`) is read as a
  user's account, even when the test deploys it, so RG06 is silent on it.
- Yul blocks are skipped, including a `call` in one that runs a cheatcode.
- A cheatcode sent through `address(vm).call(...)` is resolved when the payload
  is `abi.encodeWithSignature`, `encodeWithSelector`, `encodeCall`, or a
  selector packed in front of `abi.encode`, directly or through a variable. A
  payload built any other way is reported by RG04 as unreadable. If neither the
  address nor the payload can be read, the call looks like any other external
  call and nothing is reported.

## It approximates

- Control flow is flattened. A prank inside a dynamic `if` counts whether or
  not the branch runs. A branch under a boolean literal is lowered only when it
  runs, and statements after an unconditional `return`/`revert` are dropped.
- Data flow is followed through plain assignments and a few levels of aliasing,
  not through storage, return values of external calls, or arrays.
- Solidity's C3 linearization is approximated depth first. For ordinary test
  hierarchies the most derived definition is the same.

## In Rust (Solana) tests

- No types are resolved. Harness calls are recognised by method and path
  names (`set_account`, `Transaction::new_signed_with_payer`); a wrapper in a
  crate the tool does not read hides what it does. A transaction such a
  wrapper builds and the test sends is still seen, but without its signers.
- Only the test's own file and Rust files under a `tests/` or `test/`
  directory are inlined. A helper crate (a dev-dependency) is not read.
- Instructions are opaque. The tool does not decode instruction data or
  account metas, so it does not know which accounts an instruction writes or
  which signatures the program checks; it reads the transaction's signers.
- Roles are read from names, `set_authority`-style calls and role fields of
  struct literals. An instruction builder that takes the admin as a
  positional argument (`init_ix(&attacker.pubkey())`) grants nothing the
  tool can see.
- Where the exploit starts is inferred from transaction and helper names
  (see [how-it-works](how-it-works.md#rust-solana-tests)). A setup written
  inline, with instructions not named for setup, moves it earlier.
- Mollusk tests construct every account by design. Their account lists are
  not read for RG04 and RG06.
- Cluster settings (`solana-test-validator --clone`, a snapshot) are
  invisible, as `foundry.toml` is for Solidity.
- RG07 is not checked: Solana harnesses have no call mocking.
- Precision on public Solana PoCs is measured in `eval/solana-poc/`: the tool
  reads 1 of 12 judged contest PoCs (fragments, scripts and unit tests that
  drive no harness are not read) and 72 of 82 exploit-by-construction PoCs; the
  identity rules (RG01, RG02, RG04, RG06) are mostly wrong on PoCs
  ([precision](precision.md#rust-solana-and-anchor-typescript-tests)).

## In Anchor TypeScript tests

- No types are resolved, as in Rust: harness calls are recognised by method
  and path names (`setAccount`, `.rpc()`), and the provider's wallet by the
  name `wallet` or `provider`.
- Only files that import a Solana package are read, and only the test's own
  file and TypeScript files under a `tests/` or `test/` directory are inlined.
  A helper package (`app/`, a workspace dependency) is not read.
- Mocha's order is approximated by source order: the top level, `describe`
  bodies, `before` hooks, every earlier test, then `beforeEach` hooks. Tests
  created in a loop or by a function (`[..].forEach(x => it(..))`,
  `describe.each`) are not found.
- Whether an earlier test builds the world is read from its title's leading
  verb (`initializes`, `creates`, `funds`, ...). A setup test with another
  title moves the start of the exploit earlier.
- spl-token's JavaScript helpers (`createMint`, `mintTo`, `transfer`) send
  their own transactions; the tool sees the calls, not their signers.
- `Anchor.toml` is not read: `[test.validator]` clones and the provider
  cluster are invisible, as `foundry.toml` is for Solidity.
- Assertions are chai's `assert` and `expect`, node's `assert` and jest's
  `expect`. `should`-style assertions and custom assertion helpers outside
  `tests/` are not recognised.
- Precision on public Solana PoCs is measured in `eval/solana-poc/`: the tool
  reads 1 of 12 judged contest PoCs (fragments, scripts and unit tests that
  drive no harness are not read) and 72 of 82 exploit-by-construction PoCs; the
  identity rules (RG01, RG02, RG04, RG06) are mostly wrong on PoCs
  ([precision](precision.md#rust-solana-and-anchor-typescript-tests)).

## Economic rules (RG15-RG18)

- RG15 cannot see a fee the test never mentions. A token balance is often already net of a pool fee. The rule fires when the test computes a cost and the profit assertion ignores it, or when another test in the same file asserts the flow loses money under a fee.
- RG16 does not read the chain. The bounds are fixed (10^30 raw units anywhere, 10^27 on a pinned fork). A deal under the bound can still be far larger than the pinned block, and a comment that mislabels a unit is not detectable.
- RG17 does not read a protocol's documentation. It flags `ship`, `dock`, `push` and a stand-in deployment when `deployment.evidence` does not cover them. A citation is trusted, not checked. A local `new Protocol()` by itself is not this rule.
- RG18 cannot tell a revert that locks funds from a revert that locks nothing, unless the test asserts the balance.

## Move tests

The Move reader is not a compiler. It finds `#[test]` functions and the calls in their bodies. Specs, types and control flow are not reconstructed. Sui `test_scenario` and Aptos `#[test(signer = @addr)]` are both read. The checked rules are RG01, RG02, RG06, RG08, RG10 and RG18.

## `trace` runs the test once

`check` does not. `trace` is opt-in, runs only in a container and has no
network, so a fork test cannot be traced. It shows one run: paths that did not
run, a test that behaves differently under the tool, and a wrong assumption that
uses no cheatcode are not in it. What it judges and what it leaves to a person
is in [trace.md](trace.md).

## `verify-fix` runs the test twice

`check` does not. `verify-fix` is opt-in. It runs the PoC on a copy of the unpatched tree (that run has to pass) and on the patched tree (that run has to fail). A PoC that fails on both sides is not a fix. The verdict is forge's JSON plus its exit code, not a search of the log text. A compile error is a failure to run, not a failed PoC.

The patch is applied inside the temp copy. Paths that are absolute or contain `..` are refused; a relative `--patch` path is resolved from the directory you run the command in before `git apply` runs in the copy. `git` is required for `--patch`: `git apply --check` runs first and there is no hand-written fallback, so a tree the patch does not describe is never run. A `--forge` value containing a path separator is resolved the same way; a bare `forge` keeps PATH lookup. The copied tree is capped at 50 000 files, 512 MiB, 50 000 directories and 64 levels deep, and each forge run at 10 minutes and 64 MiB stdout / 1 MiB stderr; exceeding any of these is an error, never a failed PoC. A Foundry config is read only when it is a regular file of at most 1 MiB. Every Foundry config the guard can check is parsed as TOML, and keys are matched after the guard's conservative normalization (lowercase ASCII; keeps ASCII alphanumerics only, dropping Unicode too; deliberately coarser than Foundry), which catches Foundry's case/separator aliases and also refuses some spellings Foundry treats as unknown. Any key normalized to `ffi` is refused unless it is exactly `ffi` with the boolean value `false`: boolean `true`, any other value, and every alias spelling (`FFI`, `Ffi`, `ffi_`, `ffi__`, ...) are refused. The root project, the `--patched` tree, the copied tree after the patch is applied, and the global `~/.foundry/foundry.toml` (or `%USERPROFILE%\.foundry\foundry.toml`) are all checked. The same parse requires the exact key `fs_permissions` (every alias spelling is refused) and every entry must grant exactly `access = "read"`; a write or read-write entry, a missing or non-string access, a non-array value or a non-table entry is refused. Write access would let the first PoC run rewrite the other tree or the global config to an ffi alias. The global config and both copies are checked again immediately before each forge start, including before the second run. On Windows the global path is resolved from `USERPROFILE`/`HOME`; Foundry may use the OS known profile folder instead. `FOUNDRY_CONFIG` is pinned to an absolute path inside the copy that the guard checked, and a `.env` in a copied tree is refused: Foundry loads dotenv after it starts, so deleting the variable would let a `.env` set it. A `foundry.toml` in an ancestor directory of the temp copy is **not** checked. `FOUNDRY_FFI=false` is not a control: Foundry documents `FOUNDRY_FFI` as an explicit exception to its environment overrides, so this program does not rely on it. On a host, the command refuses unless `--sandbox` (or a container / `REALISM_GATE_SANDBOX=1`) or `--allow-host`; the decision lives in the library, so a caller that supplies no policy is refused too. See [verify-fix](verify-fix.md). Forge may open a connection if the test forks; this program still has no network code of its own. A lingering process can still write after a check; the `fs_permissions` refusal and the container boundary are the controls for that.

Input caps: 8 MiB per source file (checked from metadata before the read), 128 MiB and 20 000 files per run, 64 levels of nesting, and 16 MiB for a report, claims, declaration or config file. Those four inputs must be regular files: a FIFO has length zero and is refused before it is opened, and a symlink is refused as well. The check is not atomic: a path swapped between the check and the open can still block or read a different file, so policy files must come from a trusted location. The trace of one test is built from a suite base computed once, so cost grows linearly in the number of test functions; the 5 MB adversarial case is no longer ignored.

## Claims and binding

`--report` binds a report's claims to the PoC. What that cannot do, field by
field:

- **Heuristic extraction is deliberately small.** With no `claims.yaml` and no
  front-matter block, it reads backticked identifiers, the first heading's
  impact verb, and "any user"/"unprivileged"/role words. A claim phrased any
  other way is not found, the binding is labelled **inferred**, and an
  inferred run exits non-zero however good the rows look. Write the block.
- **A claim it cannot parse is `NOT CHECKABLE`, not wrong.** An
  `impact: other:<text>` that names neither a revert nor a value movement, a
  `precondition` whose words match no class, and an `attacker: role:<NAME>`
  all have no predicate. A triager sees `NOT CHECKABLE` and has to read the
  argument; the tool does not supply one.
- **`attacker: role:<NAME>` is never shown.** The test cannot prove an
  outside attacker holds a protocol role. State the role in `realism.yaml`
  and argue it in the report.
- **An asset has to be named in the PoC or in `cited`.** The predicate is a
  name match over the PoC source and the `cited` list; an asset the PoC calls
  something else is `NOT CHECKABLE`, and a name match with no value assertion
  is `NOT SHOWN`.
- **An amount has to be measured.** Equality between two quantities, or a
  read before the exploit and a read after it. A loss figure in prose is not
  an amount the tool can check.
- **A revert impact needs a negative control.** `freeze`/`halt`/`dos` are
  shown only when a sibling test in the same suite performs the same external
  call without the exploit, asserts success and does not expect a revert.
  Without it the revert may have nothing to do with the exploit: `NOT SHOWN`.
- **Contradictions inherit the rule heuristics.** `any-user` is contradicted
  by `RG01`/`RG02` or by a sender the identity reader thinks is privileged.
  Those are the same name-and-label guesses the rules use, so a false positive
  there becomes a `CONTRADICTED` claim here. Read the evidence column.
- **Citations need a git target.** `cited` is `NOT CHECKABLE` without
  `--target DIR --target-commit REV`; the working tree is not trusted, and a
  target that is not a git checkout fails closed (`RG20`).
- **`fix` is never shown by `check`.** `check` never applies a patch. Until
  `verify-fix` is run on the patch and its verdict quoted, the fix row is
  open.
- **`severity` is accepted but not bound.** The tool records it so a report's
  claim round-trips, and does not judge it.
- **The table is not a verdict.** A `SHOWN` row means the evidence the
  predicate looks for is present. It does not mean the bug is real, that the
  claim is the interesting one, that the severity is right, or that a program
  pays. It is not a duplicate check and it is not a validity oracle.
- **A non-fix `NOT SHOWN` row does not, by itself, set exit 1.** The outcome
  says `INCOMPLETE`; the exit status is reserved for a contradiction, an
  inferred binding and `--fail-on`. Gate on `claims.outcome` in the JSON if
  every claim has to be shown.
- **Claim-binding precision is measured for one field.** [Precision](precision.md#claim-binding)
  publishes impact (drain) at 91.0% (n=100, Wilson 95% [83.8-95.2]) on the
  first build, and 98.9% (n=91, [94.0-99.8]) after fixing the misses that the
  same 120 public PoC + incident-record pairs exposed, so the second number is
  in-sample. The attacker field
  is not interpretable with that corpus's labels, `amount` is not checkable by
  design, and no overall-outcome or recall number is claimed.

## A clean result is not a valid PoC

realism-gate finds known ways a PoC proves less than it claims. It cannot tell
you that the bug is real, that the impact is what the report says, that the
program pays for it, or that nobody reported it first. A PoC with zero findings
can still be wrong, and a PoC with findings can still be right once the author
has justified each one. The same is true of a claim table: `SHOWN` rows mean
the predicates found their evidence, not that the finding is sound.

For the other half of that question (whether a finding is new, in scope and
payable), see [priorart](https://github.com/KhomDev/priorart).

## What 1.2.0 still cannot read

The P1-C readers close the judged-PoC gap for tests, fragments, scripts and
PoC-framework binaries. Two classes stay unreadable on purpose:

- **On-chain attacker programs (a CTF solve program, an `entrypoint!`
  program).** They are the attack itself, not a proof that a program's tests
  demonstrate one; the tool checks tests, and a program has no test body to
  read. `eval/solana-poc-v2/inventory.json` records them as
  `ctf-solve-program` and the study reports them unreadable with that reason.
- **A test whose harness sits behind helpers the input does not include.**
  When the PoC calls a local helper from a file outside the supplied files,
  the trace cannot follow it. The tool reports the test as checked but the
  helper's steps are not seen; supply the helper file (or the whole test
  directory) when the helper is part of the PoC.

A script that drives no recognised client (a pure TypeScript simulation that
never builds a provider, a connection or a transaction) is also not read: there
is no exploit transaction to model. The P1-C fresh corpus records which units
fall in each class in `eval/solana-poc-v2/inventory.json`.

### Fragments

`check --fragment <file>` (or a `.rs`/`.ts`/`.js` file given explicitly that
has no top-level test) wraps bare statements as one test body. The wrapping
adds nothing else: imports are not synthesised and a fragment that relies on
the surrounding test file's imports stays unresolved. The output says
`fragment: true` so a reader knows the test boundary is the tool's, not the
author's.

## P2: the program model and the 2026 corpora

This section records what the P2 rebuild changed and where it still guesses.
It is written while the round is unfinished; the numbers are DEV/in-sample and
are not a transition verdict.

**The program model (RG-A1).** `check --dump-program DIR` reads a protocol
working tree and reports, per entry point, the authority it requires (Signer,
Role, Owner, None or Unknown) with source spans. It reads:

- Anchor: `#[derive(Accounts)]` with `Signer`, `has_one`, `constraint`,
  `seeds`/`bump`, `owner =`, `address =`; the IDL fills gaps but the source wins
  and records the conflict.
- Native Solana: `is_signer` checks and owner/key comparisons in each handler.
- Solidity: modifiers (including inherited and custom bodies), and in-body
  `require`/`if-revert` on `msg.sender`, `hasRole` and `owner()`.

What it cannot do:

- It reads one working tree and refuses a commit (the tree must be checked
  out); it never follows a `.git` outside `--target`.
- Native handler detection is broad (any function taking `&[AccountInfo]`), and
  the accessor exclusion is a heuristic; the DEV corpus numbers include harness
  functions, so 582/583 entry points resolved is a **coverage** number.
- Solidity internal-call following is by name in the most-derived-first
  linearisation, depth 3; conditional branches are not treated as demands.
- A missing struct, an unparsable attribute, an unresolved modifier or an
  unnameable signer returns `Unknown(reason)`. It never guesses.

**RG02/RG03 are still the old heuristics until RG-A2 lands.** On the v2
held-out split they remain 0/16 and 0/5; the exploit model that replaces
`trace.rs` + `identity.rs` + `solana/env.rs` is the item that targets the
13/16 own-account class and the 5/5 payer class. Until it is merged and
measured, the program model above is not wired into those rules.

**The 2026 corpora are small and concentrated, by data availability.**

- Solana v3: 58 J submissions from 3 origins (one 79.3%), which is only 20
  distinct judged findings. The 40% source cap admits at most 5 J units and
  FINAL can reach at most 29 J submissions, below the pre-registered minimum of
  30. No tool change can make that row pass; the honest result is NOT YET.
- Solidity v1: 520 J findings from 117 contests, but 91.7% is Code4rena (target:
  no platform above 30%) and X is 36 of 150.
- Dup-Bench v1: 111 contests labelled, 2022-11..2024-12 only; the original
  2025/2026 split was unfillable and Amendment 1 fixes T=2024-03-01,
  T2=2024-09-01.

**TypeScript fragments are a known readability gap.** On the v3 DEV split, 7 of
8 unreadable RustFund fragments are TypeScript test bodies; the fragment
wrapper's TypeScript path does not drive a harness for them yet (RG-A6).

**No round has been measured.** The v2 numbers in this repository are
in-sample after the fixes that were developed from them. No two-reader labels,
no fresh precision, no FAR or recall number on the new corpora exists at the
time of writing, and no human label has been returned. Every number in
`docs/precision.md` that predates this section should be read with that
provenance.

## P2R-2 release: what is not measured yet (2026-11-27)

- **No held-out precision for the P2 binaries.** The release on `main` states DEV-only figures. V1,
  V2 and FINAL are sealed and come after main (`eval/P2R2_PREREGISTRATION_POST_MAIN.md`).
- **No P2 precision at all yet.** The DEV run of the release binary is counted
  (`docs/precision.md`, "P2R-2 DEV-ONLY run"), but it has not been labelled.
- **Every rule ships `note`.** The floor needs fresh cells, and none exists. The raised level is shown
  next to the shipped one. The floor caps only what the finding prints: `--fail-on` compares each
  finding's raised severity, so a rule that fired at `warn` or `error` still fails a build at the
  matching `--fail-on` level even while it ships at `note`. `--severity RULE=LEVEL` overrides both the
  printed level and the gate, and `--fail-on never` turns the gate off.
- **Solana FINAL is small** (J11 + X13 + A2 units). Some Solana rule cells cannot reach the floor's
  n ≥ 16 at FINAL, whatever their precision, so those rules will stay at `note`.
- **`solidity-poc-v3` is excluded.** Its 35 units are near-copies of the opened DeFiHackLabs tree.
- **The 1.4.0 held-out Solana rows** were measured on another binary. They are history only.