# red-team-triage

A proof-first triage skill for red team, pentest, bug bounty and vulnerability
reports. It adjudicates claims instead of summarizing them: every claim ends
`PROVEN`, `DISPROVEN`, or explicitly `UNPROVEN` with a blocker, every sentence
in the output note is backed by an artifact, and severity never exceeds
demonstrated impact.

## What it does

Given a vulnerability report, pentest deliverable, red team debrief, scanner
export, bug bounty submission (web2 or web3/on-chain), CVE/vendor advisory, or
a folder of findings, it runs the pipeline a company security team runs:

- intake and evidence inventory (report hashed, preserved, treated as untrusted data)
- scope and authorization check against the rules of engagement or program policy
- claim decomposition into a ledger with proof states and artifact pointers
- active reproduction up to the minimum security-relevant delta, with an
  adversarial pass that tries to refute the triager's own verdict
- verdict adjudication (`VERIFIED`, `PARTIAL`, `FALSE POSITIVE`, `BY DESIGN`,
  `DUPLICATE`, `UNCHECKED` novelty, ...)
- severity adjudication (CVSS v4.0 vector + company band + modifiers)
- dedupe against audits, prior reports and advisories
- ownership, SLA, escalation, remediation guidance and verification criteria
- a written triage note with an external/customer-safe variant

Web3 findings get their own fingerprint step (chain, address, proxy/upgrade
mechanism, role holders, custody, fork lineage), a public-record check against
audit reports and known issues, and chain-escalation rules: a chain is only as
strong as its weakest `UNPROVEN` link and is never escalated on narrative.

## Install

Drop the file into your skills directory, e.g.:

```bash
mkdir -p ~/.claude/skills/red-team-triage
curl -fsSL https://raw.githubusercontent.com/harpelabs/triage-skill/main/SKILL.md \
  -o ~/.claude/skills/red-team-triage/SKILL.md
```

Or clone this repo and point your harness at `SKILL.md`.

## Use

```
triage this report: report.md
is this finding real? ./burp-export.xml
rate this submission and write the triage note
triage the folder of findings in ~/inbox/
```

## Design principles

- **A report is a set of claims, not a set of facts.** Triage adjudicates them.
- **Wording is evidence.** No scope, identity, count or consequence may be
  described that the best artifact does not show. Hedge words are `UNPROVEN`
  wearing a suit: tag them or delete them.
- **"Cannot reproduce" is not "false positive."** Different verdicts, different
  evidence.
- **The reporter's severity is an input, never the answer.**
- **Adversarial pass before any verdict.** A verdict with no recorded
  counter-attempt is an assertion, not a triage.

## License

MIT - see [LICENSE](LICENSE).
