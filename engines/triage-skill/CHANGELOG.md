# Changelog

## 1.2.0 - 2026-12-16

- Reproduction: preserve evidence before cleanup - never delete the only copy
  of a test, script or capture you produced; hash it into an evidence directory.
- Wording law: a sentence mapped to a ledger row may cite its CID instead of
  the inline `[UNPROVEN]` tag; every hedge needs one of the two.
- Note template: length scales with the decision, not the template.
- CVSS: explicit fallback ladder (official calculator -> library -> `PENDING
  CALCULATOR` recorded as an open item); hand-computation still prohibited.
- Dedupe: `UNCHECKED` only after a documented search (repo `audits/`, docs,
  advisories, workspace reports, published known-issue list); never assert
  duplicate or novelty from memory.
- Web3 fingerprint: each item recorded as a value or `MISSING`, with how each
  `MISSING` bounds the verdict.
- G3: when a PoC file inherits a suite, report authored vs inherited test
  results and whether inherited failures also fail in the parent file.
- Summary: must be plain-language and actionable without the ledger.

## 1.1.0 - 2026-12-16

- Proof doctrine: every claim is PROVEN / DISPROVEN / UNPROVEN - no implied
  state; every sentence must point at an artifact; wording is evidence.
- Wording law: banned hedge words unless tagged, exact scope words, counted
  numbers, evidence-named identities, an artifact behind every arrow.
- Mandatory adversarial pass in G3.
- Evidence tiers now bound wording as well as severity.
- Claim ledger gains proof state + artifact-pointer columns.
- Verdicts restated as proof obligations.
- Severity requires explicit "Proven impact" and "Potential uplift (unscored)"
  lines.
- Web3 section: fingerprint, public-record check (audits/known issues/design
  docs/program exclusions), and chain-escalation rules.
- Three new definition-of-done checks; six new anti-patterns.

## 1.0.0 - 2026-12-15

- Initial release: intake, scope, evidence tiers, reproduction ladder, claim
  ledger, verdict taxonomy, severity (CVSS v4.0 + company bands), impact and
  asset tiers, dedupe, ownership/SLA/escalation, remediation guidance, triage
  note template, reporter question bank, special cases, anti-patterns,
  definition of done, worked example, metrics.
