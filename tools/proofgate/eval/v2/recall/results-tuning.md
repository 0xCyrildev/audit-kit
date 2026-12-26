# v2 mutation recall (tuning)

Seed `rg-v2-mutation-2026-12-02`. Detected / valid, Wilson 95%; a cell with fewer than 10 valid mutants is a count.

| Rule | Language | detected / valid | invalid | Wilson 95% |
|---|---|---:|---:|---|
| RG08 | solidity | 12 / 12 | 1 | [0.758, 1.000] |
| RG08 | rust | 11 / 11 | 66 | [0.741, 1.000] |
| RG08 | typescript | 7 / 7 | 19 | [0.646, 1.000] |
| RG08 | move | 0 / 0 | 0 | — |
| RG09 | solidity | 11 / 12 | 0 | [0.646, 0.985] |
| RG09 | rust | 12 / 12 | 0 | [0.758, 1.000] |
| RG09 | typescript | 10 / 12 | 0 | [0.552, 0.953] |
| RG10 | solidity | 5 / 12 | 0 | [0.193, 0.680] |
| RG10 | rust | 0 / 2 | 0 | [0.000, 0.658] |
| RG10 | typescript | 0 / 3 | 3 | [0.000, 0.561] |
| RG11 | solidity | 12 / 12 | 0 | [0.758, 1.000] |
