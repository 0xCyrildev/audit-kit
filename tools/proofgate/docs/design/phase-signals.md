# Phase from data flow, not names

Status: **design only**. Not implemented. The regression net this design
requires (Workstream 4c: setup-word metamorphic relations) does not exist yet,
and the change may move `f1_binding` outcomes, which the plan makes a
maintainer decision with the evidence attached.

## The problem

The Solana model decides where the exploit starts from names. A transaction
whose entry point or instruction text carries a setup word (`init`, `create`,
`fund`, `mint`, `update_config`, ...) is classified as setup; the first
transaction that is not classified that way starts the exploit
(`rg_model::exploit`). The vocabulary is one list (`SETUP_TX_WORDS`) and one
function (`says_setup_words`), which is the right shape, but it is still a
name.

Two shipped defects came from it:

- **1.5.4 / 1.5.5 false negatives.** A renamed last transaction
  (`fund_attacker` followed by `withdraw`) was demoted, and the test lost its
  exploit step. 1.5.6 fixed the symptom by demoting a setup-word transaction
  only when an exploit transaction follows it, but the classification is still
  lexical.
- **The RG04 `fund_*` gap.** A state write placed after a step named with a
  setup word is treated as a setup write and is not reported. A PoC that
  funds the attacker and then writes protocol state is a real exploit shape;
  the name hides it.

A name is evidence about intent. What the test actually does is in the data:

1. **Who signs.** A signer that also signed the world-building steps, or that
   holds a role the program model names, is not an attacker.
2. **What is written.** A transaction that writes a program-owned account is
   part of the attack even when its name says `fund`; a transaction that only
   moves the test's own lamports is setup even when its name says `attack`.
3. **What the assertions read.** The final assertions name the quantities the
   PoC claims to have changed. The steps that produce those quantities are the
   exploit; the steps that only establish preconditions are setup.
4. **The measured window.** A read taken before the first write to the
   asserted subject is a baseline, not an attack step.

## Proposed signals

### S1 — the measured window (already partly built)

`rg_model::exploit` already computes a window between a baseline read and the
final assertion for RG10. Generalise it:

- For every assertion in the test, collect the identities it reads (through
  the trace's `key`/`reads_in`).
- The **measured subjects** are those identities.
- The **window** runs from the last baseline read of each subject to the
  assertion.
- A step inside the window that writes one of the subjects is an exploit
  step. A step outside it is setup unless it is a precondition of a step
  inside it.

### S2 — signers and authority

- Collect the signer sets of the world-building prefix (the steps before the
  first write to a measured subject) and of the candidate exploit steps.
- A transaction whose signers are a subset of the setup prefix's signers is
  not the attacker acting alone. That is RG02/RG03 evidence, not a phase
  signal on its own, but it disambiguates a `fund` step signed by the victim.
- The program model (`--model-target`) names the authority each entry point
  requires; a step that supplies it is a privileged step, whatever its name.

### S3 — writes

- The existing harness events give `WriteAccount` and instruction accounts.
  A write to an account the program under test owns is a state change.
- Balance writes (lamports, token amounts) are funding and stay setup unless
  the assertion reads that balance.

### S4 — names, demoted to a tie-breaker

`says_setup_words` stays, but only when S1-S3 do not decide: a step that
neither writes a measured subject nor is signed differently from the prefix,
and whose name says setup, is setup. A step that writes a measured subject is
never demoted by its name.

## Invariants

1. **No f1_binding outcome changes.** `tests/f1_binding.rs` has 12
   must-not-fire and their must-still-fire twins. Any change in an outcome is
   a stop, not a test update.
2. **No corpus outcome changes without a maintainer decision.** Run the
   Solana corpus (45 sources) and the metamorphic relations; a rule-outcome
   change is reported with the source, the step and both phases before it is
   accepted.
3. **The setup-word relations are the net.** For every `SETUP_TX_WORDS` entry
   and every position (prefix, infix, suffix), renaming the instruction must
   not change the phase of a step that writes a measured subject. Where a
   rename does change it, the data-flow signal is wrong, and the design is
   not ready.
4. **A step with no model data keeps the old answer.** Unknown must not become
   exploit by default: the fallback is the position rule, then the name.

## What would justify implementation

- 4c's setup-word relations exist and pass on the current model.
- A hand-labelled sample of at least 20 corpus tests where the name rule and
  the data-flow rule disagree, with a verdict per test.
- The `f1_binding` suite is byte-identical before and after in outcomes.
- RG04 and RG10 corpus counts move only where the labelled sample says the
  data-flow phase is right.

## What this does not do

- It does not read the program's source. It reads the test's data flow and,
  optionally, the program model's authority requirements.
- It does not resolve types or instruction account metas that the harness
  writes opaquely.
- It does not change RG01-RG03, which are about who acts, not when the attack
  starts; it only consumes their authority facts.
