# Post-Quantum Cryptography: State of the Art — December 2026

**Research date:** 26 December 2026. All status claims verified against primary sources
(NIST, IANA, RFCs, vendor release notes, agency advisories) where possible; third-party
trackers labelled as secondary. This period is unusually eventful: 2026 produced two
AI-discovered cryptanalysis results, a US government "move now" directive, and the
largest observed crypto-migration event in Bitcoin's history.

---

## 1. NIST PQC Standards

### 1.1 The three final standards (FIPS 203/204/205)

Published **13 August 2024**, effective **14 August 2024**:

| FIPS | Algorithm | Derived from | Type | Parameter sets |
|---|---|---|---|---|
| [FIPS 203](https://csrc.nist.gov/pubs/fips/203/final) | **ML-KEM** | CRYSTALS-Kyber | KEM | ML-KEM-512 / -768 / -1024 |
| [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final) | **ML-DSA** | CRYSTALS-Dilithium | Digital signature | ML-DSA-44 / -65 / -87 |
| [FIPS 205](https://nvlpubs.nist.gov/nistpubs/FIPS/NIST.FIPS.205.pdf) | **SLH-DSA** | SPHINCS+ | Stateless hash-based signature | 12 sets |

**ML-KEM sizes**: encapsulation key 800/1184/1568 B, decapsulation key 1632/2400/3168 B,
ciphertext 768/1088/1568 B, shared secret 32 B. **NIST recommends ML-KEM-768 as the default.**

**ML-DSA sizes**: private 2560/4032/4896 B, public 1312/1952/2592 B, signature
2420/3309/4627 B. Categories 2/3/5.

**SLH-DSA**: signature sizes from 7,856 B (128s) to 49,856 B (256f); public keys 32/48/64 B.

**Errata status:** FIPS 203 carries a planning note dated 17 November 2025 (two cosmetic
items, existing KATs/ACVP vectors stay valid); FIPS 204 carries a planning note dated
31 July 2026 (~12 minor items); FIPS 205 has no errata. No revision issued; August 2024
editions still in force.

### 1.2 FIPS 206 (FN-DSA / Falcon) — still unpublished, schedule slipped again

- Falcon selected July 2022; NIST named the standard **FN-DSA** in August 2024.
- **As of December 2026, FIPS 206 has not been published — not even an initial public draft.**
- **28 September 2026**: NIST's FIPS 206 team proposed a revised plan — one signing
  procedure, specified in **fixed-point arithmetic** (the floating-point signing path was
  the sticking point).
- Practical consequence: **ML-DSA and SLH-DSA remain the only approved general-purpose PQC
  signatures**; Falcon-based code is not FIPS-approvable yet.

### 1.3 HQC — selected, FIPS 207 still draft-less

- **HQC (Hamming Quasi-Cyclic)** selected for standardization **11 March 2025** as the
  **second KEM / backup to ML-KEM** in case lattice crypto weakens.
- **As of 15 December 2026: zero published drafts of FIPS 207**, 21 months after selection.
- Cost: HQC key exchanges are **4.3×–6.9× the bytes of ML-KEM**.

### 1.4 Additional digital signatures process — and the HAWK withdrawal

- **Round 3 announced 14 May 2026**: FAEST, HAWK, MAYO, MQOM, QR-UOV, SDitH, SNOVA, SQIsign, UOV.
- **HAWK withdrew 29 July 2026** after the Anthropic AI-discovered attack (§3.2), leaving
  **eight** round-3 candidates.

### 1.5 FIPS 140-3 / CMVP validation status

NIST approved ML-KEM for FIPS 140-3 modules in **September 2025**. Validated modules
listing PQC algorithms: Thales Luna T7 (#5450), Crypto4A QASM (#5497), Marvell
LiquidSecurity 2 (#5588), OpenSSL FIPS Provider 3.5.9 (#5586), Go Cryptographic Module
(#5581), AWS-LC FIPS 4.0 (#5595/#5596), Chainguard FIPS Provider (#5523).

Adoption is still thin: **~1–5% of active FIPS 140-3 certificates** list a PQC algorithm.
**Distinguish algorithm (CAVP) certificates from module certificates.**

---

## 2. PQC Implementation Security

### 2.1 The ecosystem reorganized in 2026

**liboqs (Open Quantum Safe)** — research library, README still says do not rely on it in
production. Key releases: 0.14.0 (Jul 2025, HQC secret-dependent branching fix), 0.15.0
(Nov 2025, removed all Dilithium), 0.16.0 (Jul 2026, removed SPHINCS+, mldsa-native
default), **0.17.0 (9 Dec 2026, Classic McEliece default OFF** citing cryptanalysis + BSI
+ no upstream maintenance).

**PQClean is retired** (archived read-only, Aug 2026). Successors: the **PQ Code Package**
organization — **mlkem-native** and **mldsa-native** (both v2.1.0, 26 Nov 2026).
Verification stack: **CBMC** proofs + **HOL Light + s2n-bignum** proofs of functional
correctness, memory safety and **secret-independent timing** for AArch64/x86_64 assembly;
proofs largely LLM-written. **Scope limits (SOUNDNESS.md): timing-only; power/EM,
speculative execution and fault injection explicitly out of scope.**

**oqs-provider (OpenSSL 3+ provider)** — 0.12.0 (8 Oct 2026). Key architectural change:
**on OpenSSL ≥3.5, oqs-provider disables any algorithm OpenSSL's default provider already
implements** (ML-KEM, ML-DSA, SLH-DSA, and the three native hybrids).

**BoringSSL** — 9 July 2026: "ssl: Support ML-KEM by default" — `kDefaultSupportedGroupIds`
now starts with `SSL_GROUP_X25519_MLKEM768`. New **fips202205** and **fips202609**
compliance profiles.

**OpenSSL** — 3.5.0 (8 Apr 2025, LTS to 2030) first release with ML-KEM/ML-DSA/SLH-DSA in
the default *and* FIPS providers; default TLS supported-groups list now includes and prefers
hybrid PQC KEM groups.

### 2.2 Side-channel landscape (2025–2026)

The academic picture: **masking/shuffling countermeasures are being steadily defeated**,
and compiler behavior is a live threat:

- **SHIFT SNARE** (Journal of Cryptographic Engineering, Aug 2026): **single-trace** power
  attack on Falcon's discrete Gaussian sampling in keygen; full secret key from an ARM
  Cortex-M4 with as few as **10 profiling traces**.
- **"How Strong is the FO-Calypse, Really?"** (TCHES, Sep 2026): Plaintext-Checking Oracle
  attacks against **masked Keccak** implementations of ML-KEM — high accuracy up to **7
  shares** using ~50 ML-KEM executions.
- **Non-profiled higher-order SCA against ML-DSA/ML-KEM** (eprint 2025/1257): full key
  recovery from **700 traces (2nd-order Dilithium)**.
- **Compiler-introduced leaks**: liboqs PR #2800 (Dec 2026) — **clang 23.1.2 across
  -O2/-O3/-Os/-Oz lowers the saturation mask in Falcon's `BerExp` into `bltz`**
  (secret-dependent branch). This is the clearest recent example that *even "clean"
  constant-time C stops being constant-time under new compilers*.

### 2.3 Fault injection (2025–2026) — now includes a CERT/CC vulnerability note

- **VU#234332** (CERT/CC, ~16 Dec 2026): **Rowhammer-based fault injection in CRYSTALS-Kyber
  (FIPS 203) and CRYSTALS-Dilithium (FIPS 204) key generation** — unprivileged local code
  can flip bits during the secret-vector sampling phase. **Kyber: complete key recovery in
  seconds via linear algebra**; **Dilithium: faults reduce to an easier lattice instance**.
  This is the most significant *implementation-level* PQC vulnerability disclosure of the
  year and is a cloud/multi-tenant concern.
- **"When Randomness Isn't Random"** (eprint 2025/2009): **laser fault injection corrupting
  an RNG function pointer** deterministically compromises ML-KEM (full key + message
  recovery) and ML-DSA (signature forgery), success up to 100%, validated on **STM32H7**;
  vulnerability style confirmed in **PQM4, LibOQS, PQClean, and WolfSSL**.
- **"Mind the Faulty Keccak"** (IEEE TIFS 2025): loop-abort EMFI on Keccak; **six attacks on
  ML-KEM, five on ML-DSA covering every phase**; 89.5% injection success, then 100% attack
  success.
- **Clock-glitching on ML-KEM keygen** (eprint 2026/3527): skipping one instruction on
  STM32F303 transforms the public key → full secret via Gaussian elimination; **4.07% per
  trial, one fault per recovery, no spatial localization needed**.

**Takeaway for testers:** the standardized algorithms' math is fine; the *implementations* —
especially embedded C, masked variants, and anything compiled by a new toolchain — are the
attack surface. Fault injection has moved from "exotic lab demo" to "practical, one-fault,
seconds-to-key" across Kyber, Dilithium and Falcon.

---

## 3. Real-World PQC Attacks & Failures

### 3.1 Broken or weakened candidates

**SIKE (isogeny-based KEM)** — BROKEN by classical computers in 2022 (Castryck–Decru). An
entire family (isogenies) was eliminated in ~4 years from round-3 finalist.

**HAWK (lattice signature)** — withdrawn **29 July 2026** after an AI-discovered attack (§3.2).

**Classic McEliece (code-based KEM)** — **weakened in 2026, though not broken**:
- **August 2026**: the **GIJS distinguisher** paper cut structural attacks to **2¹¹⁴–2¹²⁴
  bit operations**; "Quasipolynomial Cryptanalysis of the McEliece Cryptosystem" (eprint
  2026/1630) showed the algebraic structure need not require exponential time.
- **BSI advisory 29 Sep/1 Oct 2026**: "Do not use Classic McEliece for new developments";
  use FrodoKEM, ML-KEM, or HQC.
- **liboqs 0.17.0 disabled it by default** (9 Dec 2026).

**No standardized algorithm has been broken.** ML-KEM, ML-DSA, SLH-DSA survived 2026 with
their standards intact.

### 3.2 The AI-cryptography shock of 2026 — the year's defining story

This is the single most important development for anyone maintaining a PQC knowledge base:

**(a) July 2026 — HAWK broken by Claude Mythos.** Anthropic published ["Discovering
cryptographic weaknesses with Claude"](https://www.anthropic.com/research/discovering-cryptographic-weaknesses)
(28 Jul 2026): a researcher with **no cryptography expertise**, working ~**60 hours** at ~
**$100,000 in API cost**, used the restricted **Claude Mythos Preview** model to improve the
best-known attack on HAWK — cutting its effective key strength in half. **HAWK-512: 2¹⁵⁰ →
2¹⁰⁸; HAWK-1024: 2²⁸⁸ → 2¹⁸²; HAWK-256: expected 2⁶⁴ → demonstrated 2³⁸**, with working
code recovering a HAWK-256 secret key end-to-end in **~3 h 42 min on a 96-core server**.
Does **not** transfer to Falcon. **HAWK withdrew 29 Jul 2026.**

**(b) 30 November 2026 — Anthropic's lattice papers (theoretical, ML-KEM/ML-DSA).**
Anthropic released **four papers with machine-checked Lean 4 formalization** (132 main
theorem statements), discovered by an internal research Claude model:
1. **"Galactic quasi-polynomial quantum algorithms for integral and module lattices"** (283
   pp.): quantum algorithm approximating SVP/SIVP/CVP within O(kn) for module lattices;
   solves random search **Module-LWE** (the ML-KEM/ML-DSA assumption). Bounds are
   **asymptotic ("galactic")** — "not practical for the parameter sets of ML-KEM and ML-DSA."
- **CIRG** (21 cryptographers) assessment: applied to ML-KEM-512/ML-DSA-44 the attack
  "requires vastly more computation than the best previously known attacks"; even **2¹⁰⁰⁰
  quantum operations fall far below its cost**. Caveat: "It is reasonable to expect that the
  attack will be improved in the near future."
- UK **NCSC**, France's **ANSSI**, **Trail of Bits**, **Cloudflare** all judged it no
  practical threat by 1 Dec. **CSA research note** flags the strategic risk that NIST's
  primary KEM+signature standards share one assumption family ("structured-lattice
  monoculture").

**(c) 2 December 2026 — US government "move now" directive + undisclosed classical-crypto
discoveries.** The NSA, CISA and ONCD issued a [joint statement](https://www.cisa.gov/news-events/news/joint-statement-recent-advances-cryptographic-and-cybersecurity-capabilities):
frontier "SI" (super-intelligence/AI) models "have demonstrated the capability to solve some
of the most complex and previously unsolved problems in the field of mathematics"; American
SI companies "have disclosed discoveries that impact the security of some cryptography
currently in use." NSA advisory PP-26-4956 tells NSS owners to **"immediately accelerate"**
the CNSA 2.0 transition. NSA: **"Adversaries are already collecting encrypted information to
decrypt once the capabilities become available."**
- The **discoveries themselves are not public**: on **5 Dec 2026** Anthropic and OpenAI
  issued a joint statement: "researchers at Anthropic and OpenAI separately found weaknesses
  in some of the cryptography that protects the internet. The weaknesses are in the
  underlying mathematics and have always existed. These findings do not affect NIST's
  post-quantum standards." They are "aggressively bringing forward the migration of our own
  systems… to the first half of 2027."
- **NIST responded 3 Dec 2026**: "remains confident in the security of our post-quantum
  cryptography standards," but will "soon release **a revised and more aggressive
  deprecation timeline**."
- **Microsoft 18 Dec 2026**: accelerating critical products to hybrid cryptography **from
  2029 to end of 2027**; joining the **Linux Foundation Post-Quantum Cryptography Alliance**.

**Net assessment:** no deployed system is broken. But the *credibility gap* shifted: for the
first time, a restricted AI model produced (i) a half-strength key recovery against a NIST
round-3 candidate in 60 hours for $100k, (ii) asymptotic quantum attacks on the structured
lattices underpinning *both* standardized lattice standards, and (iii) undisclosed weaknesses
in classical crypto found independently by two frontier labs. Every authority that had said
"2030s" now says "sooner, and we may need to say so again."

### 3.3 Implementation vulnerabilities found in the wild

- **liboqs**: secret-dependent branching in HQC (fixed 0.14.0); uninitialized pointer deref
  and XMSS OOB read (fixed 0.16.0); Falcon `clean` bitmask lowered to a secret-dependent
  branch by clang 23 (open fix #2800).
- **AWS-LC**: the v2.1 import review found that `CONSTANT_TIME_VALIDATION=1` builds silently
  failed to enable Valgrind annotations due to include order — a supply-chain-class bug in a
  FIPS-validated library's *test harness*.
- **VU#234332** Rowhammer fault injection affects Kyber/Dilithium keygen in any shared-memory
  environment.
- **LaserFI RNG-pointer attacks** confirmed present in PQM4, LibOQS, PQClean, **WolfSSL**.
- **XMSS state management** remains a structural risk class: state rollback/reuse breaks
  security. LMS is now in FIPS 140-3 modules and CNSA 2.0 firmware signing.

### 3.4 Harvest-now-decrypt-later: what's actually evidenced

- **Europol + UC3M report "Harvest now, decrypt later"** (7 Oct 2026): key finding **"The
  HNDL threat is real"**; but **"no clear evidence that this technique is being systematically
  exploited at scale"**; points to nation-state espionage and ransomware groups (REvil, Clop).
- **NSA**: "Adversaries are already collecting encrypted information to decrypt once the
  capabilities become available." NSA also coins **TNFL — "Trust Now, Forge Later"**
  (signature forgery after quantum capability arrives).
- **Salt Typhoon** (CISA/NSA/FBI joint advisory): Chinese state-sponsored actors compromised
  telecom backbone routers in dozens of countries, enabled traffic mirroring. This is
  **demonstrated bulk-collection capability**; the quantum-decryption *intent* is inference.
- Honest summary: no public case of a named adversary storing traffic *for quantum
  decryption*; plan for HNDL as risk, not incident.

---

## 4. PQC Migration

### 4.1 TLS 1.3 + PQC

- **RFC 10024** "Post-Quantum Traditional (PQ/T) Hybrid Key Agreement Mechanisms for TLS 1.3"
  — Proposed Standard, published **10 August 2026**:
  - **X25519MLKEM768 = 4588 (0x11EC), the only group marked Recommended: Y**
  - **Despite the name, the ML-KEM part comes first in the wire bytes**; client key share
    **1,216 bytes**, server **1,120 bytes**.
- **The ClientHello-size problem**: the hybrid group makes ClientHello large enough to break
  middleboxes and broken servers; BoringSSL's own commit points to **https://tldr.fail/**;
  Apple warns iOS 26 devices "may fail to connect to some legacy servers."

**Deployment status (key exchange), Dec 2026:**

| Client/stack | Status |
|---|---|
| Chrome 131+ | X25519MLKEM768 default |
| Apple iOS 26 / macOS Tahoe 26 | **X25519MLKEM768 default in URLSession + Network.framework** |
| OpenSSL 3.5+ | hybrid preferred by default |
| Go 1.24+ | supports X25519MLKEM768 |
| BoringSSL | default-first since tag 0.260713.0 |
| Cloudflare edge | default since 2022; **73% of browser-generated connections to Cloudflare are PQ-encrypted** |
| Google endpoints | google.com, *.googleapis.com ML-KEM hybrid |

### 4.2 Messaging

| System | Key establishment | Ongoing ratchet | Authentication | Status |
|---|---|---|---|---|
| **Signal** | **PQXDH** since 19 Sep 2023 | **SPQR (Sparse Post-Quantum Ratchet)**, ML-KEM-768, announced 2 Oct 2025; libsignal v0.92.0 forces SPQR for new sessions | Still classical | Deployed |
| **iMessage (PQ3)** | Kyber-1024 + ECDH P-256 | Kyber-768 ratchet ~every 50 messages | ECDSA P-256 | Deployed from iOS 17.4 |
| **WhatsApp** | Transport-layer hybrid PQ in production; **E2E hybrid PQ rollout began 21 Dec 2026** | Not specified | Classical Curve25519 identity keys | Rolling out |
| **RCS (E2EE)** | MLS (RFC 9420); only classical cipher suites | classical | ECDSA P-256/P-384 | Beta; **no PQ statement** |

Note the common gap: **all three still authenticate with classical ECDSA/Ed25519** — PQ key
agreement without PQ authentication leaves the identity layer quantum-vulnerable (TNFL).

### 4.3 Cloudflare / Google / Microsoft / Apple program-level moves

- **Cloudflare — "Project Quantum Leap" (3 Dec 2026)**: fully post-quantum by **end of 2027**,
  accelerated from 2029. **Reissuing 100M+ P-256 certificates early, finishing by 15 Jan 2027.**
- **Google**: migration timeline **2029**; **Android 17 (Mar 2026)**: NIST ML-DSA in Android
  Verified Boot, hardware-backed ML-DSA keys in Keystore; **Chrome (3 Dec 2026)**: intends to
  **stop trusting CA keys using ECDSA P-256 from 15 March 2027**; building **Merkle Tree
  Certificates**.
- **Microsoft**: end-2027 hybrid target; **Windows will reject certificates issued by P-256
  CAs from 23 Feb 2027**.
- **Apple**: iOS 26 TLS default; **MTC policy announced 21 Sep 2026**.

### 4.4 Certificates and CAs: the signature gap

The hard truth of Dec 2026: **key exchange is migrating; authentication is not.** No public
website can obtain a PQ certificate.

- **CA/Browser Forum Baseline Requirements v2.3.2 (3 Dec 2026)** §6.1.5 still permits **only
  RSA ≥2048 and ECDSA P-256/P-384/P-521** for TLS server certificates.
- **S/MIME is the exception**: ballot **SMC013** adopted 22 Aug 2025 → allows **ML-DSA-44/65/87
  and ML-KEM** certificates for email.
- **Ballot SC-106 "Allow ML-DSA"** for TLS server certificates was **closed unmerged on
  21 Oct 2026**.
- **Merkle Tree Certificates (MTCs)** are now the consensus path for public-web PQ signatures;
  **Let's Encrypt targeting MTC GA early February 2027**.
- **The P-256 CA sunset**: Chrome 15 Mar 2027, Windows 23 Feb 2027 — the nearest-term forced
  PKI change most operators will actually feel.

### 4.5 SSH

- **OpenSSH**: PQ key exchange default since **9.0** with `sntrup761x25519-sha512`; **10.0**
  made `mlkem768x25519-sha256` the **default key agreement**; **10.6** added
  `ssh-mldsa44-ed25519` in default accepted signature lists. `ssh-keygen` still creates
  classical Ed25519 keys by default — **KEX is PQ, host-key authentication is not**.
- **GitHub's SSH service activated ML-KEM 14 Oct 2026**.

### 4.6 Regulatory deadlines (the migration clock)

| Authority | Instrument | Dates |
|---|---|---|
| US federal | **EO 14412** + **OMB M-26-15** (Jun 2026) | PQC **key establishment by 31 Dec 2030**, **signatures by 31 Dec 2031** |
| NIST | **IR 8547** (final 27 Oct 2026) | Quantum-vulnerable PKC **deprecated after 2030, disallowed after 2035** |
| NSA | **CNSA 2.0 / CNSSP 15** | **1 Jan 2027**: required in all new NSS acquisitions; **31 Dec 2030**: phase out; **31 Dec 2031**: mandated |
| Germany BSI | TR-02102-1 | No Classic McEliece for new designs; 4 Dec 2026: accelerate due to AI |
| Corporate | Google 2029; Cloudflare end-2027; Microsoft end-2027; OpenAI & Anthropic H1 2027 | |

### 4.7 The crypto-agility problem

- **NIST CSWP 39-upd1** (final 29 Jun 2026): defines crypto agility as "the capabilities
  needed to replace and adapt cryptographic algorithms… while preserving security and ongoing
  operations"; proposes a maturity model.
- **Linux Foundation Post-Quantum Cryptography Alliance (PQCA)**: Microsoft joined 18 Dec
  2026; goal is standards letting organizations "replace encryption algorithms without
  rewriting applications."
- **Why agility is hard in practice**: hardcoded algorithm assumptions in TLS stacks and
  middleboxes (the 1,216-byte ClientHello breaking legacy parsers); FIPS-validated modules
  pinning exact versions; firmware/roots of trust that cannot be updated post-acquisition;
  and the sheer inventory problem.

---

## 5. Quantum Threat Timeline

### 5.1 Vocabulary

- **Physical ("noisy") qubit** vs **Logical qubit** (encoded across many physical qubits via
  quantum error correction). Google's **Willow** (105 qubits, Dec 2024) demonstrated the
  first **below-threshold** surface-code QEC.
- **QC vs CRQC**: a "quantum computer" is any machine; a **CRQC (cryptographically relevant
  quantum computer)** is one that can run Shor's algorithm at cryptographic scale.
- **Y2Q / Q-Day**: "Years to Quantum"; the **Y2Q clock** (CSA's April 14, 2030 date) is an
  awareness device, not a forecast.
- **"Y-ZQ"**: could not be found in any authoritative source — not established terminology.
- **Mosca's inequality**: migrate when **X + Y < Z**, where X = years your data must stay
  secret, Y = years until the quantum threat, Z = years of security your algorithm provides.

### 5.2 Resource estimates for breaking RSA/ECC (they keep falling)

| Estimate | Physical qubits | Logical qubits | Time |
|---|---|---|---|
| Gidney + Ekerå 2019 | **20 million** | ~6,144 | ~8 hours |
| **Gidney 2025** | **897,864 (<1 million)** | **1,399** | **~4.96 days expected** |

The 2025 paper cut qubits 20× via approximate residue arithmetic, **yoked surface codes**
and **magic state cultivation** (~6.5 billion Toffoli gates).

### 5.3 Hardware progress (2025–2026)

- **Google Willow** (105 qubits, Dec 2024): below-threshold surface code.
- **Jul 2026**: reinforcement-learning QEC control (Nature) — 3.5× logical stability
  improvement.
- **Oct 2026**: **magic state cultivation demonstrated in practice** (Science) — 40× error
  reduction, T-state logical fidelity 99.99%. This is the exact technique Gidney's 2025 RSA
  estimate depends on.

### 5.4 Expert forecasts (the consensus moved in 2025–2026)

- **Global Risk Institute Quantum Threat Timeline Report 2025** (26 experts): CRQC **"quite
  possible (28–49%) within the next 10 years, and likely (51–70%) in the next 15"**;
  describes **"a notable acceleration… compared to the past few years."**
- **GAO-27-108740** (Oct 2026): most experts say CRQC eventually, possibly as soon as the
  2030s; >50% by 2040.
- **Metaculus**: median for factoring the **RSA-2048 challenge number: December 2032**.
- Individuals: **Craig Gidney**: CRQC within years "possible (>10%), not likely (>50%)";
  **Scott Aaronson**: "ought to be possible by around 2029."
- **Corporate risk decisions** (not forecasts): Google 2029; Cloudflare end-2027; Microsoft
  end-2027; OpenAI + Anthropic H1 2027.

---

## 6. PQC for Blockchains

### 6.1 The secp256k1/ECDSA quantum problem

Bitcoin Optech: ["ECDSA public keys used in Bitcoin are vulnerable to a factorization attack
using Shor's algorithm… Quantum-resistant alternatives… involve much larger key and signature
sizes, so most developers seem to prefer to delay upgrading until it's necessary."](https://bitcoinops.org/en/topics/quantum-resistance)

**The exposure mechanism is address reuse + always-visible key types.** P2PKH/P2WPKH/P2SH/P2WSH
hide the pubkey behind HASH160 *until first spend*; P2PK, bare multisig and **Taproot (P2TR)
expose the key at creation by design**.

**Exposure statistics (Dec 2026, multiple independent counts):**

| Source | Figure | Detail |
|---|---|---|
| Chainalysis (11 Dec 2026) | **>$30B moved out of quantum-vulnerable addresses in ~1 week** | Triggered by NSA's 2 Dec call |
| bitcoindatalabs (30 Nov 2026) | **7.24M BTC (35.96%) EXPOSED_AT_REST** | 73.3% in *reused hash-based formats* |
| ChainQuery (20 Dec 2026) | **5,623,418 BTC (~27.9%)** at risk | Always-exposed 1.86M + reuse-exposed 3.76M |
| TheChainObserver | **9.25% of newly created BTC exposed at creation** | P2TR/P2PK/multisig |

### 6.2 Bitcoin: the December 2026 acceleration

Bitcoin's PQ effort jumped from "draft BIPs exist" to "nine developers committing to proposals
by end of January 2027" in one week:

- **BIP 360 "Pay-to-Merkle-Root" (P2MR)** — a Taproot-like output type **without key-path
  spend**, so no public key is exposed on-chain until spent.
- **BIP 361 "Post Quantum Migration and Legacy Signature Sunset"** — a pre-announced deadline
  after which old ECDSA/Schnorr spends need a quantum-safe "rescue proof."
- **No numbered PQ-signature BIP yet.** Drafts: **SHRINCS** (SHA-256-based hash-based
  signatures), a post-quantum address format using ML-DSA-65.
- **7 Dec 2026: Antoine Poinsot** posted "Design for a Bitcoin cryptography upgrade": a Merkle
  tree of Tapscript-like scripts with **PQC leaves** (SHRINCS, or hybrid SHRINCS+P-521) and
  **ECC leaves** (P-521).
- **3 Dec 2026: joint developer statement** (nine signatories): "the discoveries referred to
  by the US government on December 2nd… raise the priority of this work."
- **Un-migratable coins**: P2PK coins (1.69M BTC, incl. Satoshi's ~1.1M) have **no known
  rescue** under BIP-361 as drafted.

### 6.3 Ethereum: the PQAI program

Ethereum is running the most structured migration of any major chain, under **"quantum-proof,
AI-proof and future-proof"** ([pq.ethereum.org](https://pq.ethereum.org/)):

- **Target: H1 2027** for a post-quantum base layer.
- **PQAI #0**: three parts — consensus (validators sign with **hash-based keys**), user
  accounts (wallet migration path), data (**hash-based commitments** for blobs). "This
  upgrade is harder than the Merge, and we have less time."
- **PQAI #1**: **Keccak-256 recommended as the single hash** for Ethereum's HBC.
- **Fork sequence**: **Hegotá** (mid-2027 estimate; EF favors Q1 2027 mainnet) — leanXMSS
  registrations, **leanSPHINCS frame**, offchain leanVM proofs; **Frame Transactions
  (EIP-8141)** let accounts use new signature schemes via account abstraction.
- **leanVM**: a minimal zkVM aggregating hash-based signatures — code freeze → formal
  verification → external audits → **end of July 2027**.

### 6.4 Other chains (status as of mid/late Dec 2026)

| Chain | Today's sigs | PQ status | Target |
|---|---|---|---|
| **Algorand** | Ed25519 default | **The most-deployed PQ chain**: native Falcon-1024 accounts live since Aug 2026; FNet upgraded 24 Dec 2026 with ML-DSA + Falcon-512 | Broad quantum resilience **end of 2027** |
| **QRL** | **XMSS since genesis, June 2018** | The original PQ chain; QRL 2.0 Testnet V2 launched 31 Mar 2026 with ML-DSA-87 | QRL 2.0 mainnet: TBD |
| **Solana** | Ed25519 | **PQ Working Group announced 9 Dec 2026**; targets pulled forward: PQ asset security + consensus safety both **Feb 2027** | Edgenet test cluster since 17 Dec 2026 |
| **Cardano** | Ed25519 | **CIP-0206** (Quantova) ML-DSA + SLH-DSA Plutus builtins merged "Proposed" 8 Dec 2026; IOG's CIP #1371 "Post-Quantum Technical Migration Roadmap" opened 16 Dec 2026 | Emergency plan H1 2027, rest Dec 2029 |
| **Sui** | Ed25519, secp256k1 | **ML-DSA-65 opt-in**; SLH-DSA vaults targeted 2026 | No dates confirmed |
| **Stellar** | Ed25519 | **CAP-0087** adds ML-DSA verification host functions — **Protocol 30 activated on mainnet 23 Nov 2026** | "Quantum preparedness plan" |
| **NEAR** | Ed25519 | **ML-DSA-65 opt-in** | PQ consensus ready by **end 2027** |
| **BNB Chain** | ECDSA | ML-DSA + SLH-DSA checks for **smart accounts** on a test network since 21 Dec 2026 | Mid-to-late Jan 2027 |
| **TRON** | ECDSA | Optional Falcon/ML-DSA sigs | Q1 2027 |
| **XRP Ledger** | ECDSA default | Four schemes tried on an experimental network | Change during 2027 |

### 6.5 Common design patterns across chains

1. **No single-scheme bets**: every serious proposal pairs a lattice scheme (ML-DSA, Falcon)
   with a hash-based one (SHRINCS/SLH-DSA/leanXMSS/XMSS) — "they rest on unrelated problems."
2. **Migration paths, not end states**: all assume years of coexistence.
3. **Recovery for the un-migratable**: ZK proof-of-knowledge-of-seed (Solana PoKoS, Cardano),
   rescue proofs (Bitcoin BIP-361).
4. **Hybrid leaves first** — the blockchain analog of TLS hybrid KEX.
5. **Consensus is the hard part**: accounts can migrate opt-in, but validator/consensus
   signatures (BLS, VRF, KES) need fork-level changes.

---

## 7. What This Means for an Offsec Researcher

**1. The threat model changed in December 2026 — update your hunt priors.** AI-assisted
cryptanalysis is now a demonstrated, cheap attack path: a half-strength key recovery against
a NIST round-3 candidate cost ~60 analyst-hours and ~$100k of API spend (HAWK), and frontier
labs have *undisclosed* findings against classical crypto. For bug bounty/pentest work:
(a) classical-crypto assumptions (P-256 certainty, "RSA is fine") are officially degrading —
watch for the revised NIST deprecation timeline; (b) structured-lattice monoculture is a
strategic single point of failure — treat "ML-KEM/ML-DSA are unconditionally safe" as a
falsifiable claim; (c) expect AI-discovered breaks of *candidates* and of *implementations*.

**2. Key exchange is migrated; authentication is the open frontier — and that's where the
bugs are.** TLS 1.3 hybrid KEX is default-on, but **no public website can get a PQ certificate**
(CA/B BR 2.3.2 still RSA/ECDSA-only; SC-106 dead; MTCs land 2027). Concretely testable
surfaces: hybrid-group negotiation and fallback logic; the 1,216-byte ClientHello against
middleboxes, load balancers, WAFs and broken TLS parsers; SSH host-key authentication still
classical even on OpenSSH 10.6; messaging apps where PQ key agreement pairs with classical
identity keys — authentication/forgery (TNFL) is unaddressed there.

**3. PQC implementation testing is a young, rich field.** The math is standardized; the
implementations are not converged. Prioritized targets:
- **Constant-time regressions from new toolchains**: the clang 23 Falcon `BerExp` bitmask→
  `bltz` lowering shows "clean" C is not enough; re-run Valgrind/cert-oracle-style tests
  against every compiler version you audit.
- **Fault injection**: VU#234332 (Rowhammer in Kyber/Dilithium keygen, seconds-to-key),
  laserFI RNG-pointer corruption in PQM4/LibOQS/PQClean/**WolfSSL**, clock-glitch one-fault
  ML-KEM keygen recovery. On any embedded/IoT/OT target running PQC, fault and side-channel
  testing is now table stakes, and **masked implementations still leak**.
- **Stateful signatures**: LMS/XMSS are entering firmware signing (CNSA 2.0) and FIPS modules
  — state rollback/reuse bugs are a high-value class.
- **Conformance/errata**: FIPS 203/204 carry open planning notes; a vendor claiming "FIPS 203
  compliant" should be asked *which revision*. Distinguish CAVP algorithm certificates from
  CMVP module certificates.

**4. Crypto-agility is the audit deliverable, not PQC adoption.** NIST CSWP 39-upd1 and the
new Linux Foundation PQCA Alliance both frame the goal as *swapping algorithms without
rewrites*. Practically: inventory every public-key use, test whether a KEM/signature can be
swapped by configuration, and flag burned-in roots of trust and unpatchable equipment.

**5. Blockchain: exposure is measurable and migration is live.** For any crypto asset target:
compute address-reuse exposure, distinguish always-exposed (P2PK/P2TR/bare multisig — P2TR is
exposed *by design*) from reuse-exposed, and note that **stopping reuse shrinks most current
exposure without any soft fork**. Watch the concrete artifacts: Bitcoin BIP-360/361 + SHRINCS +
the January 2027 developer proposals; Ethereum Hegotá frame transactions (EIP-8141) and the
leanXMSS/leanSPHINCS/leanVM stack; Algorand's live Falcon-1024 accounts; Solana's recovery-key
registry and PoKoS.

**6. HNDL is present-tense for scoping, not for evidence.** Europol found no systematic
large-scale exploitation but says "the HNDL threat is real"; NSA says adversaries "are already
collecting"; Salt Typhoon demonstrates bulk-collection capability. For a findings report:
classify long-lived-classical-crypto exposure as a *risk with an open window*, cite Mosca's
inequality, and don't overclaim a specific adversary program.

**7. Verify, don't inherit — especially in this space.** This report leans on secondary
trackers for deployment status; re-check against NIST/IANA/RFCs/vendor release notes before
putting anything in a report or a bounty submission. The field moved fast enough in 2026 that
even "final" statuses slipped. Date-stamp every claim.

**8. Watch these threads into 2027:** NIST's promised "revised and more aggressive deprecation
timeline"; the late-January 2027 Microsoft roadmap and Bitcoin developer proposals; FIPS 206
(FN-DSA) and FIPS 207 (HQC) drafts; the CA/B Forum ClientAuth/NonBrowser WG; MTC production
endpoints (GTS Jan 2027, Let's Encrypt Feb 2027, Chrome CQRS Q3 2027); the Ethereum Hegotá/
Izar fork dates and leanVM audits; CIRG follow-up on Anthropic's lattice attack; and the 7th
NIST PQC conference (2027) where the remaining eight additional-signature round-3 candidates
will be judged — with the HAWK precedent, assume AI-assisted cryptanalysis is in the room.

---

### Appendix: key primary sources

- NIST: https://csrc.nist.gov/Projects/post-quantum-cryptography/publications · FIPS 203/204/205 · IR 8547 · CSWP 39-upd1 · SP 800-227
- NSA: https://www.nsa.gov/Resources/CNSA-Suite · Advisory PP-26-4956 · CISA/NSA/ONCD joint statement
- IETF: RFC 10024 · RFC 10042 · RFC 9881 (ML-DSA X.509)
- Anthropic: HAWK (https://www.anthropic.com/research/discovering-cryptographic-weaknesses) · Lattice papers (https://github.com/anthropics/formal-math/tree/main/lattices) · CIRG assessment (https://cirg.org/statements/1)
- Ecosystem: liboqs · PQClean (archived) · pq-code-package · oqs-provider · BoringSSL · OpenSSL 3.5 · HQC
- VULNs/faults: VU#234332 · eprints 2025/2009, 2025/2029, 2026/1448, 2026/3527, 2026/934, 2025/1257, 2025/1222, 2026/1318, 2026/1512, 2026/1630
- Messaging: Signal (SPQR, PQXDH) · Meta (WhatsApp E2E PQ)
- Deployment: Cloudflare (Project Quantum Leap) · Google · Apple · Microsoft · OpenSSH
- Timeline: GRI QTL 2025 · GAO-27-108740 · Gidney 2025 · Google Willow
- Blockchain: Bitcoin Institute · bitcoin-dev statement · Chainalysis · Ethereum (pq.ethereum.org) · Algorand · Solana · Cardano CIP · QRL
- HNDL: Europol · NSA TNFL/HNDL

**Confidence notes:** Everything in §1, §3.1–3.2, §4.6, §5.2, §5.4 and §6 is anchored to
primary or near-primary sources. Deployment-status tables combine primary vendor sources with
dated third-party trackers; tracker-only cells are marked. "Y-ZQ" could not be verified as a
real term. The undisclosed Anthropic/OpenAI classical-crypto discoveries are described strictly
per the public joint statement — no technical details exist publicly.