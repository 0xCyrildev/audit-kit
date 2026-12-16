# The Conductor — Unified Execution System

Single authority for every audit. Everything else in the skill answers to this file. If a rule here conflicts with a playbook or reference, **this file wins** — fix the other file.

```
Pipeline:  STAGE 0 triage → STAGE 1 recon → STAGE 2 probe (passive)
           → STAGE 3 attack (mode-gated) → STAGE 4 report
Gates:     between every stage; a stage does not start until the prior gate passes
Agents:    each stage is assigned to ONE agent type with a fixed contract
State:     every artifact has a fixed path; no output is ephemeral
Tools:     every tool has exactly ONE owner stage (no overlap, no gaps)
Modes:     Probe is passive; Intense is active-bounded; Maximum is full-active
```

---

## 1. Mode Semantics — the passive/active boundary (EXACT)

| Mode | Semantics | Allowed | Forbidden |
|---|---|---|---|
| **Probe** (`--probe`) | **PASSIVE mapping** — catalog what exists and how it responds. Changes nothing. | GET/HEAD/OPTIONS read-only requests; cookie/header capture; JS bundle download; error-oracle with *structural* mistakes only (missing field, wrong type, empty body); method matrix using only GET/HEAD/OPTIONS/POST-with-empty-body | Injection payloads of ANY kind (SQLi/XSS/SSTI/command); auth bypass attempts; brute force; rate-limit tests that exceed 5 requests; PUT/DELETE/PATCH; exploit tooling (sqlmap, dalfox, nuclei-active, metasploit) |
| **Intense** (`--in`) | **ACTIVE verification, bounded** — verify hypotheses from Probe with payloads. | All Probe + injection payloads, all 8 methods, auth-state testing, nuclei, sqlmap batch, rate-limit probing | Unbounded fuzzing (cap 50 cases/endpoint); exploit delivery beyond PoC; guardrail-breaking infrastructure rotation |
| **Maximum** (`--max`) | **FULL ACTIVE** — complete attack graph, guardrail elimination, exploit synthesis. | All Intense + MUST-RUN battery (fail-closed, see §4), 500–5000+ cases/endpoint, source rotation, compound chains, PoC gate ≥3 variants | Nothing — except scope boundaries and ethics gates (§6) |

**Probe is passive BY DESIGN**: its output (structure map, dossiers) must be usable as a baseline that did not alter the target. Any Probe output that required active payloads is a mode violation.

---

## 2. Stage Machine — fixed pipeline, fixed gates

| Stage | Agent | Reads | Writes | Gate to pass |
|---|---|---|---|---|
| **S0 Triage** | Operator | target input | `target_profile.json` | target resolves + one live response observed |
| **S1 Recon** | Recon Agent (explore) | target_profile | `hosts.txt`, `ports.txt`, `phaseA1_stack.json`, `run_<tool>_S1.txt` per tool | hosts.txt non-empty for a live target; every S1 tool executed or substitution recorded |
| **S2 Probe** | Probe Agent (explore) | hosts.txt, phaseA1 | `endpoints_master.txt`, `endpoint_intel.json`, `accessibility_matrix.json`, `bypass_matrix.json`, `structure_map.json` | every master endpoint has a dossier (P3 rule); ladder L1–L8 all executed |
| **S3 Attack** | Attack Agent (general) | all S2 outputs | `attack_graph.json`, `findings_<id>.json`, `run_<tool>_S3.txt` | every finding passed through PoC gate (≥3 variants → CONFIRMED/THEORETICAL/REJECTED) |
| **S4 Report** | Operator | all prior | `report.md` (+ pandoc deliverable) | report cites every run_ file it used; no unlabeled THEORETICAL |

Gate rule: a stage's output is INVALID if any gate criterion fails. The operator enforces gates personally — never auto-advance.

---

## 3. Agent Assignment Contract (how tasks are delegated)

Every stage runs as ONE spawned agent with this fixed contract. The operator does NOT run stage tooling inline unless the stage agent is unavailable.

```
Contract per stage:
  role:            <agent type: explore | general | auditor-skill | solana-dev>
  input files:     <exact state paths>
  allowed tools:   <from §4 ownership matrix — NOTHING outside it>
  forbidden:       <anything outside the stage's mode semantics (§1)>
  output files:    <exact state paths — fixed names, JSON where specified>
  completion:      <gate criteria from §2>
  timeout:         recon 15 min | probe 20 min | attack 30 min | report n/a
  escalation:      if a tool is missing/blocked → record substitution or
                   bypass-matrix entry; if gate impossible → return partial
                   output + explicit BLOCKER list (do NOT silently skip)
```

Handoff: agent returns → operator validates gate → merges state → next stage. Never two stage agents running against the same target concurrently (state conflicts).

---

## 4. Tool Ownership Matrix — one owner per tool, zero overlap

| Tool | Owner stage | Role |
|---|---|---|
| whois, dig, dnsrecon, dnsenum | S1 | domain ownership, records, zone-transfer attempts |
| subfinder, amass, certgraph, theHarvester, dnstwist, findomain | S1 | passive subdomain discovery |
| massdns + dnsgen, masscan | S1 | brute-force scale (DNS + ports) |
| nmap | S1 | deep service/version/script scan |
| httpx, whatweb, wafw00f, nikto | S1 | fingerprinting per host |
| testssl.sh, sslyze | S1 | TLS audit |
| gowitness, eyewitness | S1 | screenshots |
| katana, gospider, hakrawler | S2-L1 | crawl |
| getallurls | S2-L4 | archive mining |
| ffuf, gobuster, kiterunner | S2-L3/L5 | route + API discovery (ffuf also vhosts) |
| arjun | S2-L6 | hidden params |
| trufflehog, gitleaks | S2-L2 | bundle/repo secrets |
| nuclei, searchsploit, getsploit, trivy | S3 | CVE layer (A2/A3) |
| sqlmap, sstimap, commix | S3 | injection |
| dalfox, xsstrike | S3 | XSS |
| jwt_tool, padbuster, crlfuzz | S3 | token/encoding/header abuse |
| wfuzz, tinja | S3 | payload passes, race conditions |
| graphw00f, schemathesis, websocat, mitmproxy, mitmproxy2swagger | S3 | API/GraphQL/WS depth |
| curl | ALL | universal manual verification (never counts as a substitute for an owned tool unless recorded) |
| apktool, jadx, frida, objection, ghidra | S3-mobile | mobile binary analysis |
| pandoc | S4 | deliverable |

Rule: a tool belongs to its owner stage only. If a stage needs it, the stage agent runs it. If a tool is missing, the stage records the substitution — substitution is NEVER silent.

---

## 5. State Contract (fixed paths, nothing ephemeral)

```
~/rouge-kali-state/<target>/<track>/          # track = web | contracts | solana
  target_profile.json
  hosts.txt  ports.txt  phaseA1_stack.json
  structure/endpoints_master.txt
  structure/endpoint_intel.json
  structure/accessibility_matrix.json
  structure/bypass_matrix.json
  structure/structure_map.json
  js/                                        # all fetched bundles
  run_<tool>_<stage>.txt                     # raw tool output, every run
  findings_<id>.json                         # per-finding, PoC-gated
  attack_graph.json
  report.md
```

No state under /tmp. No output thrown away. The report cites run_ files by name.

---

## 6. Scope & Ethics Gates (apply at every stage, every mode)

1. Passive mapping (Probe) is always allowed within declared scope.
2. Active testing (Intense/Maximum) only against targets the operator confirms as authorized.
3. No testing that interacts with REAL third parties (SMS OTP to real users, emails, phone calls) — a test account or declared authorization is required first.
4. If a boundary is hit mid-run: STOP that vector, record it as a BLOCKER + THEORETICAL finding, and report it. Never improvise past a scope boundary.
5. DoS/flood behaviors only with explicit operator confirmation.

---

## 7. Reporting Contract

- CONFIRMED = PoC ≥1 variant succeeded → severity.
- THEORETICAL = no PoC → no severity, labeled + precondition.
- REJECTED = all variants failed → internal state only.
- Every finding cites its evidence file (run_*.txt or dossier).
- Deliverables never mention skill/Kali/tooling names.
