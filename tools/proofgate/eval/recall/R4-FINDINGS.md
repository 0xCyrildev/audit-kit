# R4 findings (2026-12-02)

What the review of the first recall run (`results.*`) turned up, in the order the
plan asked for. Numbers are from this tree; everything is conditional on the
tool **reading** the test (see "What the recall number does not say").

## 1. Corrected recall

Frozen 1.5.7 binary, structural mutants, `results-r4.md` (all 708 .rs/.ts corpus
files filtered by the amendment; sources sampled per language):

- RG08: Solidity 27/27, Rust 7/7, TypeScript 43/43. RG09: Solidity 2/2,
  Rust 34/34, TypeScript 41/41. RG11: Solidity 147/147. RG10: 0 valid mutants in
  this sample. Misses: 0. Wilson lower bounds are 0.875 to 0.975 where n >= 10.
- The first run's 12 misses were: 3 negated assertions (rule correct), 4 destroyed
  chai chains (invalid mutants), 2 disabled legacy tests, the RG08 Rust miss
  (a Windows CR CR LF write artifact, section 3), and 2 TypeScript tests the rules
  do not read as PoCs. Full table: `AMENDMENT-R4-2026-12-02.md`.
- The predicates for RG08, RG10 and RG11 still read the tool's own model, so
  "valid" is not independent of the tool there. Only RG09's predicate (source
  text) is. Verdicts in the sample are one reader's.

## 2. Root cause of the TypeScript "FN lead": a gate, not a weak rule

The gate `check_test` applies before any rule runs: a test is skipped when it is
"setup for later tests" or drives no harness. Disclosure run
(`results-r4-ungated.md`, the generator without the gate): RG09 TypeScript is
23/43 (Wilson [0.389, 0.675]) instead of 41/41, and 339 TypeScript tests in the
RG09 scan are read only as setup. So the apparent miss was "the tool is silent
on tests it classifies as setup".

The classifier (`body_only_configures`) called a test setup when ANY call in it
had a configuring name, so a test that runs `initialize` to build its own vault
and then sends the insecure instruction was skipped by every rule.

**C1 (written, NOT merged; `r4/c1-setup-gate`, draft PR)**: read the
`program.methods.<ix>()` instructions the test sends; setup only when all
configure. Corpus effect (708 files, frozen 1.5.7 vs C1): 319 -> 325 findings in
8 files: 11 added (RG02 +8, RG03 +1, RG09 +1, RG08 +1) and 5 removed (RG08).

Labels, one reader (the implementing agent) reading the source; the rule's verdict
was known to the reader, so this is not a blinded label. True positive (TP) = the finding is right about the test
as a PoC, false positive (FP) = the test is not a PoC of an attack, or the rule's
premise does not hold:

| # | File:line (solana-poc-v6) | Rule | Label | Reason |
|---|---|---|---|---|
| 1 | cs-mm88nl-web--casi-app/tests/casi-escrow.ts:907 | RG03 | FP | `setDelegate` by a fresh keypair is setup for a rejection test; the call under test is `settleBeamDelegated` expecting `Unauthorized` |
| 2 | cs-mm88nl-web--casi-app/tests/config-admin-and-delegated-flash.ts:409 | RG02 | FP | functional test of `transfer_admin`; no attack is claimed |
| 3 | same file:427 | RG02 | FP | same test, handing admin back |
| 4 | cs-nathfavour--bytesunchecked/tests/vuln_type_confusion.ts:11 | RG08 | **TP** | the exploit test sends the insecure call and asserts nothing (only a comment) |
| 5 | cs-seann2003--lending-audit/tests/meta-lend.ts:2740 | RG09 | **TP** | `normalResult` is computed from constants in the test (`50*1e6*1100/1000`); `greaterThan(0)` cannot fail |
| 6-9 | orderly-code/solana-vault/.../01_messaging.test.ts:359, 441, 539, 566 | RG02 | FP x4 | an integration test of messaging and deposits (`commitVerification`, `lzReceive`, `setBroker`, `deposit` signed by the provider wallet); setup and feature calls, no attack claimed |
| 10-11 | woofi-code/WOOFi_Solana/tests/1_woofi_swap.ts:124, 273 | RG02 | FP x2 | `setPoolAdmin` and `tryQuery` in a functional swap test |

Added findings: 2 TP, 9 FP. The 5 removed RG08 findings (two in
solana-security-patterns/examples/03-arithmetic-overflow/tests/secure.ts, two in
examples/05-account-closure/tests/secure.ts, one in woofi-code/.../1_woofi_swap.ts:354)
are tests that print values and assert nothing; at least the first and last of
these read as true positives, so C1 as written also **loses true positives**
(cause not diagnosed). The RG02 FPs share a cause: the corpus holds functional
tests, and a file with a mixed bag of calls now gets read. The same shape is
already reported in the frozen build at config-admin-and-delegated-flash.ts:374
and :396 and 01_messaging.test.ts:673.

**Decision: C1 is not merged.** 9 of 11 added findings are false positives and
it removes true positives. A better gate would need to separate "the test
claims an attack" from "the test exercises the program", which is a rule
decision, not a fix.

## 3. C2: the Windows RG08 Rust miss is a harness artifact

`Path.write_text` turns CRLF into CR CR LF on Windows; the tool is silent on a
CR CR LF file. Fixed in the harness (`write_exact`, newline=""). No rule change.
Not a realistic input, so no rule change is proposed.

## 4. C3: RG02 on tool-drawn tests

RG02 now skips a test the frontend drew from a top-level script or unasked
fragment, as RG08 does. Corpus effect: none. One test.

## 5. Blind-spot cases (D2)

`eval/blindspot`: 34 hand-built cases, 17 pairs. Frozen 1.5.7 and the C3 build give the
same result: direct 14/17, blind 13/17. Of 14 informative pairs, one blind twin
is missed (`ts-rg02-blind`, wrapper `asAdmin(builder)`); three pairs have a direct
twin the rule does not report (undiagnosed fixture-trigger issue) and carry no
inference. A smoke set, not a recall estimate. See its README.

## 6. Not done

- D1 compile oracle: not run. `forge` is not installed on the box and Rust PoC
  workspaces need their dependencies; recorded so nobody reads the absence as a pass.
- A second reader for the sample verdicts and for the C1 labels above.
- Cross-file helpers (the tool reads one file at a time).

## What the recall number does not say

It says: given a PoC the tool reads, deleting or neutering the named assertion
is found. It does not say the tool finds such defects in PoCs it declines to
read, nor that a clean result means the PoC is valid.
