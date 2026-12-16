# Architecture

Streatham is a claim pipeline, not a chat room. Specialists produce structured hypotheses; other
specialists attack them; a triager independently reruns every claimed proof. The orchestrator owns
budgets, passes and ordering. Every state change is an event in one append-only log.

The design goal is that a wrong answer is expensive to produce and easy to audit. A claim cannot
skip a gate by asserting something about itself, and no agent can write the fields that say whether
it was right.

## The pipeline

```
engagement.json + signed scope
        │
   preflight ── scope digest, sandbox availability, roles, verbosity, budgets
        │
   pass 1..N per dispatched analyst ── brief → claims → rotate challenges → rebuttals → triage
        │
   correlation (Intense+) ── compounds only across a declared handoff
        │
   guardrails (Intense+) ── bypass hypotheses per observed control
        │
   chains ── cross-agent questions → chain proposals → end-to-end PoC
        │
   patterns ── recurring classes, anti-patterns, developer signatures, security theater
        │
   report.md + projections + adjustment review
```

`passes_per_phase` is 1 at Standard, 2 at Intense, 3 at Maximum. More passes mean more independent
analysis and more challenge rounds, never more assets.

Preflight writes `preflight.json`, `scope_snapshot.json`, `roles_snapshot.json`,
`verbosity_config.json`, `budget_config.json`, `sandbox_config.json` and `engagement.json` into the
engagement state directory. Those files are the record of what the run was allowed to do.

## The claim store

`claims.jsonl` is append-only. Event types are `create`, `transition`, `evidence`, `patch` and
`flag`. A claim's live state is a projection of that log; `verify()` folds the log again and refuses
anything the gates would not have produced, including forged transitions, unknown edges, corrupt
lines and a triage record whose manifest hash does not match the frozen PoC.

Statuses and legal edges:

| From | To | Gate |
|---|---|---|
| `unverified` | `challenged` | a non-author challenge |
| `unverified` | `rejected` | auto-reject or documented triage rejection |
| `unverified` | `unconfirmed-theoretical` | triager cataloguing (Intense+) |
| `challenged` | `rebutted` | author answers and defeats the challenge |
| `challenged` | `rejected` | author concedes, or triage rejection |
| `rebutted` | `challenged` | a different challenger, next round |
| `rebutted` | `poc-confirmed` | strict triage confirmation |
| `rebutted` | `partially-confirmed` | failed end-to-end chain run (chains only) |
| `partially-confirmed` | `poc-confirmed` | later successful end-to-end triage |
| `partially-confirmed` | `rejected` | later failed triage |
| `rebutted` | `statically-confirmed` | source-proof triage (static track) |
| `rebutted`/`unconfirmed-theoretical` | `rejected` | triage or documented rejection |

`rebutted` means the author survived a challenge, not that the claim is confirmed. Confirmation is a
separate triage transition and requires a `rebutted` claim.

There are two confirmation tracks and they never merge. `poc-confirmed` requires executed sandbox
runs under the three-run rule. `statically-confirmed` exists for engagements where the target may
not be executed (a source-only review, a licence that forbids running it): the record must state
`execution: none`, may not report runs, must list every cited line the triager re-read (each
resolving in the target), and must record the falsification attempt. A static finding is a
demonstrated code defect, not an observed runtime behaviour, and the report lists it in its own
section. A source proof also needs an independent reviewer context when the producing context is
known (a dispatched agent's claims carry the dispatch id, and the same id may not review them),
and a high/critical source proof must name the trust boundary it crosses.

Reserved fields (`id`, `status`, `severity`, `created_at`, triage fields) can never be written by an
agent through `submit` or `patch`. `severity` is assigned only by the triager.

## Gates

- **Scope.** The scope digest covers assets, asset IDs, kinds, modes, hosts, in-scope flags and
  purposes, plus `out_of_scope`, `live_interaction` and `roe`. It intentionally ignores descriptions
  and other prose. A mismatch between the engagement scope and `authorization.scope_sha256` is
  refused. Wildcards, production assets, unlisted assets and duplicate IDs are refused. Passive
  assets cannot execute; `null` sandboxes exist only in dry runs. Recon is exact-host, GET/HEAD,
  http(s), no credentials, no unlisted ports, and only when the RoE says passive recon is allowed.
- **Self-doubt.** A claim without a specific falsifier that engages its own hypothesis is stored as
  `rejected`/`missing_self_doubt` and never shown to another agent.
- **Mandate.** An attack class outside the producing role's mandate is stored as
  `rejected`/`out_of_mandate`.
- **Challenge rotation.** A claim may not be challenged twice by the same specialist. A challenger
  may not be its author or, for chains, the owner of any link. Pairing is deterministic per claim
  and engagement secret but weighted against repeated producer/challenger pairs and repeated use of
  one challenger; the candidate list, weights and winner are logged.
- **Three-run rule.** Confirmation needs two distinct exploit variants, each successful, plus one
  negative control that stays clean, all from clean snapshots. Two variants must differ in steps;
  duplicate steps are refused. A dirty control is a harness false positive, not a finding.
- **Frozen PoC.** The manifest hash is frozen when the PoC is attached. The triager refuses to run a
  manifest that differs from the frozen hash.
- **Container isolation.** Confirmation runs must report container isolation. A process-level
  sandbox may be used for exploration when explicitly allowed, but it cannot confirm a finding.
- **Similar rejections.** A triager confirmation must review the prior rejection log when a
  structurally similar claim was rejected before.

The triager defaults to no. `insufficient` and `unclear` leave the claim unconfirmed; only
`confirmed` moves it to `poc-confirmed`.

## Roles and pairing

`roles/` holds 22 configs: 19 analysts across web2, EVM, Move, Rust, fuzzing, formal methods and
recon, plus `system.correlation`, `system.guardrails` and `triager`. The registry digest is recorded
at preflight, so the same engagement can be replayed against the same role set.

Pairing selection is deterministic given the engagement secret, but weights penalise the previous
challenger for the same producer, repeated use of a challenger, and a challenger from the identical
sub-discipline. The full rotation report is written to the report.

## Budgets

Three measured kinds: wall seconds, API calls, sandbox seconds. The orchestrator measures wall time
around a lease, the runner wrapper counts API calls it actually makes, and the sandbox manager
records execution seconds. `charge(..., source="agent")` is refused; only `orchestrator`, `runner`,
`sandbox` and `system` are accepted. Charges survive a restart because they are appended to
`budget.jsonl`. A denied charge is logged with the requested quantity and the claim that triggered
it.

## Verbosity

Standard / Intense / Maximum change:

| Knob | Standard | Intense | Maximum |
|---|---|---|---|
| passes per phase | 1 | 2 | 3 |
| challenge rounds | 1 | 2 | 3 |
| cross-correlation | off | on | on |
| guardrail bypasses per control | 0 | 3 | 4 |
| theoretical catalogue | off | on | on |
| pattern synthesis | off | on | on |
| combinatorial sweep | off | off | on |

The engine recommends a level from the risk profile; an explicit override is allowed only with a
reason and is recorded as an override. The verbosity object is scanned for scope keys at load time
and is never read by the scope gate. `tests/test_verbosity.py` asserts that every level produces
identical scope decisions.

## Adjustments

After two rejections of the same class for one agent, the ledger raises a signal and blocks the
agent's next pass until a concrete adjustment is logged: trigger, source claim IDs, observed
pattern, and a change that names what the agent will do differently. Generic "try harder" text is
auto-rejected, and a change that expands scope is a policy violation. A change applies from a named
pass; it does not retroactively cover earlier passes. The triager reviews whether each change was
actually applied by later claims. Unapplied changes stay open and are not counted as credibility.

## Chains and compounds

Compounds require two distinct confirmed constituents and a real relation, and stay unverified
until every constituent is confirmed and the compound is rerun. Chains require at least two links
owned by different agents, a logged cross-agent interaction (question, answer, basis) and a
per-link statement of what each contributes. Severity has a ceiling based on link severities and the
boundary crossed; a critical chain needs at least one independently confirmed link and a fund or
trust boundary that supports it. If the end-to-end run fails, the chain becomes
`partially-confirmed` with the reason recorded; it is not reported as a finding.

## Dry runs

`streatham dryrun` consumes a scenario and forces `dry_run: true`, a synthetic authorization and the
`null` sandbox. Scripted outcomes replace only execution: scope, store, rotation, adjustments,
triage, correlation, guardrails, chains, patterns and the report all run for real. Every simulated
run is marked `simulated` and the report carries a SIMULATED banner, so a dry-run confirmation can
never be mistaken for evidence about a real target. A state directory with an existing claim log is
refused; use a fresh `--out`.

## Confirmation plans

`streatham/confirmers.py` carries the corpus's vulnerability-class to confirmation-tool mapping
(commix for CWE-78, sqlmap for CWE-89, nuclei for template/CVE classes) with its success markers,
and classifies a claim by explicit `meta.cwe`, attack class, text, then CVE/template fallback.
Unlike the upstream oracle it never launches a tool: `streatham confirm-plan --claim C-0001`
prints the command a sandboxed rerun would use and states that the binary is not an allowed PoC
binary, so the check must be reproduced as a script step. Confirmation itself remains the
triager's sandboxed three-run decision.

## Dashboard

`streatham/dashboard/` serves the vendored single-page graph viewer plus `/api/graph` (the
engagement graph, re-projected from the store on every request) and `/api/feed` (recent pass-log
lines). The server binds `127.0.0.1` by construction - there is no host option - exposes no write
endpoint, and takes no path parameter. It is a viewer, not a control surface.
`streatham dashboard --engagement <file> [--port N]` runs it.

## CVE intelligence

`streatham/cveintel/` maps service nodes to CVE records with CVSS, CWEs, EPSS and CISA KEV data
and ranks them KEV first, then EPSS, then CVSS. The fetchers are offline-safe: they never raise
and return empty results with a note when the network is unavailable. Nothing queries the network
unless the caller passes `--online`, and nothing is merged into the graph without `--write`.
`streatham cve --graph surface.json [--online] [--min-cvss N] [--write]` runs it over any graph
document with `service` nodes. A CVE match is context, not a finding.

## Static code analysis

`streatham/codegraph/` is a pure, offline analyser pair ported from the corpus: a Python `ast`
analyser that builds a cross-module call graph, detects RCE-class sinks and traces tainted
entry-point parameters to them, and an ingester for an external Rust audit-scan JSON that maps
sink categories to CWE and vuln classes. It emits `source_function`/`sink`/`finding` nodes with
`calls`/`reaches`/`affects` edges. It never executes the target. A sink is a place to look; a
taint path is still only a hypothesis until it is submitted, challenged and triaged.
`streatham codegraph --src DIR [--rust-scan FILE] [--out FILE]` runs it.

## Integrity assessment

`streatham integrity` is the whole-engagement consistency check: the store replay
(`verify()`), every knowledge citation, every evidence ref against the target root, every
frozen PoC manifest against its file, the corpus digest the knowledge plan was built from, the
target manifest's root, and whether `report.md` is stale relative to the store. It is read-only
and exits non-zero on any problem. An empty problem list is not proof of correctness - only that
every cross-reference still resolves.

Preflight also records which confirmation tracks the engagement can reach (`executed` needs an
executable asset with the `poc` purpose and a real sandbox; `static` is always available), and
the report prints them, so a source-only engagement says so before the hunt starts.

## Tool output parsers

`streatham/parsers/` turns ten tools' own output formats (nmap XML, masscan, httpx, subfinder,
ffuf, gobuster, katana, nuclei, trufflehog, whatweb) into `{nodes, edges}` documents with stable
ids. They are pure functions over files: no execution, no network. A parsed node carries
`scope: "unknown"` unless a tool says otherwise - parsing never grants scope - and parsed data is
evidence, never a claim. `streatham parse --tool nmap --file scan.xml` prints the document.

## Engagement graph

`streatham/graph.py` projects the store into `engagement_graph.json`: claim nodes carry status,
severity, attack class and knowledge citations; interaction records become nodes; edges are only
relations the store recorded (chain link and order, compound constituent, raised and supporting
interactions). It is read-only and deterministic, and an edge is a recorded relation, not a
confirmation. `streatham graph --format dot` renders the same projection for a human.

## Dispatch

`streatham/executor.py` turns briefs into independent agent work: it launches one registered
CLI (claude, codex, opencode or qoder) with a prompt naming the brief, the read-only target and
the claim contract. The child runs with its cwd in the engagement state directory (never the
target) and `STR_AGENT=1`, so a nested dispatch refuses. Stdout is kept verbatim, the last JSON
array of claim objects is extracted, and claims are submitted only on request - through the
ordinary store gates. A dispatched claim is not trusted for having been dispatched: it enters
the same challenge and triage pipeline.

## Property-driven campaign

The claim pipeline verifies hypotheses; the campaign decides what to hypothesise about. It is
adapted from fourfold's method (see `knowledge/ATTRIBUTION.md`): a model finds a bug when the code
and the property it violates share a context window, so the property is an artifact written
before auditing, and enumeration is cheap enough to make gaps visible.

`streatham/properties.py` owns the artifacts. `property.md` is one paragraph naming the boundary
the engagement defends; it refuses a file and line, because a property that names one bug cannot
scope the next. `items.jsonl` is an append-only log of four lenses, deduplicated on content and
location:

- `P-####` properties: mechanism-level invariants, one per checklist family or asset boundary;
- `FM-####` failure modes: pattern-level failure classes from the corpus vectors and the claim
  vocabulary;
- `CL-####` code locations: a file or symbol from the surface manifest, with the path required to
  resolve and the symbol required to occur in it;
- `SS-####` spec statements: normative lines quoted verbatim from the target's own documents.

Floors are mechanical: a property or failure mode is 45 words or fewer and names no `path:line`;
a spec quote must appear verbatim in its document. `streatham/enumerate.py` builds each lens from
the corpus, the manifest or the documents; a re-run can only add.

`streatham/coverage.py` is the ledger. A dispatch labels one to three related items A/B/C; the
auditor returns a `readback` array that echoes each label and description and gives a verdict
(`audited`, `deferred`, `skipped`), a note and `file:line` citations. The harness verifies the
description against the labeled text, checks every citation resolves under the target, and only
then appends a coverage record. An auditor cannot tick its own batch, a tick needs a real dispatch,
and verification refuses a tick with no citation. Deferral is a first-class outcome: the item
stays open and is re-batched with narrower scope.

`streatham/campaign.py` repeats the cycle until the lists are covered, the dispatch cap or budget
is reached, or the auditor keeps deferring. `streatham/blindspot.py` then measures the framing
itself: unenumerated source files, unclaimed assets, cold modules, unsupported attack classes,
items deferred twice and ticks without citations. Its proposals are list additions, never silent
scope changes. `streatham/variants.py` sweeps a confirmed construct across the target; the origin
site is included unmarked, so a sweep that cannot find the bug it started from is visibly
uncalibrated.

### Escalation

`streatham/escalate.py` closes the loop between the campaign and the adversarial pipeline. A
coverage batch ends with claims in the store; escalation rotates a challenge-capable role onto
each unverified claim, dispatches it with `task="challenge"`, then dispatches the claim's author
with `task="respond"` against the challenge that was actually filed. Challenge and answer are
separate dispatches because the harness checks both identities: a challenger cannot answer, and
an author cannot challenge its own claim.

A failed challenge leaves the claim unverified; a failed or missing answer leaves the challenge
open. Neither is retried inside one call, because a repeated failure is a fact about the
material. A rebuttal returns the claim to `rebutted` for the triager; a concession rejects it.
Escalation confirms nothing. `--plan` computes the pairing without recording it.

## Knowledge corpus

`knowledge/` is a vendored security corpus: 20 checklists (1,346 items), 131 attack vectors with
verification procedures, methodology references, report/PoC templates, discovery file maps and a
51-tool Kali catalog. It is data, not an authority: nothing in it can promote itself to a finding,
and the tool catalog is never executed by the harness.

`streatham/knowledge.py` parses it without an LLM and hashes every source file into one corpus
digest, recorded at preflight and in the report. Per pass it selects a small slice per role:
checklist families by domain, items scored by term overlap with the role's mandate and by severity,
vectors mapped onto Streatham's controlled attack classes (with a category fallback), capped per
checklist and per vector category so a brief stays broad. Tools are filtered to the role's domain
and to `safe: true` unless intrusive tools are explicitly requested.

A claim may cite the corpus with `checklist_items` and `vectors`. The store refuses unknown ids
when a corpus is loaded, so coverage accounting cannot be built on a typo. The report's knowledge
section counts only the selected plan and distinguishes `finding`, `theoretical`, `tested` (cited
and rejected), `in-progress` and `untested`; `untested` is not a clean result. Provenance, license
and local changes are recorded in `knowledge/ATTRIBUTION.md`.

`streatham/planner.py` is a read-only next-action plan over store state: a missing property
first, then triage of rebutted claims, rebuttals of open challenges, challenges, unanswered chain
interactions, coverage batches and adjustment reviews, in that priority order, plus budget blockers
and per-role exploration hints. It assigns nothing and appends nothing; `streatham next` prints
it.

## Testing

The suite is stdlib `unittest`:

```sh
python3 -m unittest discover -s tests
```

Tests build a real engagement, a real signed scope digest, the real role registry and the real
store. Only the sandbox runner and scripted dry-run outcomes are substituted. The end-to-end test
runs the shipped scenario and asserts that every confirmation has two exploits, one control and
simulated run markers.
