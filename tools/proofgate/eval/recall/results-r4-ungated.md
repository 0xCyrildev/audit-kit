# Mutation recall (structural mutants)

Seed `rg-recall-mutate-2026-12-02`; split **all**. Detection / valid; Wilson 95% where n >= 10, otherwise counts.

| Rule | Language | Detected / valid | 95% interval |
|---|---|---:|---|
| RG08 | solidity | 27/27 | [0.875, 1.000] |
| RG08 | rust | 7/9 | count (9 < 10) |
| RG08 | typescript | 52/77 | [0.565, 0.769] |
| RG09 | solidity | 2/2 | count (2 < 10) |
| RG09 | rust | 34/39 | [0.733, 0.944] |
| RG09 | typescript | 45/72 | [0.510, 0.728] |
| RG10 | solidity | 0/0 | count (0 < 10) |
| RG10 | rust | 0/0 | count (0 < 10) |
| RG10 | typescript | 0/2 | count (2 < 10) |
| RG11 | solidity | 147/147 | [0.975, 1.000] |
| RG11 | rust | 0/0 | count (0 < 10) |
| RG11 | typescript | 0/0 | count (0 < 10) |

Sources (after the R4 corpus filter): solidity 150 scanned of 948 eligible, rust 150 scanned of 464 eligible, typescript 150 scanned of 244 eligible.

Misses recorded: 61.
- RG08 rust `.corpus/solana-poc-v6/cs-solizardking--clawd-percolator/programs/percolator-prog/tests/v16_baseline_smoke.rs` (tuning) test `smoke_engine_a10_max_margin_bps_is_at_designed_value` line 131 [gated: the test drives no Solana harness, so the tool does not read it]
- RG08 rust `.corpus/solana-poc-v6/cs-solizardking--clawd-percolator/programs/percolator-prog/tests/v16_fee_split.rs` (tuning) test `fee_split_error_ordinals_are_pinned` line 245 [gated: the test drives no Solana harness, so the tool does not read it]
- RG08 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/CRITICAL_TESTS_IMPLEMENTED.ts` (held-out) test `Should reject pool creation with stale oracle price` line 447 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/admin-operations.ts` (held-out) test `should reject price below minimum` line 124 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/advanced-coverage.ts` (held-out) test `Should graduate at exact threshold` line 244 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/comprehensive.ts` (held-out) test `Should create pools with different curve types` line 339 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/critical-coverage.ts` (held-out) test `Should reject negative oracle price` line 369 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/edge-cases-final.ts` (held-out) test `Should reject mint with mint authority not revoked` line 284 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/graduation-overflow-tests.ts` (held-out) test `1. Should graduate at exact threshold (accumulated CRX == threshold)` line 236 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/quote-whitelist-audit.ts` (tuning) test `Should reject approved_quote_count > 5 in initialize` line 154 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-jmcastellanojimenez--rektoff-capstone-project/tests/meta-lend.ts` (tuning) test `Create oracles for both assets` line 325 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-justuzair--audits/contests/others/rektoff-metalend/tests/meta-lend.ts` (held-out) test `Create oracles for both assets` line 326 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-kartikvyas1604--safemask/examples/solana-demo.ts` (held-out) test `Initialize protocol` line 180 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-mm88nl-web--casi-app/tests/casi-escrow.ts` (held-out) test `sends full amount to streamer on approve for a 1 USDC flash` line 359 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-nathfavour--bytesunchecked/tests/vuln_account_closing.ts` (held-out) test `Closes account (Insecure - Data remains)` line 37 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-nathfavour--bytesunchecked/tests/vuln_arithmetic_overflow.ts` (tuning) test `Exploits arithmetic overflow (Insecure)` line 34 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-nathfavour--bytesunchecked/tests/vuln_hook_reentrancy.ts` (tuning) test `Performs withdrawal (Insecure)` line 32 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-nathfavour--bytesunchecked/tests/vuln_pda_seed_leak.ts` (held-out) test `Initializes insecure PDA with raw sensitive seeds` line 29 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-nishantcoder108--rust-in-practice/experiment/rektoff/capstone_bootcamp_3_/tests/meta-lend.ts` (held-out) test `Initialize protocol` line 163 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-onlybolu--solana-security-examples/tests/authority-checks.ts` (held-out) test `Initializes the treasury with the correct authority` line 46 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-sadiqsaidu--solana-security-patterns/programs/01_missing_account_validation/tests/exploit.ts` (tuning) test `initializes vault` line 70 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-sadiqsaidu--solana-security-patterns/programs/02_missing_authority_check/tests/exploit.ts` (tuning) test `initializes config with admin` line 59 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-seann2003--lending-audit/tests/meta-lend.ts` (tuning) test `Create oracles for both assets` line 306 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-tradewithsg--solana-security-examples/tests/missing-account-validation.ts` (tuning) test `❌ allows unauthorized profile update in vulnerable program` line 96 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/cs-zsh28--rektoff/capstone/tests/meta-lend.ts` (held-out) test `Create oracles for both assets` line 326 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/orderly-code/solana-vault/packages/solana/contracts/tests/01_messaging.test.ts` (tuning) test `lzReceive` line 438 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG08 typescript `.corpus/solana-poc-v6/orderly-code/solana-vault/packages/solana/contracts/tests/02_configuration.test.ts` (tuning) test `initializes vault` line 133 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 rust `.corpus/solana-poc-v6/cs-parthrathix0--verified-anchor/rust/verified-anchor/tests/behavior.rs` (tuning) test `escape_hatch_compiles_and_is_listed_as_unproven` line 2161 [gated: the test drives no Solana harness, so the tool does not read it]
- RG09 rust `.corpus/solana-poc-v6/cs-solizardking--clawd-percolator/programs/percolator-prog/tests/v16_baseline_smoke.rs` (tuning) test `smoke_engine_a10_max_margin_bps_is_at_designed_value` line 131 [gated: the test drives no Solana harness, so the tool does not read it]
- RG09 rust `.corpus/solana-poc-v6/cs-solizardking--clawd-percolator/programs/percolator-prog/tests/v16_fee_split.rs` (tuning) test `fee_split_error_ordinals_are_pinned` line 245 [gated: the test drives no Solana harness, so the tool does not read it]
- RG09 rust `.corpus/solana-poc-v6/cs-solizardking--clawd-percolator/programs/percolator-prog/tests/v16_fork_b3_nft_cpi.rs` (held-out) test `nft_tags_are_correct` line 301 [gated: the test drives no Solana harness, so the tool does not read it]
- RG09 rust `.corpus/solana-poc-v6/cs-solizardking--clawd-percolator/programs/percolator-prog/tests/v16_fork_lp_vault_state_tests.rs` (held-out) test `lp_vault_tags_are_contiguous_74_to_80` line 83 [gated: the test drives no Solana harness, so the tool does not read it]
- RG09 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/CRITICAL_TESTS_IMPLEMENTED.ts` (held-out) test `Should reduce tracked amount on partial sell` line 964 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/advanced-coverage.ts` (held-out) test `Should graduate at exact threshold` line 244 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/comprehensive.ts` (held-out) test `Should create pools with different curve types` line 339 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/critical-coverage.ts` (held-out) test `Should reduce tracked amount on partial sell` line 896 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/graduation-overflow-tests.ts` (held-out) test `1. Should graduate at exact threshold (accumulated CRX == threshold)` line 236 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/platform-integration-tests.ts` (tuning) test `Should create pool with sponsored fees` line 167 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/pool-creation-exploits.ts` (tuning) test `EXPLOIT-3: Should accept valid token supply range` line 278 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/quote-whitelist-audit.ts` (tuning) test `Should allow authority to update whitelist` line 423 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-georgeklein--scale-amm/tests/security-tests.ts` (tuning) test `ERROR-5: Already graduated error (trying to graduate twice)` line 344 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-jmcastellanojimenez--rektoff-capstone-project/tests/meta-lend.ts` (tuning) test `Initialize protocol` line 286 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-justuzair--audits/contests/others/rektoff-metalend/tests/meta-lend.ts` (held-out) test `Initialize protocol` line 287 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-kartikvyas1604--safemask/examples/solana-demo.ts` (held-out) test `Initialize protocol` line 180 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-mm88nl-web--casi-app/tests/casi-escrow.ts` (held-out) test `sends full amount to streamer on approve for a 1 USDC flash` line 359 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-mm88nl-web--casi-app/tests/config-admin-and-delegated-flash.ts` (held-out) test `pause blocks new initialize_escrow but not settling an already-Pending escrow` line 331 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-nathfavour--bytesunchecked/tests/vuln_account_closing.ts` (held-out) test `Closes account (Insecure - Data remains)` line 37 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-nathfavour--bytesunchecked/tests/vuln_arithmetic_overflow.ts` (tuning) test `Exploits arithmetic overflow (Insecure)` line 34 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-nathfavour--bytesunchecked/tests/vuln_hook_reentrancy.ts` (tuning) test `Performs withdrawal (Insecure)` line 32 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-nathfavour--bytesunchecked/tests/vuln_pda_seed_leak.ts` (held-out) test `Initializes insecure PDA with raw sensitive seeds` line 29 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-nathfavour--bytesunchecked/tests/vuln_zero_copy_alignment.ts` (held-out) test `Initializes and updates zero-copy account` line 31 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-nishantcoder108--rust-in-practice/experiment/rektoff/capstone_bootcamp_3_/tests/meta-lend.ts` (held-out) test `Initialize protocol` line 163 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-sadiqsaidu--solana-security-patterns/programs/01_missing_account_validation/tests/exploit.ts` (tuning) test `initializes vault` line 70 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-sadiqsaidu--solana-security-patterns/programs/02_missing_authority_check/tests/exploit.ts` (tuning) test `initializes config with admin` line 59 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-seann2003--lending-audit/tests/meta-lend.ts` (tuning) test `Initialize protocol` line 269 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-tradewithsg--solana-security-examples/tests/missing-account-validation.ts` (tuning) test `❌ allows unauthorized profile update in vulnerable program` line 96 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/cs-zsh28--rektoff/capstone/tests/meta-lend.ts` (held-out) test `Initialize protocol` line 287 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/orderly-code/solana-vault/packages/solana/contracts/tests/01_messaging.test.ts` (tuning) test `lzReceive` line 438 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG09 typescript `.corpus/solana-poc-v6/orderly-code/solana-vault/packages/solana/contracts/tests/02_configuration.test.ts` (tuning) test `initializes vault` line 133 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG10 typescript `.corpus/solana-poc-v6/cs-mm88nl-web--casi-app/tests/casi-escrow.ts` (held-out) test `rejects settle_beam twice (vault closed after first settle)` line 498 [gated: the tool reads this test as setup for the tests after it, not as a PoC]
- RG10 typescript `.corpus/solana-poc-v6/cs-mm88nl-web--casi-app/tests/security-findings.ts` (held-out) test `initialize_escrow accepts an arbitrary amount unrelated to any external price — the program has no price concept, and (per code review) nothing server-side checks it either` line 358 [gated: the tool reads this test as setup for the tests after it, not as a PoC]

Ungated run (`mutate --no-gate`): the generator also edits tests the rules do not read, and labels each such mutant `gated: true`. The denominator is therefore larger than the gated table's; a gated miss carries the gate's reason after its line.

Reproduce with `python eval/recall/run.py --binary <binary> --out ... --md ...`.
The generator is `realism-gate mutate`; validity is structural and does
not consult the rule's verdict. The measured binary is the one passed in.
