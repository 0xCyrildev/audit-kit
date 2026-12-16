# Installing the Streatham skill

`skill/streatham/SKILL.md` is canonical and versioned here. Agents read it through
symlinks, so an update to the repo reaches every agent at once.

```sh
cd ~/streatham
ln -sfn "$PWD/skill/streatham" ~/.config/opencode/skills/streatham   # OpenCode
ln -sfn "$PWD/skill/streatham" ~/.qoder/skills/streatham            # Qoder
ln -sfn "$PWD/skill/streatham" ~/.claude/skills/streatham            # Claude Code
cp skill/codex-prompt.md ~/.codex/prompts/streatham.md              # Codex (prompt, not a skill)
```

Do not copy the skill directory into an agent's skills directory: symlink it. The
`hunt` and `blot` skills on the same box use the same mechanism.
