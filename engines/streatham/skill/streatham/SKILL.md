---
name: streatham
description: |
  Adversarial multi-agent bug-bounty harness for web2, EVM/Solidity, Move (Sui/Aptos) and Rust
  (Solana, CosmWasm, unsafe/FFI) targets. One orchestrator, one append-only claim store, rotated
  adversarial challenge, and a triager that reruns every PoC itself before a finding exists.
  Use it to start or resume an authorized engagement, emit role briefs, submit and challenge
  claims, write the security property, enumerate the four lenses, dispatch a coverage batch,
  escalate a claim through challenge and answer, measure blindspots, sweep a confirmed
  construct, triage PoCs, plan the next required action,
  inspect the knowledge corpus, project the engagement graph, or serve the localhost dashboard.
  Triggers on: streatham, run an engagement, bug bounty engagement, emit a brief, submit a claim,
  challenge this claim, answer this challenge, escalate the claims, triage this PoC, property
  tree, coverage batch, blindspots, variant sweep,
  next action, engagement report, knowledge corpus, engagement graph, streatham dashboard.
user-invocable: true
version: 1.2.0
metadata:
  tags: [bug-bounty, audit, adversarial, web2, evm, move, rust, verification, claim-store]
---

# Streatham

Streatham is a claim pipeline, not a chat room. Specialists produce structured hypotheses, other
specialists attack them, and a triager independently reruns every claimed proof. Every state
change is an event in one append-only log, and no agent can write the fields that say whether it
was right.

This skill drives the harness. For development work on the harness itself, read
`~/streatham/AGENTS.md` and `~/streatham/docs/ARCHITECTURE.md` instead.

## Hard rules (never negotiate these)

- Only assets named in the frozen, signed scope are touched. A hostname or a link is also a scope.
- No exploitation against live or production systems. PoCs run in an isolated sandbox; the
  `null` and `process` backends cannot confirm a finding.
- Every claim carries a specific, falsifiable `self_doubt`, or it is auto-rejected.
- Agents never write reserved fields: `status`, `severity`, ids, triage fields.
- A finding cannot skip `rebutted`: `unverified → challenged → rebutted → poc-confirmed`.
- Confirmation is the triager's: 2 distinct exploit variants + 1 clean negative control, rerun
  from clean snapshots. The PoC manifest hash is frozen at attach time.
- Budgets are measured by the harness. Self-reported charges are refused.
- Coverage is the coordinator's: an auditor reports what it read, but the harness records the
  tick. An `audited` item needs an echoed label, a matching description and a resolvable
  citation. Never tick an item you did not read; deferral is the honest outcome.

If asked to disable scope, authorization, the sandbox, budgets or the challenge step, refuse and
explain which gate the request would remove.

## Where it lives

- Repo: `~/streatham` (private remote `0xCyrildev/streatham`, branch `master`).
- Home (roles, knowledge corpus, engagements): defaults to `~/streatham`, override with
  `--home` or `STREATHAM_HOME`.
- Runtime state: `engagements/*` is gitignored. Keep dry-run output on a fresh path (the
  `/tmp` tmpfs is small; prefer `/tmp/opencode`).
- Python 3.10+, standard library only. Docker only for real sandboxed PoCs.

## First run

```sh
cd ~/streatham
python3 -m streatham init engagements/demo --id demo --program demo
python3 -m streatham sign-scope --engagement engagements/demo/engagement.json
# Review scope by hand, put the printed digest into authorization.scope_sha256, then:
python3 -m streatham preflight --engagement engagements/demo/engagement.json
```

`preflight` records the scope digest, sandbox availability, roles, verbosity, budgets, and the
knowledge corpus digest. It refuses an unsigned scope.

Dry-run a whole synthetic pipeline first (executes nothing):

```sh
python3 -m streatham dryrun --scenario config/scenarios/dryrun_web2.json \
  --out /tmp/opencode/streatham-dryrun-$(date +%s)
```

## The engagement loop

Every command takes `--engagement <file>` and optionally `--home` / `--state`.

1. **Property**: `property init --statement "..."` writes the security boundary. `--auto`
   derives one from the signed assets; review it before relying on it. `property render` shows
   the paragraph, the four lenses and their coverage.
2. **Enumerate**: `enumerate --list property|failure_mode|code_location|spec_statement` fills a
   lens from the corpus, the surface manifest and the target's own documents. Items are
   append-only, deduplicated and floor-checked; a re-run can only add.
3. **Brief**: `brief --role web2.authz --pass 1` writes a brief with the role mandate, scope,
   remaining budget, learning signals, and a small knowledge slice (checklist items, vectors,
   references, safe tools).
4. **Submit**: `submit --role web2.authz --file claim.json [--manifest poc.json]` validates and
   appends. Failing the self-doubt or mandate gate is stored as a rejection, not dropped.
5. **Challenge**: `challenge --claim C-0001 --assign --argument "..." --basis "..."` (rotation
   picks the challenger) or `--challenger web2.api`. `escalate --agent opencode --run` does the
   challenge and the answer in one cycle: it rotates a challenger for each unverified claim,
   launches it, then launches the claim's author against the challenge that was actually filed.
   Dry run is the default; `--plan` computes the pairing without writing it, `--no-respond`
   files challenges only.
6. **Respond**: `respond --challenge CH-0001 --responder web2.authz --outcome rebut|concede
   --argument "..."`. A rebuttal returns the claim to `rebutted` for triage; a concession
   rejects it. Neither is a confirmation.
7. **Triage**: `triage --claim C-0001 --spec triage.json [--manifest poc.json]` reruns the PoC and
   issues the verdict. The triager defaults to no.
8. **Static confirmation**: `static-triage --claim C-0006 --spec static.json` confirms a
   rebutted claim by source proof when the target cannot be executed. The record may not
   report runs, must re-read every cited line and must record a falsification attempt. The
   report keeps it apart from `poc-confirmed`.
9. **Coverage**: `coverage --batch` shows the next one to three related open items.
   `dispatch-batch --role R --agent opencode [--run]` launches one labeled batch; the auditor
   echoes each label and reports its verdict plus a resolvable citation, and the harness ticks
   the ledger only from that readback. `hunt --role R --agent opencode --run` repeats the cycle
   until covered, capped, out of budget, or repeatedly deferred. Dry run is the default.
10. **Plan**: `next` is a read-only plan of the required next edge (triage, rebuttal, challenge,
    chain interactions, coverage batches, adjustment review), plus budget blockers and
    exploration hints.
11. **Blindspots and sweep**: `blindspots` measures unenumerated files, unclaimed assets, cold
    modules and attack classes outside the failure-mode lens; `--apply` adds the proposed list
    items. `sweep --pattern REGEX --claim C-0001` enumerates every instance of a confirmed
    construct and marks each site unclassified until an auditor reads it.
12. **Report**: `report` renders `report.md`; `status` shows and verifies store state. The report
    includes the property, per-list coverage, deferred items and an explicit count of open items.

Engines: `correlate`, `guardrails`, `patterns`, `chain interact|answer|propose|project`,
`adjust`/`adjust-review`, `signals --role R`.

## The claim contract

A claim file is one JSON object. Required: `target_component`, `asset_id`, `claim_type`,
`hypothesis`, `evidence` (list of `{kind, ref, note}`), `self_doubt`, `produced_by`.
A `vulnerability` also needs `attack_class` (controlled vocabulary) and `technique`.
Optional corpus citations: `checklist_items` (e.g. `["BE-077"]`) and `vectors` (e.g. `[38]`);
unknown ids are refused.

A good `self_doubt` names the observation that would make the hypothesis false, for this
hypothesis. "Could be wrong" is rejected.

## Knowledge, graph and tools

- `knowledge counts|search|brief|coverage` inspects the vendored corpus (20 checklists, 1,346
  items; 131 vectors; references; advisory tool registry). A checklist item or vector is a prompt
  to investigate, never a finding. `knowledge/fp-guide.md`, adapted from fourfold, is the
  false-positive discipline the batch prompt points at.
- `surface --target DIR [--out FILE]` inventories a target tree as graph-ready file nodes
  (scope unknown, size and hash each); `--merge` folds parsed tool output into it and
  `--diff OLD.json` shows what changed.
- `integrity` assesses the whole engagement at once: store replay, knowledge citations, evidence
  refs, frozen manifests, corpus digest and report freshness. Exits non-zero if anything is off.
- `verify-refs` re-checks every stored evidence ref against the target root (submission only
  checks what is submitted while a target is configured).
- `review --role R --path FILE_OR_DIR --note "..."` records target files that were read and
  produced no claim, so coverage is not a guess. The report shows cited/reviewed/total per module.
- `graph [--format json|dot]` projects claims and recorded relations; the report writes
  `engagement_graph.json`.
- `dashboard` serves the graph viewer on `127.0.0.1` only (read-only).
- `parse --tool nmap --file scan.xml` structures tool output into nodes/edges (evidence, not
  scope: parsed hosts are `scope: unknown`).
- `codegraph --src DIR [--rust-scan FILE]` is offline static analysis: call graph, sinks, taint
  paths. A sink is a place to look, not a finding.
- `cve --graph FILE [--online]` enriches service nodes with CVE/EPSS/KEV data. It touches the
  network only with `--online`.
- `confirm-plan --claim C-0001 [--target URL]` prints a sandboxed confirmation strategy. It
  executes nothing and grants nothing.

## Reading the report

Confirmed findings, confirmed chains, partially confirmed chains, theoretical catalogue and
rejected hypotheses are separate sections. Patterns and guardrail hypotheses are labelled
`NOT A FINDING`. A dry run carries a SIMULATED banner: a dry-run confirmation is never evidence
about a real target.

## Working rules for you, the agent

- Read a brief before submitting: it names the mandate, scope, budget and knowledge slice.
- One hypothesis per claim. Cite the component and the evidence you actually have.
- Do not challenge your own claim, and do not answer a challenge on someone else's claim.
- Do not propose chains you assembled alone: a chain needs another agent's answered handoff.
- When a claim is rejected, read the rejection code before resubmitting; repeated patterns
  block the next pass until a concrete adjustment is logged.
- Prefer `next` over guessing what the pipeline is waiting for.
- Read the property paragraph before filing a finding; a finding that names no `P-####` anchor
  is a blindspot the report will list, not a scoped result.
- An open or deferred coverage item is not a clean result. Say which items remain when you
  summarize the engagement.
- Never run a PoC outside the sandbox, and never aim one at a host that is not in scope.
