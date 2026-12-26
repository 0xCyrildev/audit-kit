# Pashov Web3 Security Tools Hub — survey & integration record

Source: https://github.com/pashov/ai-web3-security (104 tools, 700★, 144 forks).
Surveyed 2026-12-26. Two entries are already ours (`0xCyrildev/dot`,
`0xCyrildev/Chase`); `Gabson0x/bountyforge` is already an MCP server in
`toolchain.json`. This record states, for every tool, what it is, the
integration verdict, and what we learned.

Verdicts: **INTEGRATED** (copied into `~/audit-kit/tools/<rename>/`),
**LEARN** (technique/pattern extracted, not installed), **SKIP** (overlap or
no added value).

---

## Integration map (renamed → upstream)

| New name | Upstream | What it is | Why integrated |
|---|---|---|---|
| `proofgate` | KhomDev/realism-gate | Rust engine + MCP: finds PoCs that pass because the test **cheated** (owner storage write, admin prank, invented victim balance, empty assert) | Directly strengthens the PoC gate. Our `ledger.py` gates on PoC *existence*; proofgate gates on PoC *realism*. Complementary, not redundant. |
| `precedent` | KhomDev/priorart | Rust engine + MCP: "has this finding been found before, is it excluded, can it be paid?" — answers with quoted lines + page numbers | Strengthens `crossref.py`. Ours is code-shape delta; precedent is report/known-issue delta. Together they cover both axes. |
| `arbitrate` | heavyw8t/The-Judge | Skill: judges and scores audit findings | Strengthens the review/triage stage — an external adjudicator distinct from the author. |
| `forkproof` | cholakovvv/foundry-poc-mainnet-fork | Skill: Foundry mainnet-fork PoC against real deployed contracts | Strengthens the EVM PoC stage — end-to-end reproduction on a fork, not mocks. |
| `sentinel` | trailofbits/skills | 875 md: ToB security dev & testing skills (plugins: agentic-actions-auditor, audit-context-building, building-secure-contracts, constant-time-analysis, cvss-scoring, …) | Highest-credibility testing methodology available; fills the testing-discipline gap. |
| `oraclescan` | GPTScan/GPTScan | Python engine: GPT + static analysis (ANTLR) to catch logic bugs | Real engine, not just a skill — adds a static+LLM logic-bug pass. |
| `lattice` | zksecurity/zk-skills | 42 md: ZK/Circom soundness, completeness & constraint review | Strengthens ZK beyond `zen` (which scans under-constraint); lattice adds soundness/completeness. |
| `bulwark` | OpenZeppelin/openzeppelin-skills | 20 md: OZ secure-dev skills | Authoritative secure-dev patterns from the library authors. |
| `vyperlens` | rafael-abuawad/skills (vyper-auditor + fyzz) | Vyper multi-pass audit + stateful Hypothesis fuzz suites | Fills the **Vyper** language gap — we had no Vyper coverage. |
| `starkproof` | itsolaph/cairo-pocsmith | Cairo audit skill proving findings with snforge exploit tests | Fills the **Cairo/Starknet** gap. |
| `nearwatch` | SlotZeroSecurity/slotzero-yoctoarmor | Multi-agent NEAR audit framework | Fills the **NEAR** gap. |

---

## Solidity / EVM (18 free)

- ⭐ **pashov/skills** — INTEGRATED already as `zen` (`~/audit/pashov-skills`). The
  canonical multi-pass Solidity audit skill. **Learn:** its three-phase
  (x-ray → auditor → fizz) structure is the model our pipeline follows.
- **0xsimao/0xsimao-ai** — LEARN. Accounting-first audit, 12 parallel lenses.
  **Learn:** the "accounting-first" framing — every finding must tie to a
  balance/allowance invariant. Fold into `crossref.py` as an accounting lens.
- **Archethect/sc-auditor**, **auditmos/skills**, **CDSecurity/cdsecurity-skills**,
  **DarkNavySecurity/contract-auditor**, **quillai-network/qs_skills**,
  **zerocoolailabs/ZeroSkills** — SKIP. General audit skills; overlap with
  `zen` + `sentinel` without adding a distinct engine or methodology.
- **cameronkarthik/base-audit-bot** — SKIP. Base-specific tuning; narrow.
- **cholakovvv/foundry-poc-mainnet-fork** — INTEGRATED as `forkproof`.
- **Cyfrin/solskill** — LEARN. Secure-dev guardrails while writing. **Learn:**
  the guardrail-during-authoring posture; pair with `bulwark`.
- **GPTScan** — INTEGRATED as `oraclescan`.
- **kadenzipfel/scv-scan** — SKIP. Common-vuln scanner; covered by `zen`/`oraclescan`.
- **Kann AI (model-alpha)** — LEARN. Web3 security model for Solidity auditing.
  **Learn:** its `solidity-graph` AST approach; a graph-based call/dependency
  map could feed `crossref.py`'s matching.
- **KhomDev/priorart** — INTEGRATED as `precedent`.
- **melanke/defi-spec-driven** — LEARN. DeFi protocol design + threat modeling.
  **Learn:** spec-driven threat modeling as a pre-audit step; feed `lead_agent.py`.
- **monad-developers/ultrafuzz** — LEARN. Agentic Solidity fuzzing + threat-hunting
  orchestrator with local dashboard. **Learn:** the orchestrator-with-dashboard
  pattern; our `reiterate.py` runbook is the text version, ultrafuzz is the
  visual version. Consider wiring its harness later.
- **TarasBrilian/gebug-audit** — LEARN. EVM audit workflow with AI findings +
  Foundry PoC validation. **Learn:** the findings→PoC-validation chain, which is
  exactly our Stage 8.
- **KhomDev/realism-gate** — INTEGRATED as `proofgate`.

## Vyper (2)

- **rafael-abuawad/fyzz** + **vyper-auditor** — INTEGRATED as `vyperlens`.
  **Learn:** stateful Vyper fuzzing with Hypothesis is the Vyper analogue of our
  Foundry invariant harnesses.

## Rust / Solana (7)

- **0xCyrildev/dot** — OURS. Agentic Solana upgrade blast-radius from CPI traces.
- **ChrisRanAn1/solana-spear-oss** — LEARN. 8 parallel agent harness with judge +
  auto-merge. **Learn:** the judge-and-merge pattern maps to our
  recon→refute→poc→review chain.
- **Frankcastleauditor/safe-solana-builder** — LEARN. Secure Rust/Solana
  guardrails. **Learn:** guardrail posture for Solana (pair with `bulwark`).
- **galacticcouncil/cl0wdit** — SKIP. Single embedded skill in a node repo.
- **humblefool13/pashov-skills-solana** — LEARN. Solana ports of pashov skills.
  **Learn:** porting x-ray/auditor/fuzz to Solana; validates our per-stack routing.
- **SlotZeroSecurity/solana-token-extensions-security** — LEARN. Evidence-first
  multi-agent Token-2022 audits. **Learn:** evidence-first + Token-2022 extension
  awareness (transfer fees, interest-bearing, permanent delegate) — a real
  Solana blindspot class.
- **TodorBonchev/rust-auditor** — LEARN. Multi-agent Solana audit (Anchor/native/Pinocchio).
  **Learn:** the Anchor vs native vs Pinocchio distinction reinforces our
  `route.py` LANGUAGE_OVERLAYS discipline.

## Move / Sui (5)

- **0xCyrildev/Chase** — OURS. Agentic dynamic analysis of executed Sui Move txs.
- **exvulsec/sui-move-skill** — LEARN. Autonomous Sui Move audit for Codex.
  **Learn:** its capability/object model review checklist.
- **kaveyjoe/SUIZERO** — LEARN. Sui Move AI audits. **Learn:** Sui-specific
  invariant patterns.
- **pantheraudits/move-auditor**, **sanbir/move-auditor-skills** — LEARN. Move
  auditor skills. **Learn:** Move resource-linearity checks (no copy/drop
  violations) as a first-class lens.

## ZK / Circom (1)

- **zksecurity/zk-skills** — INTEGRATED as `lattice`. **Learn:** soundness +
  completeness review complements `zen`'s under-constraint scan.

## NEAR (1)

- **SlotZeroSecurity/slotzero-yoctoarmor** — INTEGRATED as `nearwatch`.

## Cairo / Starknet (2)

- **itsolaph/cairo-pocsmith** — INTEGRATED as `starkproof`. **Learn:** proving
  Cairo findings with snforge exploit tests.
- **keep-starknet-strange/starknet-skills** — LEARN. Cairo/Starknet review skill.
  **Learn:** Starknet-specific entrypoint/storage review.

## Multi-Language (31 free) — selected

- **0xiehnnkta/nemesis-auditor** — LEARN. Adversarial audit agent. **Learn:** the
  adversarial posture maps to our `offsec-refuter`.
- **0xRayaa/scoping-bee** — LEARN. AI pre-audit scoping. **Learn:** scoping
  automation; feed `lead_agent.py` stage 1.
- **33Audits/cca-audit-agent** — SKIP. Uniswap CCA-specific.
- **adshao/flounder** — LEARN. Target prep, audit, exploit construction, execution
  proof. **Learn:** the "execution proof" terminal state = our REPRODUCIBLE.
- **aeonfun/aeon** — LEARN. Invariant-first Solidity audits + fuzz proofs.
  **Learn:** invariant-first framing; matches WEB3SHELL.
- **bountyoperator/bounty-operator** — LEARN. Pre-submission review + MCP for
  bounty reports. **Learn:** pre-submission gating; maps to our report stage.
- **BradMoonUESTC/finite-monkey-engine** — SKIP. Generic AI audit engine.
- **digger-determsec/digger** — LEARN. Evidence-gated multi-language analyzer
  (Rust, 643 rs). **Learn:** evidence-gating as a hard gate; validates our
  ledger discipline at the engine level.
- **forefy/.context** — SKIP. Generic skill bundle.
- **Gabson0x/bountyforge** — INTEGRATED already as MCP server.
- **gdroz3r/drozer-lite** — SKIP. Vuln scanner; covered.
- **hackenproof-public/skills** — LEARN. Bug-bounty triage skills. **Learn:**
  triage taxonomy for bounty reports.
- **han-sec/trident-fuzz-skill** — LEARN. Trident (Echidna) fuzzing skill.
  **Learn:** property-based EVM fuzzing complement.
- **heavyw8t/The-Judge** — INTEGRATED as `arbitrate`.
- **itsdarktoday/auditcode** — LEARN. Autonomous multi-agent harness + static tools
  + Foundry PoCs (2099 ts/js). **Learn:** the full harness architecture; a
  reference for our own orchestrator.
- **J4X-Security/K.I.T** — LEARN. Reports already-known findings. **Learn:**
  known-finding detection; same axis as `precedent`.
- **JoranHonig/grimoire** — LEARN. Co-auditor pair skill. **Learn:** the
  pair-auditing posture.
- **KhomDev/realism-gate** — INTEGRATED as `proofgate`.
- **konstantinvelev/AI** — SKIP. Generic Claude skill collection.
- **Kritt-ai/open-kritt** — LEARN. Orchestrates AI agents to find real vulns.
  **Learn:** multi-agent orchestration for "real" (not synthetic) vulns.
- **marchev/claudit** — LEARN. Security findings reporting skill. **Learn:**
  report structure; maps to our report stage.
- **Monethic/monethic-maia** — SKIP. Closed model.
- **OpenZeppelin/openzeppelin-skills** — INTEGRATED as `bulwark`.
- **PlamenTSV/plamen** — SKIP. Autonomous audit agent; overlap.
- **RASHMOR1/dlt-auditor** — LEARN. DLT systems audit. **Learn:** broad-DLT lens.
- **scabench-org/hound** — LEARN. Language-agnostic AI auditor (Python). **Learn:**
  language-agnostic coverage tracking.
- **shuvonsec/claude-bug-bounty** — SKIP. Generic bug-bounty helper.
- **slvDev/weasel** — LEARN. Conversational Solidity static analyzer (Rust).
  **Learn:** interactive static analysis; a REPL over the AST.
- **trailofbits/skills** — INTEGRATED as `sentinel`.
- **v1ktorrr0x/triage-report** — LEARN. Checks bounty reports for evidence gaps.
  **Learn:** evidence-gap detection; maps to our ledger's `file:line` requirement.
- **ZealynxSecurity/krait** — LEARN. AI-first SC auditor. **Learn:** auditor
  structuring.

## Paid & Closed Source (37) — LEARN only (SaaS, not installable)

These are managed platforms. We extract technique, not code:

- **Solidity/EVM (9):** AuditBase, Firepan, Octane, One Dollar Audit, QuillShield,
  Solarizer, SolidityScan, Veritas Protocol, Zellic V12. **Learn:** Zellic V12's
  autonomous-auditor framing; QuillShield's PoC+PR-check loop.
- **Rust/Solana (2):** HackHack (runnable PoC exploits), TNT House Risk-Data API
  (token risk scoring + insider-cluster detection). **Learn:** HackHack's
  runnable-PoC terminal state; TNT's on-chain insider-cluster detection as a
  threat-intel feed for target selection.
- **Multi-Language (26):** Almanax, Almondo, AuditHub, Auron, Bunzz, Cantina Apex,
  Cecuro, CertiK AI Auditor, ChainGPT, Critikalai, GregoAI, Guardix, Hakira,
  Kritt.ai, Nethermind AuditAgent, Olympix, Redvolt, Savant Chat, Sherlock Audit
  Engine, SherlockAI, Testmachine, Wake Arena, webrainsec, Winfunc, Zerodrift,
  zkao. **Learn:** Sherlock's "coordinated review across LLMs + AI auditors +
  humans" is the multi-model corroboration pattern; CertiK's multi-language
  coverage; Cantina's enterprise code-analyzer posture.

---

## What we learned (cross-cutting)

1. **The PoC must be proven real, not just present.** `proofgate` (realism-gate)
   catches cheating PoCs — owner-storage writes, admin pranks, invented balances,
   empty asserts. Our `ledger.py` gates existence; we now have a realism axis.
   **Action:** wire proofgate into the PoC stage; a PoC that fails realism stays
   at INTERESTING, never REPRODUCIBLE.

2. **Prior-art is a first-class gate.** `precedent` (priorart) + `K.I.T` answer
   "found before / excluded / payable?" with quoted lines. This is the bounty
   reality: a novel finding that's actually known is worth nothing. **Action:**
   run precedent before any report leaves the building.

3. **Accounting-first framing.** `0xsimao-ai`: every finding must tie to a
   balance/allowance invariant. This is the sharpest lens for DeFi.

4. **Evidence-gating at the engine level.** `digger` gates on evidence
   mechanically — validating that our ledger discipline is the right design, not
   just a convention.

5. **Multi-model corroboration.** Sherlock's pattern (multiple LLMs + humans,
   coordinated) is the answer to "ten agents nodding = consensus, not
   corroboration." Distinct models on distinct artifacts.

6. **Language coverage is a real gap.** We now cover Vyper (`vyperlens`),
   Cairo (`starkproof`), NEAR (`nearwatch`) on top of Solidity/Solana/Move/ZK.

7. **The harness is the product.** `auditcode` (2099 ts/js) and `ultrafuzz` show
   the state of the art is a full orchestrator with dashboard + evidence. Our
   `hunt.py` + `reiterate.py` runbook is the text-first version of the same idea.