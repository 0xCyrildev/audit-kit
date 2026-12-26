# zkSecurity ZK Skills

> AI-powered security skills for ZK circuits, built by [zkSecurity](https://zksecurity.xyz).
>
> _Inspired by [Pashov Audit Group's skills repo](https://github.com/pashov/skills)._

---

## Supported Runtimes

| Runtime | Status | Behavior |
| --- | --- | --- |
| Codex | Supported | Uses `spawn_agent`-style subagents when available. Delegated audits are the default and run the same 17 audit bundles as Claude, with at most 6 agents running at once. |
| Claude Code / Claude Desktop | Supported | Uses the Claude-style 17-agent audit workflow by default, also capped at 6 running agents. |
| Cursor / VS Code Claude extension | Supported via Claude Code | Uses the Claude Code skills directory. |
| Other skill-compatible runtimes | Best effort | Falls back to local single-agent review when subagents are unavailable. |

Every delegated audit prints an `Agent Progress` table.
Agents beyond the 6 active slots stay `Queued` until a worker slot opens.

---

## Skills

| Skill | Description |
| --- | --- |
| [circom-auditor](skills/circom-auditor/) | Soundness, completeness, privacy, and constraint review of Circom circuits, typically under 30 minutes depending on model and scope. Runtime-neutral: Codex and Claude both use the 17-bundle audit workflow when subagents are available. |

---

## Usage

Audit all in-scope Circom files:

```text
Use $circom-auditor to audit the Circom circuits in this repo.
```

Audit specific files:

```text
Use $circom-auditor to audit circuits/Spend.circom circuits/MerkleRoot.circom.
```

Force local-only mode:

```text
Use $circom-auditor to audit this repo in local mode with no subagents.
```

Also save the final report:

```text
Use $circom-auditor --file-output to audit this repo.
```

With `--file-output`, the report is written under the audited repo:

```text
assets/findings/{project-name}-zksec-circom-audit-report-{timestamp}.md
```

---

## Installation

Clone the repo:

```bash
git clone https://github.com/zksecurity/zk-skills.git ~/zk-skills
```

### Claude Code / Claude Desktop

Install as a personal user skill:

```bash
mkdir -p ~/.claude/skills
ln -sfn ~/zk-skills/skills/circom-auditor ~/.claude/skills/circom-auditor
```

Use an absolute symlink target or a `~`-expanded target. A relative target such
as `skills/circom-auditor` will be resolved relative to `~/.claude/skills/` and
usually creates a broken symlink.

For one-off project-scoped use:

```bash
git clone https://github.com/zksecurity/zk-skills.git
claude --plugin-dir ./zk-skills 'Use $circom-auditor to audit this repo.'
```

### Codex

Install the skill into the skills directory used by your Codex setup. Current
Codex setups commonly use either `~/.agents/skills` or `~/.codex/skills`.

```bash
mkdir -p ~/.agents/skills
ln -sfn ~/zk-skills/skills/circom-auditor ~/.agents/skills/circom-auditor
```

If your Codex install loads skills from `~/.codex/skills`, use:

```bash
mkdir -p ~/.codex/skills
ln -sfn ~/zk-skills/skills/circom-auditor ~/.codex/skills/circom-auditor
```

Restart the Codex session after installing or updating a skill so the skill
metadata is reloaded.

### Cursor / VS Code Claude Extension

Cursor and the VS Code Claude extension generally share Claude Code's
`~/.claude/skills/` directory. Install the Claude Code skill and restart the
editor integration.

---

## Verifying Installation

Check the installed skill has its required entrypoint:

```bash
test -f ~/.claude/skills/circom-auditor/SKILL.md && echo OK || echo MISSING
test -f ~/.agents/skills/circom-auditor/SKILL.md && echo OK || echo MISSING
```

Then start a fresh agent session and ask:

```text
Use $circom-auditor to audit this repo.
```

---

## Updating

Pull the repo and restart the agent runtime:

```bash
git -C ~/zk-skills pull
```

Normal audits do not perform remote version checks. Ask explicitly if you want
the agent to check whether the skill is current.

---

## Contributing · Security · License · Contact

We welcome improvements and fixes. See [CONTRIBUTING.md](CONTRIBUTING.md) for the PR process.

Report vulnerabilities via [Security Policy](SECURITY.md). This project follows the [Contributor Covenant](CODE_OF_CONDUCT.md). [MIT](LICENSE) © zkSecurity.

If you are looking for a security review of your ZK protocol, reach out at [hello@zksecurity.xyz](mailto:hello@zksecurity.xyz). For deep AI scans focused on vulnerability discovery in cryptography code, visit [zkao.io](https://zkao.io).

[![Website](https://img.shields.io/badge/Website-FF5722?logo=googlechrome&logoColor=white)](https://zksecurity.xyz) [![X](https://img.shields.io/badge/X-000000?logo=x&logoColor=white)](https://x.com/zksecurityXYZ)
