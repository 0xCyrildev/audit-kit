# B3 evaluation: C1 v2 on both axes (R5, 2026-12-03)

Pre-registered in `AMENDMENT-R5-C1-V2-PREREG.md` before running. Binaries:
v1.5.8 = build of tag `v1.5.8` (`e0efa0f`); C1 v2 = this branch's build. Corpus
`.corpus/solana-poc-v6` (708 `.rs`/`.ts` files), `eval/corpus-count-708.py`.

## Axis 1 — recall regained (mutation, A2 harness)

`eval/recall/run.py --no-gate`, generator = this branch, measured binary as
noted. The denominator is the same; the measured binary's reach differs.

| Cell | v1.5.8 detected/valid | C1 v2 detected/valid |
|---|---:|---:|
| RG08 typescript | 48/68 | **49/68** |
| RG09 typescript | 38/68 | **49/68** |
| RG08 rust | 7/9 | 7/9 |
| RG09 rust | 34/39 | 34/39 |
| RG08 solidity | 27/27 | 27/27 |

C1 v2 reads the gated tests, so on the ungated mutants it detects **11 more
RG09 TypeScript** and **1 more RG08 TypeScript**. That is the recall the gate
was costing.

## Axis 2 — precision cost (corpus delta, blind labels)

`python eval/corpus-delta.py <v1.5.8> <C1v2> delta.json` → base 313, cand 322
findings: **16 added, 7 removed**. Labelled blind from source (sheet:
`eval/corpus-label-sheet.py`, verdicts recorded before joining to the rule's
fired set). tp = right about the test as a PoC of an attack; fp = the test is
not a PoC, or the rule's premise does not hold.

| Kind | Rule | tp | fp |
|---|---|---:|---:|
| added | RG02 | 0 | 7 |
| added | RG03 | 0 | 2 |
| added | RG08 | 3 | 3 |
| added | RG09 | 1 | 0 |
| removed | RG02 | 0 | 1 |
| removed | RG08 | 1 | 5 |
| **added total** | | **4** | **12** |
| **removed total** | | **1** | **6** |

- **Added, 4 TP / 12 FP.** The 4 TPs: `insecureInitializev1/v2` (RG08, two
  exploit tests that assert nothing), `vuln_type_confusion` (RG08, user→admin
  action, no assertion), `meta-lend.ts:2740` (RG09, `normalResult` from
  constants). The 12 FPs are functional/integration tests (admin transfer,
  deposit, reinit) and `expect.fail` rejection tests.
- **Removed, 1 TP / 6 FP.** The 6 FPs are the B1 five (mocha `before`
  inheritance: the test inherits a sibling's assertion, so "asserts nothing" is
  false once the sibling is read) plus `exploit-0.ts:50` (empty challenge
  template). The 1 TP is `1_woofi_swap.ts:354` `swap_from_usdc_to_sol`: real
  swap transactions and no own assertion; C1 v2 reads it but the inherited
  asserts suppress RG08. **This is the one genuine conflicting TP** and it is
  reported, not hidden.
- **Scope split (not a C1 defect but counted).** Of the 12 added FPs, 10 are on
  **non-PoC functional/integration tests** (RG02 on admin/deposit/messaging and
  RG03 on a control test) — the tool being run on tests that are not PoCs, a
  shape the frozen build already raises at other lines in the same files. 2
  (RG08 `pool-creation-exploits` EXPLOIT-1/-2) are rejection tests with
  `expect.fail` in a `try`, i.e. PoCs read as if assertion-free.

## Axis 3 — blind-spot delta (3 gate pairs added)

`eval/blindspot` gains 6 cases (3 pairs) whose exploit test calls
`initialize(..)` first and has a later sibling, so v1.5.8's gate skips it:

| Case | v1.5.8 | C1 v2 |
|---|---|---|
| ts-gate-rg08-direct | missed | **caught** |
| ts-gate-rg08-blind | missed | **caught** |
| ts-gate-rg09-direct | missed | **caught** |
| ts-gate-rg09-blind | missed | **caught** |
| ts-gate-rg02-direct | missed | **caught** |
| ts-gate-rg02-blind | missed | missed (same `asAdmin(builder)` wrapper limit as `ts-rg02-blind`) |

Whole set (now 40 cases / 20 pairs):

| | v1.5.8 | C1 v2 |
|---|---:|---:|
| direct caught | 14/20 | **17/20** |
| blind caught | 13/20 | **15/20** |

The 3 new direct and 2 new blind catches are exactly the gate cases.

## Recommendation

C1 v2 **buys real recall** — 11 RG09 and 1 RG08 TypeScript mutants on the
ungated table, and 3 direct + 2 blind gate cases — and its corpus cost is **4
added TPs against 12 added FPs**, most of the FPs being the tool run on
non-PoC functional tests (a scope question the frozen build already has). It
removes 6 FPs (the B1 mocha-inheritance findings) and loses **one** genuine
RG08 TP (`swap_from_usdc_to_sol`, `1_woofi_swap.ts:354`) to the same
inheritance effect.

**Recommendation: merge C1 v2**, with the `swap_from_usdc_to_sol` loss and the
RG02-on-functional-tests scope recorded as known. The setup gate is the largest
known recall hole (R4 review); this closes most of it without a measured recall
loss and with a small, characterized precision cost. Merge only on KhomDev's
explicit approval.

## What this does not show

- One labeller (the implementing agent), not blind to the rule's premise beyond
  the sheet — the pre-registration said the sheet withholds the verdict; joined
  after. A second labeller is still the credibility gap.
- Mutation recall for RG08/RG09 is model-coupled (RG09's validator is
  independent; RG08's is not), as in the R4 amendment.
- The corpus is the same 708 files R4 used; a fresh corpus is not in this round.
