# Amendment R4 to the recall pre-registration (2026-12-02)

Amends `PREREGISTRATION.md` (structural mutation recall). Written after the
first run's numbers were reviewed, so it **cannot** claim to be pre-registered
for that review; it is registered before the re-run it governs, and the first
run's numbers stay in the tree (`results.*`, `results-heldout.*`) marked as
superseded. The measured binary is unchanged: the 1.5.7 build of `0fa6faf`
(`FREEZE.md`); the Linux GNU build used here has sha256
`e26a63ee1c6d7d07916070c12537e3aafa94ba53b861fb0af8457ad72400691a`.

## Why: defects in the first run's harness

Found by reading the 12 misses the first run reported (none was in the
hand-read sample, which drew detections only), then re-running.

| # | Defect | Effect on the first numbers |
|---|---|---|
| 1 | The RG09 operator rewrote negated assertions (`assert_ne`, `assertNotEq`, `notEqual`). `x != x` always fails; RG09 is silent on it on purpose. | 3 Rust misses were the rule being right. |
| 2 | The operator destroyed chai chains: on `expect(x, "m").to.equal(true)` it produced `expect(x, x);`, which asserts nothing. | 4 TypeScript misses were invalid mutants. |
| 3 | The validity predicate read only the lowered IR (the tool's own phase and assertion model). | It could not see defects 1 and 2. |
| 4 | The sample drew detections only. | No miss had a verdict before a number was reported. |
| 5 | RG10: the Solidity mutant replaced a read the directional assertion does not read (the name is declared again later). The hand-read marked it invalid; the harness still counted it (0/1). | One wrong denominator entry. |
| 6 | The `_legacy` filter was an exact-name match, so `_legacy_v12_disabled/` (disabled tests) was in the corpus. | 2 Rust misses were disabled tests. |
| 7 | `mutate.rs` module and `checked()` docs said a valid mutant needs the rule to fire. The code (correctly) does not. | Docs only. |
| 8 | RG11 (Solidity): unpinning a fork in a file that calls `vm.rollFork`. RG11 documents "no later `vm.rollFork`". | The one RG11 miss was the rule being right. |
| 9 | The generator edited tests the rules do not read (`check_test` returns `None`): a test that is setup for later tests, or drives no harness. | See below: this was the whole TypeScript "FN lead". |
| 10 | `run.py` wrote mutants with `Path.write_text`, which turns CRLF into CR CR LF on Windows. | `leaky_vault/tests/attack.rs` (CRLF) was missed on Windows and detected on Linux: the "genuine RG08 Rust miss" was this. The tool is silent on a CR CR LF file; that is not a realistic input. |

## What changed

1. RG09 rewrites positive equality only; negated forms, property matchers and
   matchers it cannot locate are refused with a reason. The matcher chain of a
   chai or jest assertion is never edited (`src/mutate.rs`, tests for each form).
2. The RG09 predicate reads the mutated assertion's own text (positive
   equality, equal operands). RG08, RG10 and RG11 predicates still read the
   tool's model for phase and call classification; RG10 additionally requires
   the replaced name to be bound exactly once in the test.
3. The sample draws **every miss** of the measured binary plus ten detections
   per rule and language. `run.py --sample` exits 3 unless every miss has a
   verdict. The sample verdicts are still one reader's (the implementing
   agent's). Rows whose mutant is byte-identical to a row already read in
   `sample-2026-12-02.jsonl` carry that verdict (`"carried": true`).
4. Corpus filter: any path component starting with `_legacy` or containing
   `disabled` is excluded. Source counts are restated in every results file.
5. The generator uses the rules' own gates (`rg_rules::solana::gate`,
   `Ctx::is_exploit`) and reports every test the rules do not read as a
   refusal with operator `scope`; `run.py` counts them.
6. Mutants and results are written byte for byte.

## Results (frozen 1.5.7 binary, generator = this branch)

`results-r4.json/md` (all), `-heldout`, `-tuning`; `--check` reproduces `all`.

| Rule | Language | First run | R4 | R4 Wilson 95% |
|---|---|---:|---:|---|
| RG08 | solidity | 27/27 | 27/27 | [0.875, 1.000] |
| RG08 | rust | 7/8 | 7/7 | count |
| RG08 | typescript | 22/22 | 43/43 | [0.918, 1.000] |
| RG09 | solidity | 2/2 | 2/2 | count |
| RG09 | rust | 40/44 | 34/34 | [0.898, 1.000] |
| RG09 | typescript | 15/22 | 41/41 | [0.914, 1.000] |
| RG10 | solidity | 0/1 | 0/0 | no eligible base |
| RG11 | solidity | 148/149 | 147/147 | [0.975, 1.000] |

Held-out split: RG09 TypeScript 20/20 [0.839, 1.000] (first run 8/11, which
failed the 0.50 bound). Nothing fails the pre-registered bound now.

**Read this next to the ungated run.** `results-r4-ungated.*` is the same
generator without defect 9's fix (the generator edits tests the rules do not
read; every other fix kept). RG09 TypeScript there is **23/43** [0.389, 0.675]:
the 20 silent mutants are all in tests the TypeScript frontend classifies as
setup for later tests (`is_setup_for_later_tests`), so no rule reads them.
Nine have a setup title (`Initialize protocol`, `initializes oapp`);
the other eleven do not say setup and several look like the PoC itself
(`Exploits arithmetic overflow (Insecure)`, `allows unauthorized profile
update in vulnerable program`, `Performs withdrawal (Insecure)`, `Closes
account (Insecure - Data remains)`). The body gate (`body_only_configures`)
treats a test as setup when any call in it has a name containing `init`,
`set`, `update`, `config`, `create`, `deploy` or `fund` and the body names no
attacker, so one `initialize` call that builds the test's own vault is enough.
339 TypeScript tests
in the 150 scanned sources are read only as setup. So the R4 TypeScript 100% is
**conditional on the tool reading the test**; it is not a statement about
exploit tests the gate skips. That gate is the cause, not RG09; see
`eval/recall/R4-FINDINGS.md`.

## What this still does not show

- RG08 (27/27, 43/43, 7/7) and RG11 (147/147) at 100% mean the rules agree
  with the model they sit on. The predicate is still not independent for
  RG08, RG10 and RG11 (it reads the tool's phase and call classes), so a
  model error (an unrecognised assertion helper, a wrong phase) cannot show
  up here. That is plan item D2.
- RG10 has no eligible base; RG01-RG07, RG12-RG20 and Move have no operator.
- One reader sets every verdict; 56 of 61 sample rows carry an earlier
  verdict by identical mutant bytes.
- No compilation (plan item D1).

## R5 reproduction (2026-12-03)

The orchestrator's review of R4 (item 1) found the ungated table not
reproducible from the merged tree: it showed RG08 TypeScript **22/22** and
RG08 Rust **8/8** while the gated run showed **43/43** and **7/7**. Turning a
refusal *off* cannot reduce a valid count, so the old table had to come from an
earlier generator state. This section records the switch that reproduces it and
what the difference was.

### The switch

`realism-gate mutate --no-gate` (hidden, development only) runs the operators a
second time over the tests the rules do not read, and labels every mutant it
produces there `gated: true` with the gate's reason. The first pass — over the
tests the rules *do* read — is byte-identical with and without the flag
(`the_checked_mutants_are_identical_with_and_without_no_gate` in
`src/mutate.rs`), so the gated table cannot move. `eval/recall/run.py
--no-gate` records each gated mutant's `gated`/`gate_reason` and the per-cell
`gated_detected`/`gated_valid`.

Reproduce (frozen 1.5.7 binary, this branch's generator):

```sh
python eval/recall/run.py \
  --binary <frozen v1.5.7 realism-gate> \
  --generator <this build's realism-gate> \
  --no-gate \
  --out eval/recall/results-r4-ungated.json \
  --md eval/recall/results-r4-ungated.md
```

`--check --no-gate` regenerates and compares byte for byte; it exits 0 on the
committed files.

### Cause of the old 22/22 and 8/8

The old ungated file was committed at `08cc7f9` from the generator at
**`b61e18c`**, which predates the gate in `mutate` (`341e2f3` added
`solana::gate` to the generator). That generator made one pass over **every**
test, including the ones the rules do not read, and its RG08 validity predicate
asks whether *any* exploit assertion still runs in the **file**. A file with a
setup-like test and a PoC test therefore behaved as follows: deleting the
setup test's assertion still left the PoC's assertion in the file, so the
predicate refused the mutant as invalid. The setup test's mutant was dropped,
and the PoC-test mutant was the only one left — the count fell to the
non-gated subset (22), *below* the gated generator (43), which never edits the
setup test at all.

Verified directly: the `b61e18c` build on
`cs-nathfavour--bytesunchecked/tests/vuln_arithmetic_overflow.ts` with RG08
returns both mutants `valid: false`; this branch's gated generator returns the
secure test's mutant `valid: true` and the exploit test as a `scope` refusal.
Running `b61e18c` over the corpus reproduces the old RG08 TypeScript 22/22 and
RG08 Rust 8/8 exactly (`22/22`, `8/8`). It does not reproduce the old RG09
34/34 and 23/43: those came from a generator state between `b61e18c` and
`08cc7f9` (the R4-1 operator fixes in `5321a0b`/`b224656`), which is why the
committed file could not be regenerated from any merged commit. That is exactly
the gap the review named, and it is why the switch and the committed command
matter more than the old numbers.

### The corrected ungated table

`results-r4-ungated.*`, re-run at this branch (frozen 1.5.7 binary):

| Rule | Language | Ungated | Gated |
|---|---|---:|---:|
| RG08 | solidity | 27/27 | 27/27 |
| RG08 | rust | 7/9 | 7/7 |
| RG08 | typescript | 52/77 | 43/43 |
| RG09 | solidity | 2/2 | 2/2 |
| RG09 | rust | 34/39 | 34/34 |
| RG09 | typescript | 45/72 | 41/41 |
| RG10 | typescript | 0/2 | 0/0 |
| RG11 | solidity | 147/147 | 147/147 |

The ungated denominator is the gated one plus the tests the frontend reads only
as setup (or no harness). Detection does not rise to match it: the frozen
binary never reads those tests, so every gated mutant it does not report is a
miss. The table is now *additive* — every gated cell is unchanged, and the
extra mutants are exactly the gated ones — so the 22/22-shape anomaly cannot
recur. Every ungated miss is listed in `results-r4-ungated.md` with its file,
test title and gate reason.

The gated pass validates each gated mutant by **parsing alone**
(`checked(.., light = true)`): it edits many tests in large files, and
re-analysing the whole file per candidate was O(tests²) — a 63-test file took
over two minutes per rule and made the run impractical. The operator has
already located and edited the exact documented span, and the mutant still must
parse, so this is the validity that matters for the ungated disclosure. It does
not touch the gated table.

Note on a residual, out-of-scope finding: the RG08 predicate's file-wide scope
(above) is also why some setup-test mutants are refused inside `--no-gate`.
A later pass could scope that predicate to the edited test; it changes the
gated table as well (RG08 TypeScript 43 → 52 when measured), so it is left for
its own measured change, not folded into this reproduction.
