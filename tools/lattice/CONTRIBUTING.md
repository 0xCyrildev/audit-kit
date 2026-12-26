# Contributing to zkSecurity ZK Skills

## Pull Request Process

1. Fork the repo and create a branch from `main`.
2. Make your changes — attack vectors, agent prompts, report formatting, or documentation.
3. Ensure your branch is up to date with `main` before opening a PR.
4. Do not edit `VERSION` — it is bumped automatically on merge via CI.
5. Fill in the PR template. A maintainer will review within 5 business days.

### PR checklist

- [ ] No API keys, tokens, or sensitive data
- [ ] No fabricated examples — outputs and attack vectors must reference real audit findings or zkbugs entries
- [ ] Skill works with Claude Code CLI, VS Code, and Cursor

## What to Contribute

- **Attack vectors** — add new vectors to `skills/circom-auditor/references/attack-vectors/attack-vectors.md` following the existing `**D:**` / `**FP:**` / `**Source:**` format. Every vector must cite at least one real bug ID from the [zkbugs dataset](https://github.com/zksecurity/zkbugs) or a published audit report — no fabricated examples.
- **Agent prompts** — improve triage accuracy, reduce false positives, tighten output format. Keep each agent's responsibility tight; the orchestrator depends on non-overlapping coverage.
- **Report formatting** — improve the output structure or fix template issues in `skills/circom-auditor/references/report-formatting.md`.
- **Bug fixes** — if the skill produces incorrect output, open an issue or PR with a fix.
- **Evals benchmarks** — add new ground-truth benchmarks under `skills/circom-auditor/evals/benchmarks/`. Prefer minimal-reproducer subdirs of the [zkbugs dataset](https://github.com/zksecurity/zkbugs) for fast cloning and reproducible runs.

## Reporting Bugs

Use the [Bug Report](.github/ISSUE_TEMPLATE/bug_report.md) issue template and include:

- Which skill is affected and how you invoked it.
- The Claude model used (e.g., claude-opus-4-7).
- The input you gave and the output you got.
- What you expected instead.
