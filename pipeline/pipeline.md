# The audit pipeline

The Nexis engagement, generalised. Every stage leaves a file behind, and every gate is
mechanical: a claim only counts when a second role challenged it, the author answered, and
the triager reran the PoC with two distinct exploit variants plus one clean negative control.

## Language matrix

| Stack | Engines | Pashov | Sandbox | PoC |
|---|---|---|---|---|
| Solidity / EVM | rouge-kali-oxjade + pashov-skills + streatham | **yes** | foundry image, pinned solc | `forge test` |
| Move (Sui/Aptos) | rouge-kali-oxjade + streatham | no | sui/aptos CLI | `sui move test` |
| Rust / Solana | rouge-kali-oxjade + streatham | no | rust + cargo-build-sbf | `cargo test`, `anchor test` |
| Go | rouge-kali-oxjade + streatham | no | golang | `go test ./...` |
| Web2 / generic | rouge-kali-oxjade + streatham | no | python3 / node | `pytest`, `node --test` |

`route.py` decides the row; `pashov_bundles.py` enforces the gate by exiting 3 when there are
no Solidity sources. Formal verification (`formal_stage.py`, FVS) is an extra engine on top of
any row: the `auto` track for Rust targets and the `crypto` track wherever a construction or
paper exists - see section 3b.

## 0. Scope and authorization

- Authorized scope comes from the program page only. A hostname or a repo link is not scope.
- Write `engagement.json` (target, assets, signed scope digest), then:

```bash
python3 -m streatham sign-scope --engagement engagements/<name>/engagement.json   # digest to sign
python3 -m streatham preflight --engagement engagements/<name>/engagement.json
```

- Copy the target into `engagements/<name>/target`. Evidence refs in claims are relative to
  that root and their line numbers must resolve.

## 1. Route

```bash
python3 ~/audit-pipeline/bin/route.py engagements/<name>/target
```

Prints the stack, the engines, whether Pashov runs, and which sandbox/PoC command to use.

## 2. Enumerate the property tree

- `property.md`: one paragraph on what must stay true (assets, trust boundaries).
- `items.jsonl`: properties and failure modes, four lenses; add items with
  `python3 -m streatham property add`.
- Read the code with the stack's methodology (`~/PREDATOR.md` for web2,
  `~/WEB3SHELL.md` + `~/PREDATOR.md` for Web3).

## 3. Source audit

Solidity only:

```bash
python3 ~/audit-pipeline/bin/pashov_bundles.py \
    --source-dir engagements/<name>/target/packages/contracts-bedrock/contracts \
    --out engagements/<name>/pashov
```

- One subagent per `agent-N-prompt.txt`, each fed its `agent-N-bundle.md`.
- Keep FINDING and LEAD blocks; every finding later needs a PoC or a recorded rejection.

Every stack:

- Run the rouge-kali-oxjade methodology over the same sources.
- Record hypotheses that die as rejected, not as silence.

## 3b. Formal verification (FVS)

Formal verification is an extra hunting engine, not a replacement for the source audit. The
vendor tree is `~/audit/fv-skills` (Beneficial-AI-Foundation/formal-verification-skills, FVS
3.0.0, pinned as a local snapshot; `audit status` shows its revision). Stage a target:

```bash
python3 ~/audit-pipeline/bin/audit.py formal --target engagements/<name>/target \
    --out engagements/<name>/formal
```

The stage never runs proofs. It scans the target and writes:

- `formal-plan.json` - the tracks it found eligible and why
- `scope.md` - the owner agreement template (revision, crates, properties, out of scope)
- `commands.md` - the ordered FVS slash commands and their preconditions

Two tracks are selected:

| Track | When | FVS commands |
|---|---|---|
| `auto` (SWVF) | Rust sources / `Cargo.toml` | `fvs:auto-init` → `auto-extract` → `auto-top-specs` → owner merge → `auto-execute` |
| `crypto` | paper-like docs, or sources touching EIP-712/ECDSA/secp256k1/keccak | `fvs:crypto-plan` → `crypto-eval` → `crypto-execute` → `crypto-review` → `crypto-followup` |

Notes:

- Exit code 3 means no formal track is eligible.
- Anchor/Solana crates are a subset of Rust: scope `auto-init` to pure-logic crates and let
  `auto-extract` decide feasibility; never assume extraction succeeds.
- The `crypto` track grounds on a paper via a NotebookLM KB; without a paper it needs a
  written specification of the construction first.
- Formal results feed the same claim pipeline: a proved property violation is evidence, not
  a finding until it is challenged and triaged like any other claim.

## 3c. Differential testing

Same corpus through two implementations that should agree; every disagreement is a lead.

```bash
python3 ~/audit-pipeline/bin/audit.py differential --out <dir> \
    --reference "<cmd>" --candidate "<cmd>" [--corpus inputs.jsonl] [--generate 50]
```

- `'{}'` in a command is replaced by the input file path; otherwise the input goes on stdin.
- The runner diffs exit code and stdout, then greedily minimizes each mismatch.
- Output: `differential-report.json` plus `counterexamples/case-NNN.json`.
- Exit codes: 0 agreement, 1 mismatches, 2 harness error.
- `--target <dir>` also writes a native harness template for the routed stack
  (`native/Differential.t.sol` for Solidity, `native/differential_proptest.rs` for Rust).
- Without both commands it writes a plan only.

## 3d. The toolchain kit

One directory holding the pipeline and every engine, ready for `git init`:

```bash
python3 ~/audit-pipeline/bin/audit.py bundle --out ~/audit-kit            # symlinked engines
python3 ~/audit-pipeline/bin/audit.py bundle --out ~/audit-kit --copy --init-repo
```

`--copy` makes it self-contained (no git history, engagements, captures or caches; safe to
commit). Symlinked engines are gitignored because they cannot be committed portably. The kit
ships a README, Makefile (`status/plan/formal/differential/package`), `toolchain.json` and an
`engagements/` placeholder.

## 4. Claims

- One claim per root cause, with the evidence and a concrete `self_doubt`.
- Use `templates/claim.template.json`; `produced_by` must be a configured role whose
  `attack_classes` cover the finding.
- Attach the PoC manifest at submission (`--manifest`): its hash is frozen before challenge.

```bash
python3 -m streatham submit --engagement engagements/<name>/engagement.json \
    --role <role> --file claims/<name>.claim.json --manifest manifests/<name>.manifest.json
```

## 5. Adversarial round

```bash
python3 -m streatham challenge --engagement ... --claim C-000X \
    --challenger <other-role> --attack-type not_reachable \
    --argument "..." --basis "..."
python3 -m streatham respond --engagement ... --challenge CH-000X \
    --responder <author-role> --outcome rebut --argument "..."
```

- Concede when the challenger is right: a recorded rejection is a deliverable.
- Do not self-challenge, do not let the author triage their own claim.

## 6. PoC sandbox

- Build the stack image from `sandboxes/<stack>/` with the target precompiled into it.
- Write the PoC with two distinct exploit variants and one negative control; the control
  must expect `no_observable`.
- Before submitting, run every variant through Streatham's own `SandboxManager` with the
  engagement config; a manifest that only works on the host is not a PoC.
- Keep the marker unique to the exploit stdout: the triager scans stdout, stderr and
  workspace files up to 1 MB (manifest input files are ignored).

## 7. Triage

```bash
python3 -m streatham triage --engagement ... --claim C-000X \
    --spec triage_specs/<name>.spec.json \
    --manifest manifests/triage/<name>.C-000X.manifest.json
```

- The triage spec needs severity, justification, root cause, fix, trigger preconditions,
  exploit path (>=2 steps) and impact (`summary` for high/critical).
- The manifest passed to the triager must be the frozen one with the real `claim_id`;
  the hash covers `claim_id`, `asset_id`, `files`, `setup` and `variants`.

## 8. Report and package

```bash
python3 -m streatham report --engagement engagements/<name>/engagement.json
python3 ~/audit-pipeline/bin/package_engagement.py \
    --engagement ~/streatham/engagements/<name> --out ~/<name>-report-and-pocs.zip
```

## 9. Submission

- Consolidate by root cause: six confirmed variants can be four reports.
- One write-up per root cause from `templates/submission.template.md`, with a reproduction
  section (the `repro/` harness in the package), an exclusion self-check and the honest
  severity with its rationale.
- Send through the program's channel under its disclosure policy.

## Lessons that cost time

- The manifest hash includes `claim_id`: regenerate the triage copy per claim and verify it
  against the frozen flag before triaging.
- A cold Solidity compile can blow the 120 s sandbox timeout: precompile the base in the image.
- Granting yourself a role in a PoC can invent a precondition the deployment does not have;
  check the deploy script's role wiring before filing (this is how C-0005 was caught).
- The same root cause can wear several faces (withdraw vs metadata permissions); only
  consolidation by cause keeps the report honest.
