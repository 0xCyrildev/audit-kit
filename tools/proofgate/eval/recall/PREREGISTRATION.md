# Pre-registration: mutation recall with `realism-gate mutate`

Written 2026-12-02, before any number from this harness is reported. It
amends C1 of `eval/v2/PREREGISTRATION.md`, whose regex generator produced
invalid mutants (RG10 Rust: 8 of 8 invalid; RG08 Rust: 4 of 5 misses were
not tests) and therefore measured the generator, not the tool.

## What changed from C1

1. **The generator is the tool's own model.** `realism-gate mutate` parses a
   PoC with the frontend the tool uses, finds the test and the assertion,
   baseline read or fork in the trace, and edits the source at that
   expression's span. A regex cannot touch a string or a comment; this cannot
   touch a node the model does not have.
2. **Validity is structural and does not consult the target rule.** A mutant
   is valid only when (a) it parses with no errors, and (b) an independent
   predicate finds the defect the operator injected: no assertion in the
   exploit for RG08, two equal operands for RG09, only the post-attack read
   for RG10, an unpinned fork or live cluster for RG11. `tool_fires` is
   recorded for information; it is not a condition of validity. Detection is
   measured by running the frozen binary, never by the generator.
3. **Every operator is eligible only on a base that raises no finding for the
   target rule.** A base with the defect already present is refused.
4. **A refusal is recorded, not dropped.** An assertion that shares a line
   with other code, an expression that cannot be located, and a base with no
   eligible shape all produce an invalid row with a reason.

## Operators and coverage

| Rule | Operator | Solidity | Rust | TypeScript | Move |
|---|---|---|---|---|---|
| RG08 | `drop-assertion` | yes | yes | yes | model only |
| RG09 | `same-value-assertion` | yes | yes | yes | no |
| RG10 | `drop-baseline` | yes | yes | yes | no |
| RG11 | `unpin-fork` | yes | yes | yes | no |

Operators for RG01-RG07 are **not** implemented in this amendment. The cheats
the rule pages document (`prank`, `deal`, `vm.store`, `vm.etch`, `mockCall`, a
role grant, a program account write) need a target expression the model can
name, and injecting one without that is how the v2 generator produced invalid
mutants. They are a follow-up, and no recall number is claimed for them.

## Corpora, split and sample

- Solidity: DeFiHackLabs `src/test` at the pinned commit in
  `eval/corpus.json`, and DeFiVulnLabs `src/test`.
- Rust and TypeScript: the eight pinned repositories in
  `eval/solana-poc-v6/corpus.json` (`.ts` files that are not `.d.ts`).
- Split: `sha256("rg-recall-mutate-2026-12-02|<source id>") mod 100`;
  `<= 49` tuning, the rest held-out. Fixed before any run.
- Every eligible source contributes every valid mutant the operators produce
  for the rule. There is no per-source cap; the first 150 sources per language
  in path order are scanned, as in the sample generator.
- Cells with fewer than 10 valid mutants are reported as counts, not rates.

## Measurement

For each valid mutant the frozen binary runs once:

```
realism-gate check <mutant> --no-declaration --no-config --format json --fail-on never
```

Detected when a finding with the target rule id is in that report. Recall is
detected / valid with a Wilson 95% interval (`z = 1.959964`), per rule ×
language × split. The measured binary is the released 1.5.7 artifact
(`v1.5.7`, commit `0fa6faf`), sha256 recorded in `eval/recall/FREEZE.md`; the
generator is the commit that adds `mutate`, recorded there too. If the
generator and the measured binary differ, that is stated.

## What this does not measure

- Single-file analysis: a mutant is checked as one file, so a helper in
  another file is not inlined. The base eligibility uses the same boundary,
  so the comparison is consistent, but the number is not the whole-project
  number.
- No compilation. The operators refuse a mutant that does not parse, but they
  do not run `cargo check` or `forge build`. A mutant that parses and does not
  type-check is still counted valid. Compilation is left to the caller and is
  not part of this pre-registration.
- RG01-RG07, RG12-RG20 and Move have no operators here.
- RG10 on Solidity: the Solidity trace has no setup phase inside the test
  function, so the "declared read before the exploit" model the operator uses
  does not apply. The operator is implemented but produced no defect-present
  Solidity row; the sample's RG10 rows are Rust/TypeScript.
- One reader (the implementing agent) sets the sample verdicts; the sample is
  a validity audit, not a second human label. Every precision number elsewhere
  remains one reader's judgement until a second labeller exists.
