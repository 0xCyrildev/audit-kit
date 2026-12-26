# priorart

[![KhomDev/priorart MCP server](https://glama.ai/mcp/servers/KhomDev/priorart/badges/score.svg)](https://glama.ai/mcp/servers/KhomDev/priorart)

**Has this audit finding been found before, is it excluded, and can it be paid?**

priorart checks a smart-contract finding against the program page, known issues
and past audits you saved. It answers with quoted lines and page numbers, never
with a verdict.

**It matches shared code identifiers, not meaning.** So it fails in two ways,
both pinned in [`tests/matcher_limits.rs`](tests/matcher_limits.rs):

- **It misses a reworded duplicate.** If the finding names no code that the
  earlier report names, nothing is listed.
- **It lists unrelated bugs.** A different bug in the same two functions is
  still listed.

"Nothing ranked" is not evidence that a finding is new. Read what is listed, and
search by hand as well.

![priorart demo](docs/assets/priorart-demo.gif)

## Install

```sh
cargo install priorart        # or: cargo binstall priorart
```

Rust 1.95 or newer. No API key. Only `priorart fetch` uses the network
([docs/no-network.md](docs/no-network.md)).

## Use

```sh
priorart init my-program                 # 1. make the folder, then save the program page, known issues and audits in it
priorart build my-program                # 2. index it into one file
priorart check finding.md --dossier my-program/my-program.dossier    # 3. check a finding
```

What goes in the folder: [docs/dossier.md](docs/dossier.md).

## Example

The program is fictional ([examples/dossier-demo](examples/dossier-demo)). This
output is generated, and a test keeps it current.

<!-- BEGIN GENERATED EXAMPLE (scripts/regen-readme-examples.sh) -->
$ priorart build examples/dossier-demo
priorart 0.2.5 - dossier dossier-demo (examples/dossier-demo/dossier-demo.dossier)
  3 source(s), 13 item(s)
    audit-finding    1
    known-issue      2
    payout-tier      3
    scope-clause     4
    scope-path       3
  [src-0001] program-page  scope.md  p.1  sha256 b63b6be9771d
  [src-0002] known-issues  known-issues.md  p.1  sha256 a145ccf17597
  [src-0003] audit  audits/internal-review.md  p.1  sha256 64bff58ef788
  note: 3 source(s) indexed (1 audit(s)); 13 item(s) extracted
Next: priorart check <finding.md> --dossier examples/dossier-demo/dossier-demo.dossier

$ priorart check examples/finding-demo.md --dossier examples/dossier-demo/dossier-demo.dossier
priorart 0.2.5 - examples/finding-demo.md against dossier dossier-demo (examples/dossier-demo/dossier-demo.dossier)

HAS THIS BEEN FOUND?  2 prior items to read (share >=2 symbol identifiers)
  [audit: internal-review.md p.1, section M-03 Fee index rounding]  "The consistency check in `FeeLedger.distributeFees` reverts with `FeeAccountingMismatch` when the fee index rounds up past the collected balance."
     shared: feeaccountingmismatch, feeledger, feeledger.distributefees
     their mechanism: rounding_direction   yours: accounting_order_of_operations
  [known-issues: known-issues.md p.1, section Known issues]  "`SwapDesk.swapIn` can reach its cap during high volume; acknowledged, by design."
     shared: swapdesk, swapdesk.swapin
  -> reading list only. priorart does not decide duplicates; see docs/benchmark.md

IS IT EXCLUDED?       no clause class matches your preconditions (attacker: any user; oracle: none)

CAN IT BE PAID?       tier shape: medium_and_above (pays critical/high/medium, floor medium); High is payable (cited: https://example.invalid/lend/rewards, section Rewards)
  "High: 10,000 USD"
  High is at or above the floor (Medium)

NOTES
  - G4 prior audits: Internal review covers src/LoanBook.sol (cited identifier LoanBook), src/FeeLedger.sol (cited identifier FeeLedger) - read that report's findings for this function
  - G3 scope: the finding cites scoped code: LoanBook (in src/LoanBook.sol), FeeLedger (in src/FeeLedger.sol), SwapDesk (in src/SwapDesk.sol)
  - priorart does not decide duplicates, exclusion, or payment. Read the quoted lines.
<!-- END GENERATED EXAMPLE -->

- **Has this been found?** Earlier items that share at least two symbol
  identifiers with your finding, such as function, error or contract names. A
  contract and its function count as two, so one shared function can be enough.
  This is a reading list, not a duplicate warning.
- **Is it excluded?** The program's own out-of-scope clauses that touch a
  condition your finding states.
- **Can it be paid?** Your claimed severity against the reward table you copied
  into `program.yaml`. If the table is missing, it says so and never "payable".

## Limits

How the reading list did on public contests that had already been judged:

| Contest | Unique findings that were still matched to something | Known duplicates found in the top 5 |
|---|---|---|
| Tapioca | 15/60 = 25.0% | 35/64 = 54.7% |
| PoolTogether | 9/40 = 22.5% | 32/85 = 37.6% |
| Maia and Panoptic | 14/26 = 53.8% | 125/369 = 33.9% |

Known issues that priorart should have listed are too few to give a rate: Tapioca
n=1, 0 hits; PoolTogether n=2, 1 hit. The goal was under 30% in the first column,
so the duplicate warning is off. Tapioca had already been read when the rule was
last changed, so its row is not a held-out result; the other contests were frozen
before they were first measured. Confidence intervals, every run and the method
are in [docs/benchmark.md](docs/benchmark.md).

- **It only knows what you saved.** A private or recent report is not in it.
- **It reads your copy of the reward table.** If the copy is wrong, so is the
  answer.
- **It does not check the proof of concept.**
  [realism-gate](https://github.com/KhomDev/realism-gate) does.
- **Some PDFs are read by `pdftotext`**, a separate program that is not
  sandboxed. `--no-pdftotext` turns it off.

More in [docs/limitations.md](docs/limitations.md).

## More

| | |
|---|---|
| [Commands and exit codes](docs/cli.md) | every command and flag |
| [GitHub Action](docs/action.md) | run `check` in CI |
| [MCP server](docs/mcp.md) | eleven read-only tools: `claude mcp add priorart -- priorart-mcp` |
| [Claude Code plugin](plugin/README.md) | and the [directory build](plugin-directory/README.md), which does not run the CLI |
| [Matching](docs/matching.md) | the identifier rule and its false alarms |
| [Exclusion and payout checks](docs/gates.md) | what each one reads |
| [Ledger](docs/ledger.md), [vocabularies](docs/vocab.md), [schemas](docs/schema.md) | the file formats |
| [Rejection dataset](docs/rejections.md) | 113 rows from one researcher's log |
| [What is proven and how](docs/validation.md) | every public claim with its evidence |
| [Moving from viability-gate](MIGRATION.md) | the tool priorart replaced |
| [Research, November 2026](https://github.com/KhomDev/realism-gate/blob/main/docs/research/2026-11-measure-fix-remeasure.md) | measuring both tools and why the warning stays off |

MCP Registry name: `mcp-name: io.github.KhomDev/priorart`

## Licence

Code MITNC-1.1 (MIT + No Capture, see [LICENSE](LICENSE)). The dataset under `data/rejections/` is CC BY 4.0
([docs/licensing.md](docs/licensing.md)).
