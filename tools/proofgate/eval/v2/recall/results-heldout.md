# v2 mutation recall (held-out)

Seed `rg-v2-mutation-2026-12-02`. Detected / valid, Wilson 95%; a cell with fewer than 10 valid mutants is a count.

| Rule | Language | detected / valid | invalid | Wilson 95% |
|---|---|---:|---:|---|
| RG08 | solidity | 12 / 12 | 0 | [0.758, 1.000] |
| RG08 | rust | 7 / 12 | 18 | [0.320, 0.807] |
| RG08 | typescript | 6 / 7 | 14 | [0.487, 0.974] |
| RG08 | move | 1 / 1 | 0 | [0.207, 1.000] |
| RG09 | solidity | 11 / 12 | 0 | [0.646, 0.985] |
| RG09 | rust | 8 / 12 | 0 | [0.391, 0.862] |
| RG09 | typescript | 9 / 12 | 0 | [0.468, 0.911] |
| RG10 | solidity | 7 / 12 | 0 | [0.320, 0.807] |
| RG10 | rust | 0 / 8 | 0 | [0.000, 0.324] |
| RG10 | typescript | 0 / 3 | 1 | [0.000, 0.561] |
| RG11 | solidity | 12 / 12 | 0 | [0.758, 1.000] |
