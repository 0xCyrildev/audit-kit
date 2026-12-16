# Agentic Whiteboard Platform

A graph-driven, agentic pentest workbench for a Kali box. It turns scattered
recon-tool output into one living **engagement graph** (the "whiteboard"), lets a
deterministic operator loop propose the next tool to run, shows you everything on
a local dashboard, and confirms suspected bugs with real tools — all under a hard
**authorized-testing-only, dry-run-by-default** safety model.

> Authorized penetration testing only. Every active capability is gated behind an
> explicit `--authorized` flag, and anything marked `scope: "out"` is never
> touched. See **Safety model** below.

The single source of truth for every component is
[`CONTRACT.md`](./CONTRACT.md). This README explains how the pieces fit and how
to run them.

---

## The whiteboard idea, in plain words

When you test a target you build a mental picture: these hosts, those open
services, this web surface, that credential you recovered, and the handful of
findings that actually matter. Normally that picture lives in your head, a
scratch file, and a dozen tool output folders.

The platform makes that picture an explicit, shared object: a **graph** of nodes
(hosts, services, endpoints, credentials, findings, CVEs…) joined by edges
(`runs-on`, `exposes`, `affects`, `chains-to`…). Every tool reads from it and
writes back into it. Because the picture is now data, software can reason over
it: suggest the next step, draw it on screen, and verify findings — without
losing the human in the loop.

---

## Architecture — three layers

```
   RECON TOOLS ──► ENGAGEMENT GRAPH (the whiteboard) ──► DASHBOARD (localhost)
                           ▲                                   │
                           └──── ORCHESTRATOR picks next tool ◄─┘
                                         │
                               RCE VERIFY confirms real bugs
```

**1. Deterministic core (facts).** No model, no guessing.
   - `core/` — the `Graph` data model: load/save JSON, dedupe nodes by `id`,
     merge props, enforce scope. This is the whiteboard.
   - `tools/registry.json` + `tools/parsers/` — the catalog of Kali tools (how to
     invoke each, whether it is passive/`safe` or intrusive) and the parsers that
     turn raw tool output (nmap XML, httpx/nuclei JSONL, ffuf JSON) into graph
     nodes and edges.

**2. Grounded operator layer (suggestions).** `orchestrator/orchestrate.py`.
   A **rule-based planner** reads the graph and the registry and proposes the next
   actions. It is deliberately deterministic rather than an LLM call, so its
   decisions are auditable and reproducible. It is grounded because every
   proposal points at a real node already on the graph and a real registry
   invocation — it cannot invent a target.

**3. Verification oracle (proof).** `rce/verify.py`.
   A suspected finding is cheap; a *confirmed* one is what you act on. The oracle
   maps a finding's vulnerability class to the right confirmation tool
   (command-injection → commix, SQLi → sqlmap, templated/CVE → nuclei), and only
   with full authorization flips a finding's `status` to `confirmed` /
   `unconfirmed` based on what the tool actually reported.

Around these sits the **dashboard** (`dashboard/`), a localhost-only page that
renders the graph live so you watch the engagement unfold.

---

## How the pieces fit

1. You **enumerate** which tools your Kali box actually has (`tools/`).
2. Recon tools run; their **parsers** merge results into the **graph** (`core/`).
3. The **orchestrator** looks at the graph and says "here's what I'd do next".
   In dry-run it only prints the plan; authorized, it runs one tool, parses the
   output, and merges it straight back into the graph.
4. The **dashboard** polls the graph every couple of seconds so you see new
   nodes, edges and findings appear.
5. When a finding looks real, the **RCE oracle** confirms it with a dedicated
   tool and writes the verdict back onto the finding node.

State is persisted under `~/rouge-kali-state/<target>/` (never `/tmp`). For
development and demos everything reads/writes
[`examples/sample-graph.json`](./examples/sample-graph.json).

---

## How to run each piece

Everything is Python 3, **standard library only** — no pip installs. Run all
commands with the working directory set to `agentic-platform/` so the packages
resolve (`from core.graph import Graph`, `from tools.parsers...`).

```bash
cd agentic-platform
```

### Enumerate available tools

Checks which registry tools are installed on this box and writes an inventory.

```bash
python3 tools/enumerate_tools.py
```

### Start the dashboard

Binds `127.0.0.1:8787` only (never `0.0.0.0`). Then open the URL in a browser.

```bash
python3 dashboard/server.py            # defaults to the sample graph
# then browse to:
#   http://127.0.0.1:8787
```

Node colour is by `type`, edge labels are the relationship, confirmed findings
show red and theoretical ones grey. Click a node for its details.

### Run the orchestrator (dry-run — safe default)

Prints a numbered plan of proposed next actions. Changes nothing, launches
nothing. Works even with no tools installed.

```bash
python3 -m orchestrator.orchestrate
# optionally against another graph:
python3 -m orchestrator.orchestrate --graph /path/to/graph.json
```

To actually execute the first runnable action (authorized testing only):

```bash
python3 -m orchestrator.orchestrate --run --authorized
```

### Autonomous loop

`orchestrator/autoloop.py` runs the full cycle — **plan → execute → parse →
merge → re-plan** — until it converges, instead of one action at a time. It also
pulls in the engines automatically: as new services appear it runs `cveintel`,
and with `--src` it runs the `codegraph` taint pass. So a bug no longer gets
missed just because a step didn't get run by hand. Dry-run by default; passive
steps need `--run`, intrusive steps need `--authorized`; `scope:"out"` is never
touched, and a seen-set stops it looping on the same action.

```bash
python3 -m orchestrator.autoloop                       # dry-run plan preview
python3 -m orchestrator.autoloop --run                 # autonomous, passive only
python3 -m orchestrator.autoloop --run --authorized --src /path/to/code
```

Safe (passive) actions need only `--run`; intrusive actions additionally require
`--authorized` or they are skipped with a notice.

### Run an RCE verification (dry-run — safe default)

Prints the exact confirmation command it *would* run and leaves the finding's
status untouched. The sample graph ships with a confirmed CWE-78 finding
`finding:rce-admin-export` and an unconfirmed CWE-89 finding
`finding:sqli-search`.

```bash
python3 -m rce.verify --finding finding:rce-admin-export
```

To run a confirmation for real (authorized testing only), all three gates must
be satisfied — `--authorized`, the finding in scope, and an explicit target:

```bash
python3 -m rce.verify \
    --finding finding:sqli-search \
    --target "http://shop.example.com/search?q=1" \
    --authorized
```

---

## Code-graph (source → the same whiteboard)

The `codegraph/` layer is the source-code side of the whiteboard — the
Graphify-style piece. It reads code and emits `source_function` / `sink` /
`finding` nodes into the *same* engagement graph, so target recon and source
review share one picture.

- **Python** (`codegraph/python_analyzer.py`, stdlib `ast`): builds a real call
  graph (`calls` edges), locates RCE-class sinks (`os.system`, `subprocess(...
  shell=True)`, `eval`/`exec`, `pickle.loads`, `yaml.load`, …), and runs a taint
  heuristic — when an entry function's parameter flows (directly or across
  `calls` edges) into a sink, it emits a `high` / `unconfirmed` finding with the
  right CWE/vuln-class. Conservative: constant-argument sinks are not flagged.
- **Rust/Solana** (`codegraph/rust_ingest.py`): ingests the existing
  `auditor/tools/auditor-tools` `audit-scan` JSON (no Rust build needed) —
  instructions become `source_function` nodes; arithmetic/panic/unsafe/CPI sites
  become `sink` nodes with `reaches` edges.

The vuln-classes line up with the RCE oracle, so a code-graph finding
(`unconfirmed`) can be handed straight to `rce/verify.py` for confirmation.

```bash
# analyze a source tree, print a summary (dry-run — does not touch the graph)
python3 -m codegraph.build --src /path/to/code

# ingest a Solana audit-scan JSON, and merge results into a live graph
python3 -m codegraph.build --rust-scan scan.json --graph ~/rouge-kali-state/<target>/graph.json --write
```

A tainted parameter reaching `os.system` two calls deep surfaces as:
`[unconfirmed] command-injection CWE-78  app.py:5`.

---

## CVE intelligence (live feed)

The `cveintel/` layer pulls **real vulnerability data at runtime** (nothing is
hardcoded) and pins it onto the same whiteboard: every in-scope `service` node
with a `props.product` (+ `version`) gets matching `cve` nodes linked by
`cve --affects--> service` edges.

- **NVD** (CVE API 2.0) — CVE records, CVSS score/severity, CWE, references
- **FIRST EPSS** — probability the CVE is exploited in the wild (+ percentile)
- **CISA KEV** — the known-exploited catalog; sets `props.kev`
- **OSV.dev** — package/ecosystem lookups (`sources.osv_query`, for dependency data)

Each CVE node carries `cvss`, `severity`, `epss`, `epss_percentile`, `kev`,
`published`, `cwe`, a trimmed `description`, and `priority` — `urgent` when it
is in KEV or EPSS ≥ 0.5, else `normal`. Matching is conservative: a CVE is only
attached when the product name really appears in its vulnerable-CPE list or
description, and `props.product_match` records why, so false matches are
auditable. These are banner-based *candidates*, not confirmed findings.

```bash
# dry-run on the sample graph — prints a ranked summary, writes nothing
python3 -m cveintel.build

# merge CVE nodes/edges into a live graph, only CVSS >= 7
python3 -m cveintel.build --graph ~/rouge-kali-state/<target>/graph.json --min-cvss 7 --write

# tests (never touch the network)
python3 -m unittest cveintel.test_cveintel
```

Set `NVD_API_KEY` (or pass `--api-key`) for NVD's higher rate limit; without a
key calls are throttled ~6s apart. Everything is **offline-safe**: 15s
timeouts, every fetch wrapped, and with no network the run exits cleanly with
`0 CVEs (no network / sources unreachable)`.

---

## Safety / scope / the `--authorized` model

This platform drives offensive tools. Its guardrails are structural, not
cosmetic:

- **Authorized testing only.** Use it exclusively against systems you have
  explicit, written permission to test.
- **Dry-run by default.** With no flags, the orchestrator and the RCE oracle only
  *print* what they would do. They touch no network and change no state.
- **Scope is a hard boundary.** Any node with `scope: "out"` is never planned,
  never acted on, and never confirmed. The orchestrator only iterates
  `graph.in_scope()`; the oracle refuses a finding whose scope is not `"in"`.
- **Intrusive actions are gated.** Registry tools carry a `safe` flag. Passive
  tools (`safe: true`) may run with `--run`; intrusive tools (`safe: false`)
  additionally require `--authorized`, or they are skipped.
- **The oracle has three independent gates.** It executes a confirmation tool
  only when `--authorized` is set *and* the finding is in scope *and* an explicit
  target string is supplied. Miss any one and it stays in dry-run with the
  finding's status unchanged.
- **Conservative verdicts.** A finding is marked `confirmed` only when the tool
  exits cleanly *and* its output contains a success marker; anything ambiguous
  stays `unconfirmed`.

See [`CONTRACT.md`](./CONTRACT.md) §1–§4 for the full schema, registry format and
component responsibilities.

---

## Roadmap

- **Deeper code-graph.** Python (incl. **cross-module / inter-file taint**) and
  Rust ship; next is more languages and tying `cve` nodes to concrete call paths.
- **More parsers.** nmap/httpx/nuclei/ffuf plus **subfinder, masscan, whatweb,
  gobuster, katana, trufflehog** ship; broaden further (dalfox, netexec,
  bloodhound, …) so still more tool output flows into the graph automatically.
- **Autonomous loop ships** (`orchestrator/autoloop.py`). Next: richer policy
  around `--authorized` — per-tool/per-scope authorization, rate limits, approval
  prompts and an audit log, so higher-autonomy loops stay safe and reviewable.
- **Chaining.** Use `chains-to` / `pivots-to` edges to let the planner reason
  about multi-step attack paths rather than single next actions.
