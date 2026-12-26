# DRAFT - NOT FOR SUBMISSION

## Question

Does `FeeLedger.distributeFees` assume `rounding-precision` in a way an unprivileged attacker can break, reaching `FeeLedger.distributeFees`?

This is a hypothesis for a proof of concept, not a finding. A PoC that fails to show it falsifies it; a PoC that shows it is the next step.

- Mechanism: `rounding-precision` (generator SX02)
- Assumption: the fee index never rounds past the collected balance
- Falsifier: call distributeFees with a dust balance and assert FeeAccountingMismatch
