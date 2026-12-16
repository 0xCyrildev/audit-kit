# Agentic Whiteboard Platform — Shared Build Contract

This is the single source of truth every component builds against. The platform
turns a Kali box into a graph-driven agentic pentest device:

```
RECON TOOLS ──► ENGAGEMENT GRAPH (the whiteboard) ──► DASHBOARD (localhost, you watch)
                        ▲                                   │
                        └──── ORCHESTRATOR picks next tool ◄─┘
                                      │
                            RCE VERIFY confirms real bugs with Kali tools
```

**Hard rules for every component**
- Python 3, **standard library only** — no pip/third-party deps (so it runs on any
  Kali box with zero install). The dashboard *client* HTML may load cytoscape.js
  from a CDN; the *server* is stdlib only.
- Everything must run in **dry-run against `examples/sample-graph.json` with no
  external tools installed**.
- Persist state under `~/rouge-kali-state/<target>/` (never `/tmp`). For dev/demo,
  read/write `agentic-platform/examples/sample-graph.json`.
- Scope is a hard boundary: components never act on nodes with `scope: "out"`.

---

## 1. Engagement Graph JSON schema (`core/`)

A graph file is one JSON object:

```json
{
  "target": "example.com",
  "created": "2026-11-16T00:00:00Z",
  "updated": "2026-11-16T00:00:00Z",
  "nodes": [ /* Node */ ],
  "edges": [ /* Edge */ ]
}
```

**Node**
```json
{
  "id": "service:10.0.0.5:443",   // unique, format "<type>:<identifier>"
  "type": "service",               // see NODE_TYPES
  "label": "https / nginx 1.18.0", // human label for the dashboard
  "scope": "in",                   // "in" | "out" | "unknown"
  "props": { "port": 443, "product": "nginx", "version": "1.18.0" },
  "first_seen": "2026-11-16T00:00:00Z",
  "source_tool": "nmap"            // which tool produced it ("seed"/"manual" allowed)
}
```

**Edge**
```json
{ "source": "service:10.0.0.5:443", "target": "host:10.0.0.5", "rel": "runs-on" }
```

**NODE_TYPES**: `host, domain, subdomain, service, port, endpoint, parameter,
user, credential, hash, token, finding, cve, source_function`

**EDGE_RELS**: `runs-on, hosts, reachable-unauth, works-on, pivots-to, chains-to,
derived-from, affects, exposes`

**Finding node** `props` must include:
`severity` (`info|low|medium|high|critical`), `status`
(`confirmed|unconfirmed|theoretical|rejected`), `cwe` (string, optional),
`evidence` (string, optional). Only `status:"confirmed"` findings carry trusted
severity; the dashboard highlights them red. `theoretical` = greyed.

### core API (`core/graph.py` — class `Graph`)
- `Graph.load(path) -> Graph` / `g.save(path)`
- `g.upsert_node(node_dict)` — dedupe by `id`; merge `props`, keep earliest `first_seen`
- `g.add_edge(source_id, target_id, rel)` — no duplicate edges
- `g.merge(parsed)` — take `{"nodes":[...], "edges":[...]}` and upsert all
- `g.nodes_by_type(t)`, `g.neighbors(id)`, `g.in_scope()` (nodes with scope != "out")
- `g.to_dict()` — refresh `updated` timestamp
`core/schema.py` exposes the constants above + `make_id(type, *parts)`.

---

## 2. Tool Registry (`tools/registry.json` + `tools/parsers/`)

`registry.json`:
```json
{ "tools": [
  { "name": "nmap", "category": "recon", "binary": "nmap",
    "invocation": "nmap -sV -oX {outfile} {target}",
    "output_format": "xml", "parser": "nmap",
    "produces": ["host","service"], "consumes": ["host"], "safe": true }
] }
```
`category` ∈ `recon, web, vuln, exploit, password, post`.
`parser` is the module name in `tools/parsers/` (or `null`). `safe:true` = passive/
read-only; `safe:false` = intrusive (orchestrator requires `--authorized`).

**Parser interface** — every `tools/parsers/<name>.py` exposes:
```python
def parse(path: str) -> dict:   # returns {"nodes": [...], "edges": [...]}
```
Nodes/edges must conform to §1 and set `source_tool` to the tool name.
Required parsers: `nmap` (XML), `httpx` (json lines), `nuclei` (jsonl →
finding nodes, map template severity), `ffuf` (-of json → endpoint nodes).

`tools/enumerate_tools.py` — `shutil.which` every registry tool (+ optional
`dpkg -l` scan), print which are installed/missing grouped by category, and write
an inventory JSON.

---

## 3. Dashboard (`dashboard/`) — localhost, bind 127.0.0.1 only

`dashboard/server.py` (stdlib `http.server`):
- `GET /` → `static/index.html`
- `GET /api/graph` → current graph JSON (path from `--graph` arg / env, default sample)
- `GET /api/feed` → recent tool-run log lines (from a log file if present, else [])
- default `127.0.0.1:8787`, configurable; **must not bind 0.0.0.0**

`dashboard/static/index.html` — single page, dark console theme:
- cytoscape.js (CDN) graph; node color by `type`; edge labels = `rel`
- click a node → detail panel (id, type, props)
- confirmed findings = red, theoretical = grey
- live tool-feed pane; poll `/api/graph` every 2s

---

## 4. Orchestrator + RCE verify (`orchestrator/`, `rce/`)

`orchestrator/orchestrate.py` — imports `core` + `tools`:
- read graph + registry → **rule-based planner** proposes next actions:
  - new `host` with no service edge → `nmap`
  - new http(s) `service` → `httpx` then `nuclei`
  - new web `endpoint` surface → `ffuf`
  - new `credential` → emit "spray across in-scope hosts" action
- **dry-run default**: print the planned commands, change nothing
- `--run --authorized`: execute one tool via `subprocess`, write output to the state
  dir, call its parser, `g.merge(...)`, `g.save(...)`
- never plan/act on `scope:"out"` nodes

`rce/verify.py` — turn a suspected finding into a confirmed one with real tools:
- map vuln class → confirmation tool + invocation:
  `command-injection→commix`, `sqli→sqlmap`, `cve/templated→nuclei`
- **dry-run default** (prints what it WOULD run)
- actually runs only with `--authorized` AND the target node `scope:"in"` AND an
  explicit target string — then sets finding `status` to `confirmed` / `unconfirmed`
- heavy safety comments; this is for **authorized testing only**

Both must run in dry-run on the sample graph with no tools installed.

---

## 5. Do NOT
- Do not run `git` (no commit/branch/push) — the lead integrates and pushes.
- Do not edit anything outside your assigned paths.
- Do not add pip dependencies.
- Do not touch the existing `kali-pentest/`, `auditor-skill/`, `contract-probe/` dirs.
