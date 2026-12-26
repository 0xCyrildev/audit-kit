# End-to-end corpus run

Binary sha256 `d0a0e446def249574f306864eabad8254e71a4d402919bac24846e0c03f237cb`. Not a precision measurement.

| Corpus | files | suites | tests | parse errors | findings | seconds | peak RSS |
|---|---:|---:|---:|---:|---:|---:|---:|
| in_sample | 891 | 869 | 886 | 2 | 658 | 33.304 | 60.4 MB |
| later | 70 | 70 | 79 | 0 | 8 | 1.938 | 13.6 MB |
| fresh | 57 | 57 | 72 | 0 | 64 | 1.547 | 8.6 MB |

## Findings per rule

| Corpus | Rule | error | warn | note |
|---|---|---:|---:|---:|
| in_sample | RG01 | 0 | 0 | 1 |
| in_sample | RG02 | 0 | 0 | 15 |
| in_sample | RG04 | 0 | 0 | 11 |
| in_sample | RG05 | 0 | 0 | 4 |
| in_sample | RG08 | 0 | 0 | 611 |
| in_sample | RG10 | 0 | 0 | 2 |
| in_sample | RG11 | 0 | 0 | 1 |
| in_sample | RG15 | 0 | 0 | 1 |
| in_sample | RG16 | 0 | 0 | 1 |
| in_sample | RG17 | 0 | 0 | 9 |
| in_sample | RG18 | 0 | 0 | 2 |
| later | RG02 | 0 | 0 | 1 |
| later | RG07 | 0 | 0 | 1 |
| later | RG08 | 0 | 0 | 1 |
| later | RG10 | 0 | 0 | 2 |
| later | RG17 | 0 | 0 | 2 |
| later | RG18 | 0 | 0 | 1 |
| fresh | RG05 | 0 | 0 | 1 |
| fresh | RG08 | 0 | 0 | 55 |
| fresh | RG11 | 0 | 0 | 1 |
| fresh | RG18 | 0 | 0 | 7 |

## Solana sources (eval/solana-poc-v6)

| Source | files | suites | tests | parse errors | findings |
|---|---:|---:|---:|---:|---:|
| ackee-bootcamp | 73 | 14 | 23 | 0 | 15 |
| ackee-breakpoint-2023 | 8 | 4 | 7 | 0 | 3 |
| cs-0xsh1mm3r--solanaplayground | 5 | 5 | 9 | 0 | 3 |
| cs-alphar2--soteria | 10 | 7 | 18 | 0 | 11 |
| cs-ansh-699--poc | 8 | 8 | 8 | 0 | 4 |
| cs-captainlevi2k04--solaudits | 2 | 2 | 4 | 0 | 1 |
| cs-corelia-academy--solana-bootcamp | 4 | 4 | 4 | 0 | 0 |
| cs-cybwithflourish--vulnerable.so | 5 | 5 | 6 | 0 | 10 |
| cs-danielasaboro--solana_badger | 22 | 58 | 81 | 0 | 22 |
| cs-e-okelloh--praxis | 2 | 2 | 6 | 0 | 1 |
| cs-georgeklein--scale-amm | 16 | 46 | 83 | 0 | 7 |
| cs-hifey62--solana-security-pitfalls | 1 | 2 | 2 | 0 | 0 |
| cs-jcabrera702--solana-exploit-lab | 1 | 1 | 1 | 0 | 0 |
| cs-jmcastellanojimenez--rektoff-capstone-project | 1 | 2 | 6 | 0 | 0 |
| cs-justuzair--audits | 1 | 1 | 8 | 0 | 0 |
| cs-kartikvyas1604--safemask | 1 | 2 | 6 | 0 | 1 |
| cs-mm88nl-web--casi-app | 6 | 11 | 14 | 0 | 2 |
| cs-nathfavour--bytesunchecked | 7 | 7 | 8 | 0 | 2 |
| cs-neocryptoquant--solana-security-template | 15 | 14 | 45 | 0 | 37 |
| cs-nishantcoder108--rust-in-practice | 1 | 1 | 5 | 0 | 0 |
| cs-onlybolu--solana-security-examples | 2 | 2 | 4 | 0 | 0 |
| cs-parthrathix0--verified-anchor | 8 | 8 | 164 | 0 | 2 |
| cs-ruxy1212--solana-100-days-mlh | 2 | 1 | 1 | 0 | 0 |
| cs-sadiqsaidu--solana-security-patterns | 2 | 6 | 14 | 0 | 1 |
| cs-seann2003--lending-audit | 1 | 2 | 22 | 0 | 0 |
| cs-solizardking--clawd-percolator | 45 | 42 | 1461 | 0 | 123 |
| cs-tadeoaguilar--solanalearn | 1 | 1 | 2 | 0 | 0 |
| cs-tanishaf28--100-days-of-solana | 1 | 1 | 1 | 0 | 0 |
| cs-tobiayinmiro23--100-days-of-solana | 1 | 1 | 1 | 0 | 0 |
| cs-tobysolutions--solana-defi-course | 1 | 1 | 4 | 0 | 0 |
| cs-tradewithsg--solana-security-examples | 1 | 1 | 1 | 0 | 0 |
| cs-ubuntu-technologies--solana-security-template | 15 | 14 | 45 | 0 | 37 |
| cs-zsh28--rektoff | 2 | 2 | 13 | 0 | 1 |
| neodyme-solana-ctf | 88 | 26 | 78 | 0 | 44 |
| neodyme-workshop | 24 | 8 | 34 | 0 | 17 |
| orderly-code | 87 | 16 | 34 | 0 | 29 |
| orderly-judging | 0 | 0 | 0 | 0 | 0 |
| ottersec-devcave-2025 | 36 | 4 | 4 | 0 | 2 |
| pump-science | 57 | 2 | 11 | 1 | 3 |
| sealevel-attacks | 37 | 0 | 0 | 0 | 0 |
| solana-security-patterns | 16 | 47 | 54 | 0 | 38 |
| solhana-ctf | 15 | 5 | 5 | 0 | 8 |
| web3-master-audit-reports | 14 | 13 | 13 | 0 | 25 |
| woofi-code | 67 | 11 | 15 | 0 | 11 |
| woofi-judging | 0 | 0 | 0 | 0 | 0 |

### Solana findings per rule

| Source | Rule | error | warn | note |
|---|---|---:|---:|---:|
| ackee-bootcamp | RG08 | 0 | 0 | 15 |
| ackee-breakpoint-2023 | RG08 | 0 | 0 | 3 |
| cs-0xsh1mm3r--solanaplayground | RG08 | 0 | 0 | 2 |
| cs-0xsh1mm3r--solanaplayground | RG10 | 0 | 0 | 1 |
| cs-alphar2--soteria | RG02 | 0 | 0 | 4 |
| cs-alphar2--soteria | RG08 | 0 | 0 | 7 |
| cs-ansh-699--poc | RG08 | 0 | 0 | 2 |
| cs-ansh-699--poc | RG09 | 0 | 0 | 1 |
| cs-ansh-699--poc | RG10 | 0 | 0 | 1 |
| cs-captainlevi2k04--solaudits | RG08 | 0 | 0 | 1 |
| cs-cybwithflourish--vulnerable.so | RG08 | 0 | 0 | 6 |
| cs-cybwithflourish--vulnerable.so | RG11 | 0 | 0 | 4 |
| cs-danielasaboro--solana_badger | RG08 | 0 | 0 | 13 |
| cs-danielasaboro--solana_badger | RG09 | 0 | 0 | 9 |
| cs-e-okelloh--praxis | RG10 | 0 | 0 | 1 |
| cs-georgeklein--scale-amm | RG02 | 0 | 0 | 2 |
| cs-georgeklein--scale-amm | RG08 | 0 | 0 | 3 |
| cs-georgeklein--scale-amm | RG09 | 0 | 0 | 1 |
| cs-georgeklein--scale-amm | RG10 | 0 | 0 | 1 |
| cs-kartikvyas1604--safemask | RG10 | 0 | 0 | 1 |
| cs-mm88nl-web--casi-app | RG02 | 0 | 0 | 2 |
| cs-nathfavour--bytesunchecked | RG01 | 0 | 0 | 1 |
| cs-nathfavour--bytesunchecked | RG08 | 0 | 0 | 1 |
| cs-neocryptoquant--solana-security-template | RG02 | 0 | 0 | 6 |
| cs-neocryptoquant--solana-security-template | RG08 | 0 | 0 | 29 |
| cs-neocryptoquant--solana-security-template | RG09 | 0 | 0 | 2 |
| cs-parthrathix0--verified-anchor | RG08 | 0 | 0 | 1 |
| cs-parthrathix0--verified-anchor | RG10 | 0 | 0 | 1 |
| cs-sadiqsaidu--solana-security-patterns | RG02 | 0 | 0 | 1 |
| cs-solizardking--clawd-percolator | RG02 | 0 | 0 | 16 |
| cs-solizardking--clawd-percolator | RG03 | 0 | 0 | 16 |
| cs-solizardking--clawd-percolator | RG04 | 0 | 0 | 3 |
| cs-solizardking--clawd-percolator | RG06 | 0 | 0 | 12 |
| cs-solizardking--clawd-percolator | RG08 | 0 | 0 | 29 |
| cs-solizardking--clawd-percolator | RG09 | 0 | 0 | 4 |
| cs-solizardking--clawd-percolator | RG10 | 0 | 0 | 43 |
| cs-ubuntu-technologies--solana-security-template | RG02 | 0 | 0 | 6 |
| cs-ubuntu-technologies--solana-security-template | RG08 | 0 | 0 | 29 |
| cs-ubuntu-technologies--solana-security-template | RG09 | 0 | 0 | 2 |
| cs-zsh28--rektoff | RG10 | 0 | 0 | 1 |
| neodyme-solana-ctf | RG02 | 0 | 0 | 5 |
| neodyme-solana-ctf | RG03 | 0 | 0 | 1 |
| neodyme-solana-ctf | RG08 | 0 | 0 | 33 |
| neodyme-solana-ctf | RG10 | 0 | 0 | 2 |
| neodyme-solana-ctf | RG11 | 0 | 0 | 3 |
| neodyme-workshop | RG02 | 0 | 0 | 3 |
| neodyme-workshop | RG03 | 0 | 0 | 1 |
| neodyme-workshop | RG08 | 0 | 0 | 12 |
| neodyme-workshop | RG10 | 0 | 0 | 1 |
| orderly-code | RG02 | 0 | 0 | 5 |
| orderly-code | RG03 | 0 | 0 | 1 |
| orderly-code | RG06 | 0 | 0 | 1 |
| orderly-code | RG08 | 0 | 0 | 16 |
| orderly-code | RG09 | 0 | 0 | 1 |
| orderly-code | RG18 | 0 | 0 | 5 |
| ottersec-devcave-2025 | RG08 | 0 | 0 | 2 |
| pump-science | RG08 | 0 | 0 | 2 |
| pump-science | RG10 | 0 | 0 | 1 |
| solana-security-patterns | RG01 | 0 | 0 | 1 |
| solana-security-patterns | RG08 | 0 | 0 | 37 |
| solhana-ctf | RG08 | 0 | 0 | 5 |
| solhana-ctf | RG11 | 0 | 0 | 3 |
| web3-master-audit-reports | RG02 | 0 | 0 | 13 |
| web3-master-audit-reports | RG05 | 0 | 0 | 2 |
| web3-master-audit-reports | RG06 | 0 | 0 | 4 |
| web3-master-audit-reports | RG10 | 0 | 0 | 2 |
| web3-master-audit-reports | RG17 | 0 | 0 | 4 |
| woofi-code | RG02 | 0 | 0 | 2 |
| woofi-code | RG08 | 0 | 0 | 9 |
