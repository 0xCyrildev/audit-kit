# Report format

Write both files in the package root.

## pocsmith-report.md

```markdown
# pocsmith report: <package name>

Commit / source: <git rev or "local copy">
Toolchain: scarb <ver>, snforge <ver>
Final run: `snforge test poc_` -> <paste the "Tests: N passed, M failed" line>

## Confirmed

### [C-1] <title> (Critical | High | Medium | Low)

- Where: `src/file.cairo:LINE` `function_name`
- Attacker: <who, with what starting resources>
- Impact: <what the test proves, with numbers from the assert>
- Reproduce: `snforge test poc_<id>`
- PoC: `tests/pocsmith/poc_<id>.cairo`
- Assumptions: <out-of-scope mocks, or "none">
- Fix: <the smallest change that makes the PoC fail>

## Refuted

| ID | Claim | Guard that stops it |
|----|-------|---------------------|
| H4 | anyone can upgrade | `assert_owner` at `src/vault.cairo:88` |

## Unproven

| ID | Claim | What is missing |
|----|-------|-----------------|
| H7 | L1 contract decodes payload in a different order | L1 contract not in scope |
```

Severity: Critical = direct theft or permanent loss of user funds, or full takeover. High = theft or loss under realistic conditions, or protocol insolvency. Medium = funds stuck, griefing with cost to users, broken core function. Low = everything else with a concrete effect.

## pocsmith-report.json

```json
{
  "package": "app",
  "toolchain": {"scarb": "2.22.0", "snforge": "0.64.1"},
  "final_run": "Tests: 3 passed, 0 failed",
  "findings": [
    {
      "id": "C-1",
      "hypothesis_id": "H2",
      "status": "confirmed",
      "severity": "Critical",
      "title": "L1 handler accepts deposits from any L1 sender",
      "location": "src/lib.cairo:62",
      "function": "handle_deposit",
      "poc": "tests/pocsmith/poc_h2.cairo",
      "command": "snforge test poc_h2"
    },
    {
      "id": "H4",
      "status": "refuted",
      "title": "anyone can upgrade",
      "reason": "assert_owner at src/vault.cairo:88"
    },
    {
      "id": "H7",
      "status": "unproven",
      "title": "payload order mismatch with L1",
      "reason": "L1 contract not in scope"
    }
  ]
}
```

`status` is one of `confirmed`, `refuted`, `unproven`. Only `confirmed` entries carry `severity`, `poc` and `command`.
