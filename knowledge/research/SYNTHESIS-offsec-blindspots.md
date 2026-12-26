# SYNTHESIS — Offsec-Actionable Blindspots from Lean / PQC / Quantum / ZK

*Synthesizes four research reports (26 Dec 2026): `lean4-formal-verification.md`,
`post-quantum-cryptography.md`, `quantum-threats-to-blockchains.md`,
`zk-pqc-formal-security.md`. This document extracts the **actionable blindspot classes** —
the seams where these fields create new vulnerability surface that static analyzers,
fuzzers, and the original developers systematically miss.*

---

## The meta-pattern: trust boundaries are the attack surface

Every one of the four fields converged on the same lesson in 2025–2026: **the interesting
bugs are not in the math, they are in the transitions.** The spec→translation→model→bytes
chain (Lean), the KEX→authentication gap (PQC), the key-exposure→migration seam (quantum),
and the constraint→spec gap (ZK) are each where the real failures live. A hunter should
map the transitions first, then hunt the deltas.

---

## Blindspot class 1: Migration-implementation bugs (quantum + PQC)

**Why missed:** every PQ feature shipped in 2026–27 is *new signature-verification code*
that has never been battle-tested. The migration itself is the attack surface.

**Detection signals:**
- Ethereum **EIP-8141 frame transactions + leanSPHINCS native verifier** — new code path
  for quantum-safe account validation
- **EIP-8483 registration proofs** (2,264-byte proofs-of-possession bound to BLS key)
- Solana **v2 typed-signer format** (SIMD-0759), **pq-key-registry** (32-byte commitments,
  multi-scheme sets), **SIMD-0782 recovery path** (scheme byte 0xFE, 160-byte membership
  proofs, restart-fork replay binding)
- Zcash **Bonsai verifier** (first mainnet PQ signatures, NU8)
- Bitcoin **BIP-360/361 + SHRINCS** (drafts, Jan 2027 proposals)

**First checks:**
- Signature-scheme confusion: a verifier that accepts the wrong scheme for a key type
- Replay across scheme switches or across Q-day restart forks
- Registration/proof-of-possession bypasses
- Fee-payment paths that still require the legacy key (Solana's own SIMD-0759 motivation)
- Gas/size-limit edge cases when PQ signatures hit block/tx ceilings (Solana 8KB→12KB)

**Source:** quantum-threats-to-blockchains.md §8.1

---

## Blindspot class 2: The `ecrecover` assumption (quantum + EVM)

**Why missed:** smart contracts that call `ecrecover` (or reimplement secp256k1 verification)
silently assume classical signatures *forever*. When frame transactions / PQ account
abstraction land, any contract path that authenticates via legacy ECDSA becomes a bypass
around a migrated account.

**Detection signals:**
- `ecrecover(` in any contract
- Reimplemented secp256k1 verification (inline assembly, precompile calls)
- Signature-based access control: ownership, roles, permits, session keys
- EF's own guidance: "retiring a legacy key has to close **both** transaction-level and
  contract-level paths"; adding a new signature type "is not enough on its own: the account's
  original key also has to be retired so it cannot bypass the new one"

**First checks:**
- Run/extend **pq-chain-analysis**-style checks (https://ethereum.github.io/pq-chain-analysis/)
- Audit every signature-based access-control path in protocols whose accounts may migrate
- The delta: contract authenticates via ECDSA while the account has migrated to PQ → bypass

**Source:** quantum-threats-to-blockchains.md §8.2

---

## Blindspot class 3: Stateful-scheme misuse (PQC + quantum)

**Why missed:** XMSS/SHRINCS-stateful security depends on never reusing a one-time key and
never losing the counter. Wallet firmware, multisig coordinators, and smart-account modules
that integrate SHRINCS/leanXMSS need state-loss recovery design reviewed *before* shipping.

**Detection signals:**
- XMSS/LMS/SHRINCS-stateful integration (SP 800-208 stateful hash-based sigs)
- State counter management, state rollback/reuse paths
- Seed recovery / key backup flows that could reset the counter
- LMS now in FIPS 140-3 modules and CNSA 2.0 firmware signing

**First checks:**
- A state-reuse bug here is equivalent to an ECDSA nonce-reuse bug: **total key compromise**
- XMSS OOB reads have already appeared in liboqs (0.16.0 fix)
- EF wallet guidance: "If supporting stateful schemes, design recovery and backups for their
  keys before shipping them"

**Source:** quantum-threats-to-blockchains.md §8.3, post-quantum-cryptography.md §3.3

---

## Blindspot class 4: Translators are the new TCB (Lean / formal verification)

**Why missed:** every "verified code" claim decomposes into spec faithfulness → extraction
faithfulness (Charon/Aeneas/hax — all beta-class) → model faithfulness → kernel/runtime. A
mis-translation is a silent soundness hole that **no kernel check will ever catch**.

**Detection signals:**
- **Charon** (beta, self-admitted open bugs), **Aeneas** (subset gaps: no unsafe, no
  concurrency), **hax core-models** (explicitly "part of the Trusted Computing Base"),
  **lean-svm's certify step** (Percolator: "no theorem ties a promise to the bytes"),
  Verity's Solidity importer, solc bridges
- hax 0.4's changelog brags about turning silent spec-drops into explicit errors — proof the
  silent-drop class existed

**First checks:**
- Differential-test extraction: extract the same crate twice across tool versions
- Fuzz the MIR→LLBC→Lean pipeline; look for constructs that silently drop
- Verify the *artifact* the proof is about — pinned hashes, conformance-suite passes, and
  whether the verified frontend is what produced the deployed bytecode

**Source:** lean4-formal-verification.md §7.2

---

## Blindspot class 5: The spec is the vulnerability (Lean / formal verification)

**Why missed:** Certora CEO Mooly Sagiv: across the complex software Certora verifies, missed
bugs came from **writing the wrong specification**, never from verification technology
failing. A "green build" can have four failure modes: circular specifications, vacuous
preconditions, hidden axioms/sorries, unreadable models.

**Detection signals:**
- Lean *statements* (`def … : Prop` pages) — review what is and isn't promised
- Vacuous preconditions (P→Q holds when no reachable state satisfies P)
- Hypotheses that constrain the function itself (Lusterna's formalize stage explicitly
  forbids this — its absence elsewhere is a red flag)
- The classic toy: a balance-preservation theorem still holds under u64 wraparound
- **Trivial-theorem inflation**: Chronos-Vault-style showcase proofs ("100+ theorems proved"
  coexisting with zero real assurance)

**First checks:**
- Does any theorem quantify over *all* inputs/states/gas? Does it mention the deployed
  artifact? What does `#print axioms` show?
- Read the "what is not covered" sections (Percolator AUDIT.md pattern)
- The Halva/Scroll Keccak find and Coda's 6 Circom vulns: constraint systems "correct" per
  their own models, but wrong per the intended semantics — **verify the spec, not just the
  constraints**

**Source:** lean4-formal-verification.md §5.1, §7.2; zk-pqc-formal-security.md §2.3

---

## Blindspot class 6: "Formally verified" is a coverage table, not a status (PQC + ZK)

**Why missed:** the **Verification Theatre** paper (ePrint 2026/192) shows a verified ML-KEM
library whose *shipped* NEON backend had zero proofs and a real platform-dependent output
failure. Marketing says "formally verified"; the admitted/unverified surface is where the bugs
were.

**Detection signals:**
- Per-module proof-status files (libcrux's `verification_status.md` is the model of honesty:
  "admitted modules: ind_cpa (0/21), sampling (0/5), matrix (0/5), all Neon code (0 verified)")
- Which backends/compilers/builds are in scope (Nativity/CBMC prove selected artifacts, not
  all compilers/flags)
- The consistent uncovered properties across every 2026 project: **leakage/constant-time,
  build reproducibility, and the extraction gap**

**First checks:**
- Demand the per-module proof-status file
- Test the *unproven* surface — admitted modules, Neon code, timing (Apple tests, doesn't
  prove; libcrux inspects)
- Distinguish CAVP algorithm certificates from CMVP module certificates

**Source:** zk-pqc-formal-security.md §8.2, post-quantum-cryptography.md §3.3

---

## Blindspot class 7: Constant-time regressions from new toolchains (PQC implementation)

**Why missed:** even "clean" constant-time C stops being constant-time under new compilers.
The clang 23.1.2 Falcon `BerExp` bitmask→`bltz` lowering (liboqs #2800) is the clearest
recent example.

**Detection signals:**
- `mlkem-native`/`mldsa-native` prove timing only for AArch64/x86_64 assembly — other
  backends, and power/EM/faults, are explicitly out of scope (SOUNDNESS.md)
- Compiler version changes (-O2/-O3/-Os/-Oz), new clang/gcc versions
- Masked implementations that still leak (FO-Calypse defeats 7-share Keccak masking in ~50 runs)

**First checks:**
- Re-run Valgrind/cert-oracle-style tests against every compiler version you audit
- **Fault injection**: VU#234332 (Rowhammer in Kyber/Dilithium keygen, seconds-to-key),
  laserFI RNG-pointer corruption in PQM4/LibOQS/PQClean/**WolfSSL**, clock-glitch one-fault
  ML-KEM keygen recovery (4.07%/trial)
- On any embedded/IoT/OT target running PQC, fault and side-channel testing is table stakes

**Source:** post-quantum-cryptography.md §2.2, §2.3, §7.3

---

## Blindspot class 8: The authentication frontier (PQC migration)

**Why missed:** key exchange is migrated (TLS 1.3 hybrid KEX default-on across
Chrome/Apple/OpenSSL 3.5/BoringSSL/Cloudflare), but **no public website can get a PQ
certificate** (CA/B BR 2.3.2 still RSA/ECDSA-only; SC-106 dead; MTCs land 2027). The auth
gap is where the bugs are.

**Detection signals:**
- Hybrid-group negotiation and fallback logic (offer *only* the hybrid to see whether the
  classical fallback hides a missing group — `openssl s_client -groups X25519MLKEM768`)
- The **1,216-byte ClientHello** against middleboxes, load balancers, WAFs and broken TLS
  parsers (tldr.fail; Apple's legacy-server warnings)
- SSH host-key authentication still classical even on OpenSSH 10.6 (KEX is PQ,
  `ssh-mldsa44-ed25519` is new and its keys must be regenerated — state/key-format bugs likely)
- Messaging apps where PQ key agreement pairs with classical identity keys (Signal SPQR,
  iMessage PQ3, WhatsApp's new E2E layer) — authentication/forgery (TNFL) is unaddressed

**First checks:**
- Test the classical fallback path explicitly
- Test large-ClientHello handling against every intermediary
- Audit the identity/authentication layer separately from the key-exchange layer

**Source:** post-quantum-cryptography.md §4.1, §4.4, §7.2

---

## Blindspot class 9: BN254 / classical curve breaks (ZK + quantum)

**Why missed:** curve/assumption-specific *classical* cryptanalysis produces same-day,
high-impact findings. The 6 Dec 2026 EF warning (BN254 insecure "including against classical,
non-quantum attackers") created an immediate, actionable target class.

**Detection signals:**
- Every SNARK/zk system, mixer, and privacy protocol on **BN254** (Tornado Cash, RAILGUN,
  Privacy Pools, rollup verifiers)
- The **wrapper problem**: many rollups prove with a STARK and wrap it in a small BN254 proof
  for cheap Ethereum verification — "That wrapper is the part that still needs upgrading"
  (SP1's Groth16-wrap pattern)
- Whether the BN254 *scalar field* is baked into circuits via Poseidon/Baby Jubjub/Grumpkin —
  migrating the proof system without migrating the field is half a fix

**First checks:**
- Inventory which proof system verifies on-chain and on which curve
- Check whether a *hash-based wrapper* actually provides ZK or just succinctness
- **Don't sell "HNDL on Bitcoin"** — the consensus is signatures aren't HNDL-vulnerable and
  public data isn't retroactively exposed. But **do** hunt privacy protocols where HNDL is
  documented (Zcash ZIP 2005 admits it)

**Source:** zk-pqc-formal-security.md §8.1, quantum-threats-to-blockchains.md §8.6

---

## Blindspot class 10: MPC/FHE implementations are actively exploitable (ZK-adjacent)

**Why missed:** three 2025–2026 results should change engagement scope. MPC/FHE are
under-audited and the attacks work in *evaluated releases*.

**Detection signals:**
- **SPDZ-family MAC-key-consistency attacks** working in evaluated releases of
  MP-SPDZ/SCALE-MAMBA/FANNG-MPC (Off-Key, Rushing at SPDZ)
- **Batched consistency-check leaks** in Trident/Fantastic Four/SWIFT/Quad with a working
  attack chain through MP-SPDZ and HPMPC (EUROCRYPT 2026)
- **FHE integrity attacks**: GlitchFHE fault injection; HERTA's 21 silent-wrong-result bugs
  in Concrete/HEIR/HELayers (16 compute *wrong results without crashing*)
- **SCALE-MAMBA unmaintained since 2022** — any production use is itself a finding

**First checks:**
- Check framework versions against these papers
- Test multi-threaded/concurrent MAC usage
- Treat GPU/backend retargeting as an untrusted transformation
- HERTA's lesson: backend retargeting "render[s] reference audits obsolete"

**Source:** zk-pqc-formal-security.md §8.4

---

## Blindspot class 11: AI-assisted cryptanalysis is a demonstrated attack path (PQC)

**Why missed:** the threat model changed in December 2026. A half-strength key recovery
against a NIST round-3 candidate (HAWK) cost ~60 analyst-hours and ~$100k of API spend.
Frontier labs have *undisclosed* findings against classical crypto.

**Detection signals:**
- **HAWK precedent**: Claude Mythos cut HAWK-512 from 2¹⁵⁰ → 2¹⁰⁸, HAWK-256 demonstrated
  2³⁸ (key recovered in ~3h42m on a 96-core server). HAWK withdrew 29 Jul 2026.
- **Anthropic lattice papers** (30 Nov 2026): asymptotic quantum attacks on Module-LWE (the
  ML-KEM/ML-DSA assumption) — "galactic," not practical, but CIRG says "reasonable to expect
  the attack will be improved"
- **Structured-lattice monoculture**: NIST's primary KEM+signature standards share one
  assumption family — a strategic single point of failure
- **Undisclosed classical-crypto discoveries** (Anthropic + OpenAI, 5 Dec 2026) moved
  Microsoft, BSI and NIST within two weeks

**First checks:**
- Treat "ML-KEM/ML-DSA are unconditionally safe" as a falsifiable claim, not a given
- Watch for the revised NIST deprecation timeline (promised 3 Dec 2026)
- Expect AI-discovered breaks of *candidates* (HAWK precedent) and of *implementations*
- For the 7th NIST PQC conference (2027): assume AI-assisted cryptanalysis is in the room

**Source:** post-quantum-cryptography.md §3.2, §7.1

---

## Blindspot class 12: Crypto-agility is the audit deliverable (PQC)

**Why missed:** the goal is *swapping algorithms without rewrites*, not PQC adoption per se.
Most organizations still don't know where all their public keys are.

**Detection signals:**
- Hardcoded algorithm assumptions in TLS stacks and middleboxes
- FIPS-validated modules pinning exact versions
- Firmware/roots of trust that cannot be updated post-acquisition (NSA: "may be difficult or
  impossible to update after acquisition")
- Certificate chains and CT logs that don't yet accept PQ signatures
- Hybrid constructions whose "either/or" security depends on correct combination (SP 800-227)

**First checks:**
- Inventory every public-key use (NSA's Dec 2 advisory actions are the checklist)
- Test whether a KEM/signature can be swapped by configuration (rosettaquantum's
  HQC-as-agility-test idea)
- Flag burned-in roots of trust and unpatchable equipment
- Android 17's ML-DSA-in-AVB is the reference for what good looks like

**Source:** post-quantum-cryptography.md §4.7, §7.4

---

## Mapping to the hunt toolchain

These 12 blindspot classes extend the existing 14 in `blindspot-patterns.md`. The highest
value for current hunts:

| Class | Hunt relevance | Action |
|---|---|---|
| 1. Migration-implementation bugs | **High** — any chain/protocol mid-PQ-migration | Hunt the new sig-verification code paths |
| 2. `ecrecover` assumption | **High** — any EVM protocol with migratable accounts | Grep for `ecrecover`, audit sig-based access control |
| 3. Stateful-scheme misuse | **Medium** — wallets/multisig integrating XMSS/SHRINCS | Review state-loss recovery design |
| 4. Translators are the TCB | **Medium** — any "formally verified" target | Differential-test extraction; verify the artifact |
| 5. Spec is the vulnerability | **High** — any FV-claimed target | Review Lean statements; check `#print axioms` |
| 6. Coverage table, not status | **High** — any "formally verified" claim | Demand per-module proof-status; test unproven surface |
| 7. Constant-time regressions | **Medium** — embedded/IoT/OT running PQC | Re-run timing tests per compiler; fault injection |
| 8. Authentication frontier | **High** — any TLS/SSH/messaging target | Test classical fallback; large-ClientHello; identity layer |
| 9. BN254 / classical curve breaks | **High** — any ZK/privacy/rollup target | Inventory proof system + curve; check wrappers |
| 10. MPC/FHE exploitable | **Medium** — any MPC/FHE target | Check framework versions; test concurrent MAC usage |
| 11. AI-assisted cryptanalysis | **Context** — threat-model update | Treat lattice safety as falsifiable; watch NIST timeline |
| 12. Crypto-agility | **Medium** — any crypto-heavy target | Inventory public keys; test algorithm swap |

**Framing rule (from quantum-threats-to-blockchains.md §8):** "Bitcoin/Ethereum is vulnerable
to quantum computers" is **not a vulnerability** — it is an accepted, dated, actively-managed
future risk. Reporting it as a bug wastes a submission. What *is* reportable lives in the
seams the migration creates: classes 1–12 above.

---

## The synthesis pattern (one paragraph)

Across all four fields, the recurring architecture is: **hash-based / post-quantum
constructions for forward security + formally verified reference implementations + a shared
proof language (Lean/Coq/EasyCrypt), with the trust boundary pushed to (a) specs, (b)
translation/extraction gaps, (c) parameter choices, and (d) the migration seams themselves.**
The offsec researcher's durable skill is not writing tactics or breaking math — it is
**reading specifications critically, auditing trust boundaries and translation tooling,
differential-testing models against production, and hunting the deltas between "what is
promised" and "what is deployed."** The next incident post-mortems will ask: *which circle was
the bug in — the model, the translation, or the bytes?*