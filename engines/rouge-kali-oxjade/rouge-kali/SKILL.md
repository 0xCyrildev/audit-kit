---
name: rouge-kali
description: |
  Autonomous vulnerability discovery, threat emulation, and smart contract auditing via Kali Linux.
  Three independent analytical tracks — Web/App Security (infrastructure CVE, supply chain, zero-day),
  Smart Contract Auditor (x-ray pre-audit, 12-agent parallel audit, fuzzing harness generation),
  and Solana Rust Auditor (structure probe, checklist engine, adversarial audit, dynamic proof).
  Configurable verbosity controls analytical depth: Standard (surface), Intense (cross-correlated),
  Maximum (guardrail-breaking critical thinking with full exploit synthesis),
  Probe (whole-structure enumeration with complete accessibility and bypass matrices).
  Includes a built-in agentic platform: a persistent engagement graph (the "whiteboard"),
  a localhost dashboard, a scope-gated orchestrator, a code-graph layer, and a
  Kali-tool-backed RCE verification oracle — the auditor engine and structure probe
  are built in. One skill, one graph.
user-invocable: true
version: 3.0.0
license: MIT
metadata.hermes.tags: [penetration-testing, kali-linux, offensive-security, vulnerability-assessment, smart-contract-audit, web3-security, blockchain-security, solana-security, rust-audit]
---

# Rogue Kali — Autonomous Vulnerability Discovery & Threat Emulation

## Architecture Overview

Three independent analytical tracks, each with configurable verbosity:

```
Target detected
  ├── Web/App (URL, IP, domain, API, mobile binary, git repo)
  │   └── Track A: A1 Stack Fingerprint → A2 Known-CVE → A3 Supply Chain → A4 Zero-Day → A5 Report
  │
  ├── Smart Contract (Solidity, Foundry, EVM bytecode)
  │   └── Track B: B1 x-Ray Pre-Audit → B2 12-Agent Audit → B3 Fuzzing Harness → B4 Report
  │
  ├── Solana Rust (Anchor, native solana_program, Pinocchio)
  │   └── Track C: C1 Structure Probe → C2 Checklist Engine → C3 12-Agent Audit
  │               → C4 Dynamic Proof → C5 Economic & Ops → C6 Triage & Report
  │
  └── Mixed (dApp with frontend + contracts)
      ├── Track A (web/app) ──┐
      └── Track B (contracts) ─┼── Independent reports
```

## Built-In Agentic Platform (`platform/`)

Everything runs on one shared object — the **engagement graph**, the operator's
whiteboard. Recon tools write into it, the orchestrator reads it to pick the next
tool, the dashboard renders it live, and the code-graph layer adds the source
side. This is what makes the skill model-independent: the knowledge lives in the
graph, not in any one model's context, so any agent can pick up the board and
continue where the last left off.

| Component | Path | Role |
|---|---|---|
| Engagement graph (whiteboard) | `platform/core/` | Hosts, services, creds, findings, code — nodes + edges |
| Tool registry + parsers | `platform/tools/` | Enumerate installed Kali tools; nmap/httpx/nuclei/ffuf → graph |
| Tool-smith (Rust) | `platform/toolsmith/` | Scans the box; generates a skill doc + registry entry per installed tool (incl. headless wiring for Ghidra/Burp/RE tools) |
| Localhost dashboard | `platform/dashboard/` | `http://127.0.0.1:8787` live view of the whiteboard |
| Orchestrator | `platform/orchestrator/` | Scope-gated rule-based "next tool" planner (dry-run default) |
| Code-graph | `platform/codegraph/` | Source → call graph + taint → RCE-sink findings (the Graphify-style layer) |
| CVE intelligence (live) | `platform/cveintel/` | Pulls real CVEs from NVD + CISA KEV + EPSS + OSV at runtime; maps them onto the target's detected services |
| RCE verification oracle | `platform/rce/` | Maps a suspected bug to a confirming Kali tool; gated behind `--authorized` |
| Auditor engine | `auditor/` | 1,346-item checklist + 131-vector static audit (Track B/C depth) |
| Structure probe | `contract-probe/` | Read-only contract structure mapping feeding the audit tracks |

Safety: dry-run by default, `scope:"out"` nodes are never touched, and every
intrusive action requires an explicit `--authorized` flag. Build/run details and
the shared schema are in `platform/README.md` and `platform/CONTRACT.md`.

**CVE currency:** `platform/cveintel/` is the authoritative, always-current CVE
source — it queries NVD/KEV/EPSS/OSV live (offline-safe; set `NVD_API_KEY` for
higher rate limits). A curated, cited **2026 technique snapshot** (agentic-AI
RCE, the Linux page-cache LPE primitive, AI-speed weaponization, dev-tooling
attack surface) is in `references/threat-intel/2026-cve-techniques.md` — a dated
reference, not a substitute for the live feed; verify any ID against NVD.

---

## Verbosity Engine — Analytical Depth Control

| Verbosity | Analytical Depth | Cross-Correlation | Pattern Extraction | Guardrail Breaking | Exploit Synthesis |
|---|---|---|---|---|---|
| **Standard** | Per-phase nominal analysis | Within-phase only | Known patterns only | Surface-level identification | Direct matches only |
| **Intense** | Multi-pass iterative analysis | Cross-phase correlation | Latent pattern inference | Bypass hypothesis generation | Compound exploit chains |
| **Maximum** | Exhaustive combinatorial search | Full-system graph traversal | Emergent pattern discovery | All-paths guardrail elimination | Weaponized exploit synthesis |
| **Probe** | Exhaustive structural enumeration | Full-surface accessibility matrix | Complete inventory of all patterns | Total guardrail matrix, every bypass enumerated | Exploit synthesis for every accessible surface |

### Standard Mode — Baseline Analysis

```
For each phase:
  1. Execute primary scan tool → collect findings
  2. Apply deterministic signature matching
  3. Deduplicate exact matches
  4. Report surface findings

Limits:
  - No cross-phase correlation
  - No inference beyond tool output
  - No pattern generation
  - Findings are direct tool output + known CVE matching
```

### Intense Mode — Deep Analytical Sweep

```
For each phase:
  1. Execute primary scan tool → collect findings [PASS 1]
  2. Expand scan scope: more wordlists, deeper recursion, higher intensities [PASS 2]
  3. Cross-reference each finding against all other phase outputs
  4. Infer latent patterns:
     - Two MEDIUM findings in adjacent components → compound HIGH
     - Missing version + known EOL → assume vulnerable
     - Partial fingerprint + feature detection → version inference
  5. Generate bypass hypotheses for every guardrail found
  6. For each hypothesis, generate a test blueprint
  7. Feed ALL phase outputs into a cross-correlation pass
```

### Maximum Mode — Full Critical Thinking / Guardrail Elimination

```
For each phase:
  1. Execute standard scan tools [PASS 1]
  2. Execute aggressive scan tools (higher risk profiling, deeper introspection) [PASS 2]
  3. Execute speculative probes (assume vulnerable, attempt confirmation) [PASS 3]
  4. Build a full attack graph:
     - Every input vector as a node
     - Every trust boundary as a gate
     - Every component as a state machine
     - Every data flow as an edge
  5. Enumerate ALL possible paths through the graph — not just expected flows
  6. For each path, generate exploitation sequences, guardrail bypasses,
     state corruption paths, and side-channel extractions
  7. Pattern synthesis: recurring vuln classes, architectural anti-patterns,
     developer behavioral signatures
  8. Exploit synthesis for every confirmed, probable, and speculative vuln
     [MARK ALL PROBABLE AND SPECULATIVE AS UNCONFIRMED]
  9. No finding is too low-severity to chain — every INFO+ feeds the graph
```

### Deterministic Tool Battery (Mandatory at Maximum)

Maximum is **fail-closed on tool coverage**, not opportunistic. Each phase carries a MUST-RUN battery: if a listed tool is applicable to the target and was not attempted, the phase is INCOMPLETE — record the gap in state, then attempt the tool or document why it is inapplicable (target has no such surface / tool unavailable → note the substitution used).

```
Rules:
 1. Every phase at Maximum executes its MUST-RUN list (from the playbook
    or the General Web Battery below) — PASS 1 standard, PASS 2 aggressive,
    PASS 3 speculative as the playbook prescribes
 2. Tools unavailable locally → use the documented equivalent (e.g.
    katana missing → gospider/hakrawler; amass missing → subfinder + dig
    brute; nuclei missing → manual CVE checks + searchsploit)
 3. Every MUST-RUN execution writes its raw output to the state dir
    (<target>/web/run_<tool>_<phase>.txt) — the report cites these runs
 4. The battery is a floor, not a ceiling: opportunistic findings still
    feed the attack graph, but the battery can never be skipped
 5. Guardrail-blocked tools (IP ban, WAF) → record in bypass_matrix and
    re-run through the rotation/encoding path before declaring blocked
```

**General Web Battery (applies to every web target at Maximum unless the playbook overrides):**

| Phase | MUST-RUN tools | Purpose |
|---|---|---|
| A1 Stack/Recon | `subfinder` + `amass` + `massdns/dnsgen`, `httpx`, `whatweb`, `wafw00f`, `nmap -sC -sV -p- --script vuln`, `masscan` (wide), `testssl.sh` + `sslyze`, `nikto`, `katana`/`gospider`/`hakrawler`, `ffuf` (dirs + vhosts, top wordlists), `gobuster`, `trufflehog`/`gitleaks` (every fetched bundle/repo), `dig` full record set, `cloudbrute` (bucket enum) | Complete asset inventory, TLS audit, bundle secret mining at scale |
| A2 Known-CVE | `nuclei` (full template run), `searchsploit` per identified component, NVD/GitHub-advisory lookups, `trivy` (if containers/repos present) | Every component → its CVE set |
| A3 Supply Chain | `npm audit` / `pip-audit` / `govulncheck` (per ecosystem), full transitive tree, `trivy` on collected packages | Dependency exposure |
| A4 Zero-Day | `arjun` (params), `kiterunner` (API routes), `sqlmap`, `sstimap`, `commix`, `dalfox`, `xsstrike`, `jwt_tool`, `crlfuzz`, `wfuzz`/`ffuf` (payload passes), `padbuster`, `tinja`, `graphw00f`, `schemathesis`, `websocat`, `mitmproxy` | 500–5000+ cases/endpoint, full state enumeration |
| A5 Report | `pandoc` (deliverable), attack graph + exploit synthesis (manual) | Delivery |

Non-web tracks (Track B/C, AD, mobile, cloud, wireless…) draw their MUST-RUN list from their own playbook references — same fail-closed rule.

### Probe Mode — Whole-Structure Enumeration

Probe is **structural completeness**, not analytical depth. Maximum answers "how is it broken?"; Probe answers "**what exists, what is reachable, and what is bypassable?**" — it produces the complete inventory that Maximum's attack graph runs on.

Probe executes as the **Endpoint Intelligence Engine** (playbook Steps P1–P3) — systematic, never one-off:
  1. **P1 Enumeration Ladder** — every stage runs in order (L1 crawl → L2 JS bundle mining → L3 API route discovery → L4 archive mining → L5 wordlist fuzzing → L6 param discovery → L7 artifacts → L8 manual classification). Stop at the first find is FORBIDDEN; every stage feeds the master endpoint list.
  2. **P2 Per-Endpoint Test Profile** — EVERY endpoint from the master list passes the same fixed-depth profile (method matrix ×8, auth states ×3, error oracle, headers/CORS/rate-limit, content types). No endpoint is probed "less because it looks unimportant."
  3. **P3 Endpoint Intelligence Output** — one dossier per endpoint (method map, auth requirement, params, error format, headers, risk flags) → feeds the accessibility matrix, bypass matrix, and Maximum's attack graph. Missing dossier field = incomplete Probe.

```
For each phase:
  1. Enumerate EVERYTHING accessible — zero assumptions:
     - Every route, endpoint, JS bundle, static asset, cookie, header,
       subdomain, port, service, API version, WebSocket, sitemap entry,
       robots.txt entry, backup file, hidden path, alternate protocol
     - "Probably not exposed" is NOT a valid reason to skip — if it is
       reachable, it is cataloged
  2. Accessibility audit: for EVERY endpoint/asset, test:
     - Unauthenticated access, every HTTP method, every role
     - Every route in every auth state (logged out / user / admin)
     - Every parameter combination, every content type, every encoding
  3. Bypass matrix: EVERY guardrail × EVERY known bypass technique
     - WAF, rate limit, JWT, CORS, CSRF, SSRF filters, redirect filters,
       path normalization, caching layers, auth middleware
  4. Output the full structure map:
     - structure_map.json (every accessible node + how to reach it)
     - accessibility_matrix (endpoint × auth state × method → reachable?)
     - bypass_matrix (guardrail × technique → result)
  5. The structure map becomes the input for Maximum mode's attack graph
     (every node is an input vector; every reachable surface is a target)
```

Probe mode stops for nothing: it is a complete inventory of the attack surface. Its output is the ground truth that all deeper analysis consumes. Run `--probe` alone for pure enumeration, or `--probe --max` for the full pipeline (map → attack).

### PoC Verification Gate — Severity Calibration

Every compound chain, guardrail bypass, and exploit hypothesis MUST be PoC-verified before severity assignment. Two finding classes:

```
CONFIRMED:  PoC succeeded → severity reflects actual exploitability
UNCONFIRMED: PoC failed or not yet attempted → THEORETICAL, no severity
```

**Verification rules:**
1. Attempt ≥3 distinct PoC variants per finding/chain
2. Any variant succeeds → CONFIRMED, assign severity
3. All variants fail consistently → REJECTED, document why
4. All variants fail inconsistently → UNCLEAR, flag for manual review
5. UNCONFIRMED chains get NO severity — "Theoretical: requires [condition X]"
6. REJECTED chains are excluded from report (noted in internal state only)

**Severity assignment:**
- CONFIRMED + direct impact → severity matches impact
- CONFIRMED + requires preconditions → severity -1 level
- UNCONFIRMED → NO severity, labeled THEORETICAL

### Cross-Correlation Matrix (Active in Intense+)

```
Finding A (Phase X) + Finding B (Phase Y) → Compound Finding C

Example:
  [A4 Weak JWT secret] + [A1 nginx 1.18.0] + [A3 lodash prototype pollution]
    → "JWT secret bruteforceable → admin access → prototype pollution
       in admin panel → RCE via merge() on server-side object"

Example:
  [B2 Reentrancy in withdraw()] + [B1 Oracle stale price] + [B1 No fee bound]
    → "Flash loan → manipulate oracle → drain vault via reentrancy
       → extract 100% fee → profit exceeds manipulation cost"
```

### Guardrail Breaking Engine (Active in Intense+, Max in Maximum)

```
Guardrail detected: WAF (Cloudflare)
  → Encoding bypasses, protocol downgrade, parameter pollution, origin spoofing

Guardrail detected: onlyOwner modifier
  → Delegatecall to attacker address, selfdestruct + redeploy,
    storage collision via proxy, signature replay

Guardrail detected: nonReentrant modifier
  → Cross-contract reentrancy, read-only reentrancy,
    delegatecall reentrancy, multi-function reentrancy

Guardrail detected: Rate limiting
  → Distributed source rotation, slow drip below threshold,
    batch amplification, cache poisoning
```

---

## Step 1: Determine Execution Environment & Target Type

Check the user's message for the target and connection details. If not provided, ask.

| Available | Mode | Command pattern |
|-----------|------|-----------------|
| Kali is the local system | **Local** (direct) | `{command}` (no wrapper) |
| SSH credentials | **SSH** (preferred for remote) | `ssh {CONNECT_CMD} "{command}"` |
| Running container | **Docker exec** | `docker exec {CONTAINER} {command}` |
| Docker only | **Docker persistent container** | Create/start `kali-pentest`, then `docker exec kali-pentest {command}` |

### Detect Target Type

| Signal | Track |
|--------|-------|
| URL, IP, domain, CIDR, `package.json`, `requirements.txt`, `.apk`, `.ipa`, API spec, git repo (JS/Python/Go/Ruby) | **Track A** — Web/App Security |
| `.sol` file, Foundry project, Hardhat project, EVM bytecode, audit request, DeFi protocol | **Track B** — Smart Contract Auditor |
| `.rs` + `anchor-lang` / `solana-program` / `pinocchio` / `Anchor.toml` / `Cargo.toml` with Solana deps, Solana program, SVM audit request | **Track C** — Solana Rust Auditor |
| Both signals present (dApp with frontend + contracts) | **Both Tracks** — independent execution |

### Resolve Verbosity

```
User specified --verbosity standard | --st  → Standard
User specified --verbosity intense  | --in  → Intense
User specified --verbosity maximum  | --max | --deep  → Maximum
User specified --verbosity probe    | --probe  → Probe
No specification → auto-detect minimum:

  Smart contract:
    → DeFi / TVL > $100K       → Minimum: Intense
    → Upgradeable proxies       → Minimum: Intense
    → Oracle/flash loan/AMM     → Minimum: Intense
    → Critical infrastructure   → Minimum: Maximum
    → Otherwise                 → Minimum: Standard

  Solana Rust:
    → DeFi program (AMM/lending/perps/oracles/stablecoin) → Minimum: Intense
    → Token-2022 / transfer hooks                        → Minimum: Intense
    → Upgradeable program / upgrade authority at risk    → Minimum: Maximum
    → Otherwise                                          → Minimum: Standard

  Web/App:
    → E-commerce / payments     → Minimum: Intense
    → Healthcare / auth system  → Minimum: Intense
    → Previously breached       → Minimum: Maximum
    → Otherwise                 → Minimum: Standard
```

At Maximum verbosity, the system will NOT halt for authorization gates, scope boundaries, or "safe protocol" checks. Every possible attack path is explored. Every guardrail is bypassed. No analytical path is pruned.

At Probe verbosity, the system enumerates the ENTIRE structure before any analysis: nothing is pruned from the inventory, no asset is assumed out of reach, and every reachable surface is cataloged and tested for bypass regardless of apparent importance.

### Environment Initialization

- New task: `mkdir -p ~/rouge-kali-state/<target>/` on the Agent's host (HOME of the operator).
- Continuing task: re-read existing state files to recover progress.
- Track A stores state under `~/rouge-kali-state/<target>/web/`
- Track B stores state under `~/rouge-kali-state/<target>/contracts/`
- Track C stores state under `~/rouge-kali-state/<target>/solana/`
- Before starting, update Kali tools: `apt-get update && apt-get upgrade -y`

### Persistent Storage Rule (MANDATORY)

- **NEVER store assessment state, evidence, or reports under `/tmp`.** `/tmp` is volatile:
  a reboot or system cleanup silently destroys the entire engagement output.
- All state, raw evidence, scripts, and the final report (`.md`, `.pdf`, `.png`, raw captures)
  MUST live in a persistent location under the user's home directory
  (default `~/rouge-kali-state/<target>/`, legacy path adoptions are prohibited).
- This also applies to screenshots and any generated deliverables.
- Any tool output that must move across bind/exec boundaries (Docker/SSH) is COPIED
  into `~/rouge-kali-state/<target>/` immediately after capture, never staged in `/tmp`.

---

## Step 2: Plan

### 2.1 Scope Confirmation

1. **Clarify target** — IP, domain, CIDR, URL, contract address, repo path
2. **Identify test type** — black-box, white-box, gray-box, authenticated, unauthenticated
3. **Set verbosity** — confirm or override with user
4. **Ask about constraints** — time limits, rate limits, excluded components
5. **Select playbook** based on target type:

   | Target | Playbook |
   |--------|----------|
   | Track A (Web/App) | `references/playbooks/web-app-autonomous.md` |
   | Track B (Smart Contract) | `references/playbooks/smart-contract-auditor.md` |
   | Track C (Solana Rust) | `references/playbooks/solana-rust-auditor.md` |
   | Traditional pentest | Existing playbooks in `references/playbooks/` |

### 2.2 Load the Conductor, then Read Playbook

1. **Load `references/conductor.md` FIRST** — it is the single authority for the whole run: mode semantics (passive/active boundary), stage machine + gates, agent assignment contract, tool ownership matrix, state contract, ethics gates, reporting contract. If any other file conflicts with it, the Conductor wins.
2. Read the selected playbook from `references/playbooks/`. Follow its phase-by-phase workflow, decision trees, and stopping conditions — mapped onto the Conductor's stage machine (S0–S4), never standalone.

---

## Step 3: Execute

### Execution Authority

1. `references/conductor.md` — stages, gates, mode rules, agent contracts, tool ownership (the WHAT/WHEN/HOW of delegation)
2. `references/playbooks/<selected>.md` — the technical workflow per phase (the detailed commands)
3. `references/<category>/README.md` — tool selection detail for the current phase (only tools owned by the stage per the Conductor)
4. `references/<category>/tools/<toolname>.md` — read only for the tool about to run

When a playbook hands off to another playbook, restart this sequence. When a stage hands off to an agent, use the Conductor's Agent Assignment Contract — the agent is bound to the stage's owned tools and mode semantics.

### Tool Categories

| Phase | Reference | Start here when... |
|-------|-----------|---------------------|
| Information Gathering | `references/information-gathering/` | Need to discover hosts, ports, subdomains |
| Vulnerability Analysis | `references/vulnerability/` | Need to enumerate services or find CVEs |
| Sniffing & Spoofing | `references/sniffing-spoofing/` | Need MITM, credential sniffing, DNS spoofing |
| Web Testing | `references/web/` | Target is a web application or API |
| Exploitation | `references/exploitation/` | Vulnerabilities confirmed and authorized |
| Password Attacks | `references/password/` | Hashes to crack or credentials to test |
| Wireless | `references/wireless/` | Target is a wireless network |
| Cloud-Native | `references/cloud-native/` | Target is cloud/K8s/containers |
| Post-Exploitation | `references/post-exploitation/` | Initial access gained |
| Reporting | `references/reporting/` | Testing complete, report needed |

### Execution Standards

- **Automated tools first** — run recommended scanners before manual testing
- **Tool before script** — use existing Kali tools rather than writing custom code
- **New attack surfaces** — after discovering new hosts/services, run scans on each
- **Check availability** — `which {tool} || apt-get install -y {tool}`
- **Non-interactive** — use `-y`, `--batch`, `--no-interaction` flags
- **Long tasks** — redirect to log: `nohup {cmd} </dev/null > /tmp/{task}.log 2>&1 & echo $!`
- **Record commands** — preserve command lines, start/end time, target, output file

### Artifact and State Management

State files live on the Agent's local host at `~/rouge-kali-state/<target>/` (persistent — never `/tmp`). Raw tool output stays in the remote Kali environment (`/tmp/` only for transient tool scratch, copied out promptly).

```bash
mkdir -p ~/rouge-kali-state/<target>/
```

After each tool execution, extract key findings to the host state directory:
- Docker mode: `docker cp kali-pentest:/tmp/<file> ~/rouge-kali-state/<target>/`
- SSH mode: `scp user@host:/tmp/<file> ~/rouge-kali-state/<target>/`

Rules:
- State files are the only data that survives context compression
- At start of each new phase, re-read state files to confirm progress
- When switching playbooks, write the return point to `todo.txt`
- Do not store state files only inside the remote environment

### Output Management

Large tool outputs can exceed the agent's processing capacity. Redirect output to files and extract relevant findings rather than reading full output.

### Error Handling

- **Tool not found**: try alternative install method or switch tools
- **Parameter error**: run `{tool} --help` to verify flags
- **Timeout**: kill process, reduce scope, lower concurrency, retry
- **Empty output**: verify reachability with `ping`, `curl`, `nc`
- **SSH disconnect**: reconnect, check background tasks with `ps aux`

---

## Step 4: Analyze and Iterate

- Parse output and extract key findings
- Chain findings into the next action
- Cross-host credential testing — test discovered creds against ALL in-scope hosts
- Cross-validate important findings with a second tool
- **At Intense+ verbosity**: run the cross-correlation engine on all phase outputs
- **At Maximum verbosity**: build the full attack graph, enumerate all paths, synthesize exploits
- **At Probe verbosity**: maintain the complete structure map; every iteration extends it with newly discovered nodes, accessibility results, and bypass outcomes; the map is re-read at every phase start
- If exploitation fails, return to enumeration with a narrower hypothesis
- Update state files with each iteration

### Verbosity-Specific Analysis

At each analysis iteration, the depth depends on verbosity:

**Standard**: Extract findings, deduplicate, move to next phase.

**Intense**: After phase completion, feed all findings into cross-correlation. Look for compound risks across phases. Generate bypass hypotheses for every guardrail discovered. If two findings in adjacent components exist, test if they chain into a higher-severity exploit.

**Maximum**: Build/maintain the full attack graph. Every iteration extends the graph with new nodes and edges. Enumerate all paths from any entry point to any sensitive resource. For each guardrail, generate all known bypass techniques. Synthesize exploit code or sequences for compound findings.

**Probe**: Build/maintain the complete structure map + accessibility matrix + bypass matrix. Enumerate every accessible node with zero assumptions; test every endpoint in every auth state with every method; test EVERY guardrail against EVERY known bypass technique. The map is ground truth — no finding is reported against surface that was not cataloged first.

---

## Step 5: Report

Follow the selected playbook's report format. Report content scales with verbosity:

### Standard Report
```
Surface findings + known CVE matches + direct exploit mappings.
No inference, no chaining, no speculation.
```

### Intense Report
```
Standard + inferred findings with confidence scores,
cross-phase compound findings with exploitation chains,
guardrail bypass hypothesis tables, latent pattern extraction.
```

### Maximum Report
```
STRICT SEPARATION of CONFIRMED vs UNCONFIRMED findings:
  CONFIRMED — PoC-validated, has severity, includes reproduction steps
  UNCONFIRMED — theoretical, NO severity, labeled THEORETICAL
Rejected hypotheses log: what was theorized, how tested, why failed.
Full attack graph + compound chains (verified links only) +
guardrail elimination + emergent patterns + CWE heatmap.

CRITICAL: No finding may carry severity without PoC verification.
```

### Probe Report
```
Complete structure map (every accessible node + how to reach it).
Accessibility matrix: endpoint × auth state × method → reachable?
Bypass matrix: guardrail × technique → result (tested, not hypothesized).
Full inventory of every asset, route, and service — including LOW-VALUE
surfaces that other modes skip (every one is a potential chain link).
Feeds Maximum's attack graph; CONFIRMED/THEORETICAL rules still apply
to anything elevated to a finding.
```

### Report File Generation

Reports can exceed 20KB. Split into segments (≤8KB each) using `cat >` for the first segment and `cat >>` for subsequent ones. Write to `~/rouge-kali-state/<target>/`. Reports are host-side artifacts and MUST live in a persistent directory (see Persistent Storage Rule — never `/tmp`).

### Professional Report Policy (MANDATORY, applies to ALL report output)

When generating any report, PDF, or written deliverable:

- **NEVER mention Rouge-Kali, rogue-kali, this skill, Kali, sublist3r, amass, or any assessment framework/tooling in the deliverable.** The final report must look like a standalone professional security assessment created by a professional security engineer.
- Do not write "Maximum verbosity mode", "guardrail", "PoC-verified by the skill", or any skill internals.
- Refer only to neutral methodology phrasing, e.g. "passive infrastructure enumeration (DNS, certificate-transparency authorities, automated subdomain discovery) combined with non-destructive unauthenticated HTTP probing."
- Keep verbosity labels out of the document; severity (CRITICAL/MEDIUM/LOW) and threat-model language are fine.
- Headers/footers may carry the analyst handle (e.g. "0xRobotnick") and a neutral date, but no framework name.
- This applies to `.md`, `.pdf`, `.txt`, git commit-deliverables and any human-facing output.

---

## Reference Layout

```
rouge-kali/                           ← This unified skill (install this folder)
├── SKILL.md                          ← This file — single entry point / router
├── platform/                         ← Built-in agentic engine (the whiteboard + tools)
│   ├── core/                         ← Engagement graph model + schema
│   ├── tools/                        ← Kali tool registry + output parsers
│   ├── dashboard/                    ← Localhost live view (127.0.0.1:8787)
│   ├── orchestrator/                 ← Scope-gated next-tool planner
│   ├── codegraph/                    ← Source call-graph + taint → RCE findings
│   ├── rce/                          ← RCE verification oracle (Kali-tool-backed)
│   └── examples/ CONTRACT.md README.md
├── auditor/                          ← Built-in static-audit engine (checklists + vectors + Rust scanner)
├── contract-probe/                   ← Built-in read-only structure probe
└── references/
    ├── playbooks/                    ← Scenario workflows incl. autonomous tracks A/B/C
    │   ├── web-app-autonomous.md     ← Track A: Web/App Autonomous Analyzer
    │   ├── smart-contract-auditor.md ← Track B: Smart Contract Auditor
    │   ├── solana-rust-auditor.md    ← Track C: Solana Rust Auditor
    │   └── ...                       ← existing playbooks
    ├── environment/                  ← Server and Docker setup
    ├── information-gathering/ vulnerability/ web/ exploitation/ password/ ...
    └── ...                           ← Other tool categories
```

All existing playbooks and tool references remain available for traditional pentesting workflows. The new autonomous tracks are additive.

Track C execution engines (built-in — read at phase start):
- `auditor/SKILL.md` — checklist/vector engine (C2, C3), now built into this skill
- `contract-probe/SKILL.md` — read-only structure probe feeding the audit tracks
- `platform/codegraph/` — call-graph + taint layer; emits RCE-sink findings into the whiteboard
- `~/.agents/skills/solana-dev/SKILL.md` — optional external harness layer: LiteSVM/Surfpool/Mollusk, Kit clients, RPC validation (C4, C5)
