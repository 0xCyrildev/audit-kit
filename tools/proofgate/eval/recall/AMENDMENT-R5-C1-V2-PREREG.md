# C1 v2 pre-registration (R5 B2/B3, 2026-12-03)

Written **before** the B3 evaluation is run, as the prompt requires a
pre-registered amendment before running. It fixes the hypotheses, the corpora,
the binary, the command, and what counts as tp/fp, so the evaluation cannot be
tuned to its result.

## The change under test (C1 v2)

`crates/rg-frontend-ts/src/parse_ts.rs` `body_only_configures` (the TypeScript
"setup for later tests" gate). C1 v2:

1. Reads the instructions the test **sends** (`program.methods.<ix>(..)`), and
   treats the test as setup only when **every** such instruction name
   configures. Matching is **whole-word** over `rg_ir::words`: a name word must
   be exactly `set`/`update`/`config`/`configure`/`init`/`initialize`/
   `initialise`/`create`/`deploy`/`fund`/`mint`/`airdrop`/`bootstrap`/
   `prepare`/`setup`. So `asset`, `offset`, `refund`, `settle` no longer count
   (they contain `set`).
2. Never treats a test as setup when its **title** carries
   `exploit`/`attack`/`insecure`/`vulnerable`/`drain`/`steal`.
3. A body with no `program.methods.<ix>` call keeps the old reading (any
   configuring call name, now whole-word).

B1 (`B1-DIAGNOSIS-2026-12-03.md`) showed the five RG08 findings C1 removed
shared one cause (mocha `before` inheritance). C1 v2 keeps that behavior
(the sibling is read, so its inherited assertion suppresses RG08); it does not
try to re-fire them.

## Frozen binaries

- **Baseline**: the 1.5.8 release rule code = `main` at the merge of Phase A.
  For the ungated recall comparison the prompt says "frozen-binary comparison
  1.5.8 vs C1 v2"; use the v1.5.8 build (commit `e0efa0f`) for 1.5.8 and this
  branch's build for C1 v2.
- **Corpus**: `.corpus/solana-poc-v6`, the 708 `.rs`/`.ts` files,
  `eval/corpus-count-708.py`.

## Axes and hypotheses

### Axis 1 — recall regained (mutation; A2 harness)

Run `eval/recall/run.py --no-gate` for RG08 and RG09 on TypeScript with:
- generator = this branch's `mutate`, measured binary = the v1.5.8 build, and
- generator = this branch's `mutate`, measured binary = this branch's build.

Because C1 v2 changes which tests are read, the *denominator* (which tests the
generator edits) is the same under `--no-gate` either way; what changes is
whether the **measured binary** reads the mutant. Hypothesis: C1 v2 raises
RG08/RG09 TypeScript detection on the gated mutants of the A2 ungated table
(the mutants the v1.5.8 binary skips but C1 v2 reads). Report detected/valid
for both binaries per cell.

### Axis 2 — precision cost (corpus delta)

`eval/corpus-count-708.py` on v1.5.8 and on C1 v2. Every added and removed
finding is listed, then labelled **blind**: a sheet with (test source excerpt,
rule id, the rule's one-line claim) and no rule verdict. Then join. tp = the
finding is right about the test as a PoC of an attack; fp = the test is not a
PoC (functional/integration) or the rule's premise does not hold. Report tp/fp
per rule with counts, and **separately** the added findings on non-PoC
functional tests vs on PoCs (a finding on a functional test is a scope
question, not a C1 defect; count it, do not hide it).

### Axis 3 — blind-spot delta

Extend `eval/blindspot` with 3 pairs that hit the gate: an exploit test that
calls `initialize` first, in RG08, RG09 and RG02 shape. Run
`eval/blindspot/run.py` on v1.5.8 and C1 v2; report the direct/blind caught
counts.

## Decision

Merge C1 v2 only on KhomDev's explicit approval, with all three axes in hand.
The PR attaches the tables and stops. [Certain] this is a rule-behaviour change.

## Known limits before running

- The B1 findings are false positives by RG08's own definition (inherited
  assertion), so "recall regained" must not count C1 v2's silence on them as a
  loss.
- One labeller (the implementing agent). The corpus labels are the same reader
  unless the orchestrator re-labels; this is stated, not hidden.
