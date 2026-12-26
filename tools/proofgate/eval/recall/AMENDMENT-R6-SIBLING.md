# R6 A3 pre-registration: the sibling-assertion fix, measured on one denominator

Written **before** any R6 measurement is run. It fixes the hypothesis, the
binaries, the generator, the counting function, the corpora, the labelling rule
and the decision rule, so the evaluation cannot be tuned to its result.

## The change under test (A2)

The TypeScript frontend records, for each test, the functions that run before
it (`function.before`). At `crates/rg-frontend-ts/src/parse_ts.rs:1001` every
earlier `it` in the file is appended as a `Prior` carrying **that sibling's own
`setup` flag**:

```rust
out.extend(self.tests[..test].iter().map(|t| Prior {
    function: t.function,
    setup: t.setup,      // the sibling's flag, not this test's
}));
```

When the sibling is *not* setup (`setup: false`), `crates/rg-model/src/solana/
trace.rs:373` walks it with `setup = false`, so its operations get
`in_setup_helper = false`, so `crates/rg-rules/src/solana/rules.rs:172`
`is_exploit()` returns `true` for the sibling's `expect(..)`. RG08 counts that
inherited assertion as the later test's own and stays silent.

The fix: an earlier `it`'s **transactions** may remain setup state, but its
**assertions** must never be attributed to a later test. The model carries the
two facts separately rather than a single `setup` bit doing double duty.
`docs/ts-test-model.md` (A1) specifies the behaviour this implements.

`beforeEach` assertions are already treated as setup at
`crates/rg-frontend-ts/src/parse_ts.rs:1006` and stay that way; A1 records the
argument for that choice.

## Frozen binaries

Built from tags/shas, each into its own target directory, never from a working
tree. Record the sha beside every number.

| Label | Version | Commit | Built from |
|---|---|---|---|
| `b159` | 1.5.9 | `235bed885aef26fb434d609029f513cb73e505ce` | tag `v1.5.9` |
| `b160` | 1.6.0 | `f12d5bd7ad152b39ef6cde171f7c8bcf6733099f` | tag `v1.6.0` (= `main` at pre-registration) |
| `bA2` | A2 | the merge commit of the A2 PR | that PR's head |

`bA2` cannot be named here; its sha is recorded in the results file when the
build exists. [Certain] that is a gap this amendment accepts rather than
backfills.

## Generator: one commit

All three arms use **main's generator at `f12d5bd`** — the `mutate` of `b160`
itself. A2 changes which tests are *read*, not which tests the generator
*edits*, so using one generator holds the denominator fixed across all three
binaries and makes the detected/valid ratio comparable cell to cell.

This is the R5 review's problem 2 ("two ungated tables with different
denominators") closed: R5 compared a `b61e18c`-generator table with a
`#90`-generator table. R6 uses one.

## Counting function: named per cell

**This is the item that caused a published number to be misread in R5, so it is
stated explicitly.**

Two committed functions count the corpus and they are **different
denominators**:

| Function | Counts | Key |
|---|---|---|
| `eval/corpus-count-708.py` | `len(report["findings"])` | **raw** — every finding record |
| `eval/corpus-delta.py` | a dict of findings | **deduplicated** on `(file, rule, test)` |

On the current corpus and binaries [Certain, measured 2026-12-14]:

| Binary | raw | deduplicated | collapsed |
|---|---:|---:|---:|
| `b159` | 319 | 313 | 6 |
| `b160` | 337 | 322 | 15 |

The reconciliation identity holds **within** a domain and must never be mixed
across them:

- raw: `319 → 337`, delta **+18**
- deduplicated: `313 + 16 − 7 = 322`, delta **+9**

`b159 → b160` reproduces the CHANGELOG `[1.6.0]` row exactly in the
deduplicated domain: 16 added / 7 removed, per rule RG02 7/1, RG03 2/0, RG08
6/6, RG09 1/0, which is B3's table cell for cell. [Certain]

### Rule for this round

- The **corpus delta table** (A3 axis 2) is stated in the **deduplicated**
  domain, because that is the domain `corpus-delta.py` computes and the domain
  the CHANGELOG row is in. Every cell prints its own total.
- Where a **raw** total is also quoted, it is labelled raw and carries its own
  command.
- No table mixes the two. If a number cannot be reproduced in the domain it is
  labelled with, it does not go in.

## Axes

### Axis 1 — recall (mutation, A2 harness), gated and ungated

`eval/recall/run.py`, generator = `b160` for every arm, measured binary as
noted, `--split all`:

```
# gated (default) and ungated (--no-gate), per binary, per rule, TS and Rust
python eval/recall/run.py --binary <b> --generator <b160> --out ... --md ... [--no-gate]
```

Reported cells: RG08 TS, RG09 TS, RG08 Rust, RG09 Rust — detected/valid — for
`b159`, `b160`, `bA2`, gated and ungated.

There is **no held-out split in this round**: the mutation sample is the R4
sample, already used. It is a tuning set and is labelled as one. [Certain] A
held-out recall number requires a fresh sample and is not claimed here.

**Hypothesis H1.** `bA2` detects **strictly more** RG08 TypeScript mutants than
`b160` on the gated table, because an exploit `it` that follows an asserting
sibling is no longer suppressed. Direction only; no effect size is predicted,
because the R5 numbers for this arm were produced under a different gate and
cannot be carried forward.

**Hypothesis H2.** RG09 TypeScript is **unchanged** by A2 on both tables. RG09
reads whether an assertion can fail; A2 changes which assertions are attributed
to a test, so a test whose own assertion is vacuous stays vacuous. If H2 fails,
the fix is reaching further than specified and that is a finding, not a
nuisance. [Likely]

### Axis 2 — corpus precision cost, blind

`eval/corpus-delta.py b160 bA2` and `eval/corpus-delta.py b159 bA2`, 708 files,
deduplicated domain. Every added and removed finding is labelled from source
**blind**: the sheet carries the test excerpt, the rule id and the rule's
one-line claim, and withholds the rule's verdict. Verdicts are recorded before
joining to the fired set.

**Blinding rule.** The reader is **not** whoever produced
`B3-C1-V2-EVALUATION-2026-12-03.md`. If no second reader is available, the
round reports the labels as *single-reader, not blind in the required sense*
and the axis is marked **inconclusive** — it is not reported as a precision
measurement. [Certain] This is the credibility gap B3 itself flagged, and R6
does not get to resolve it by asserting it away.

Split every cell two ways: PoC tests vs functional/integration tests. A finding
on a functional test is a scope question, counted, not hidden.

**Hypothesis H3.** Against `b160`, the removed findings are dominated by RG08
on exploit tests that assert nothing and follow an asserting sibling — i.e. the
findings A2 restores. Predicted: **more removed than added**, since restoring
RG08 can only remove a *silent* verdict and add a finding.

**Hypothesis H4.** The five B1 sites (`03-arithmetic-overflow/tests/secure.ts`
lines 86 and 273, `05-account-closure/tests/secure.ts` lines 145 and 177,
`1_woofi_swap.ts:354`) get RG08 back under `bA2`. This is the review's claim,
not an independent one. [Likely] before measurement.

### Axis 3 — blind-spot delta

`eval/blindspot/run.py` on `b160` and `bA2`. Report direct/blind caught counts.

**Hypothesis H5.** The six R5 gate cases (3 pairs, added in #90) are unchanged
by A2: they test the setup gate, which A2 does not touch. If they move, A2 has
a side effect A3 must account for. [Likely]

## Decision rule

A2 merges only on **KhomDev's explicit approval**, with all three axes in hand.
The PR attaches the tables and **stops**; it does not self-approve.

Recommendation to merge requires, at minimum:

1. the `sib.ts` probe firing RG08 **both** alone and after a passing sibling
   (the prompt's stated accept condition);
2. all five B1 fixtures with pre-written expectations satisfied;
3. no golden change other than ones named with a reason;
4. H2 and H5 holding — RG09 and the gate cases unmoved — or a written account
   of why they moved.

Anything else is reported with the tables and no recommendation. A2 is a
rule-behaviour change: it alters findings on inputs. [Certain]

## Known limits before running

- **One reader.** Axis 2's blinding is the known gap. If not met,
  inconclusive.
- **Tuning data.** The mutation sample is R4's, already used for rule work.
- **`bA2` sha unknown** at pre-registration time.
- **Mutation recall is model-coupled.** RG09's validator is independent of the
  model under test; RG08's is not, so an RG08 recall gain under A2 partly
  measures the fix against the same model that defines the metric. Stated, not
  corrected for.
- **The corpus is the same 708 files** R4/R5 used. No fresh corpus this round.
