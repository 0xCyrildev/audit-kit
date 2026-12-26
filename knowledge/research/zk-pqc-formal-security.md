# ZK × PQC × Formal Verification — State of the Field (Late 2026)

*Research report for a security researcher's knowledge base. Compiled 2026-12-26.
All claims sourced; names/versions/dates as found in cited sources. Where a
project named in the tasking could not be verified to exist, that is flagged
explicitly rather than papered over.*

---

## 1. Post-Quantum Zero-Knowledge

### 1.1 The core taxonomy: which ZK assumptions survive Shor's algorithm

The cleanest current framing comes from a layered risk analysis ("Post-Quantum
Risk in Deployed Zero-Knowledge Architectures: A Layered Analysis," Encryptorium,
June 2026, https://encryptorium.com/downloads/encryptorium-pq-zk-risk.pdf), which
decomposes every proof system into layers (L1 arithmetization → L2 commitments →
L3 IOP/poly identities → L4 Fiat-Shamir/NIZK) and maps which layer carries the
PQ-relevant assumption:

| System | Core assumption | Quantum status of **soundness** | Quantum status of **ZK** |
|---|---|---|---|
| Groth16 (BN254/BLS12-381) | Pairings + DL (algebraic group model), trusted setup, **no Fiat-Shamir** (algebraic NIZK) | **Lost** to Shor | Kept — Groth's paper: "perfect completeness and perfect zero-knowledge" |
| PLONK / KZG-based PLONKish | Elliptic-curve pairings (KZG PCS) + trusted setup | **Lost** | Depends on system; check if ZK proof is perfect/statistical/computational |
| Halo 2 (Pallas/Vesta) | Discrete log on ordinary ECDSA-like curves, no trusted setup | **Lost** (ZIP 2005 names "Halo 2 over Vesta") | Kept — "perfect special honest-verifier zero knowledge" |
| Bulletproofs | DL alone + Pedersen commitments | **Lost** — DL-breaker "could generate acceptable range proofs for a value outside the correct range" | Kept — "commitments are perfectly hiding and Bulletproofs are perfect zero-knowledge" |
| STARKs / FRI / Ligero / Aurora / Brakedown / WHIR | Collision-resistant hashing only (random-oracle/IOP), transparent setup | **Believed to hold** with larger hash outputs (Grover 2^(n/2) preimage, BHT 2^(n/3) collision margins) | Holds where built to be ZK; carries over in QROM (Chiesa–Manohar–Spooner) |
| Lattice SNARKs (LaBRADOR, Greyhound, LatticeFold, …) | Module/Ring-SIS/LWE | **Believed to hold** | Depends on construction |

Sources: the table synthesizes https://qdaycountdown.com/are-zero-knowledge-proofs-quantum-safe
(cites Zcash ZIP 2005, Groth16, Bulletproofs papers), the Encryptorium layered
analysis, and https://arxiv.org/html/2512.13333 ("Quantum Disruption: An SOK of
How Post-Quantum Attackers Reshape Blockchain Security and Performance," Dec 2026).

**Key nuance #1 — soundness and privacy break differently.** In pairing-based
SNARKs, soundness reduces to EC/pairing assumptions and dies under Shor, "the
verifier of such a SNARK can be convinced of false statements once a CRQC is
available," while the zero-knowledge property "is often statistical or perfect
and survives a quantum adversary" (arxiv.org/html/2512.13333). For an attacker:
post-quantum, the *forgeability* risk arrives first; the *privacy* risk of
historical proofs mostly doesn't (unless the ZK property was only computationally
guaranteed).

**Key nuance #2 — hash-based ≠ automatically quantum-safe at given parameters.**
Grover and BHT speedups are handled by parameter sizing, but concrete hash-based
ZK parameters need dedicated quantum cryptanalysis. The ZK-ACE paper
(arxiv.org/html/2603.07974v3) explicitly notes STARK backends using Poseidon2 over
Mersenne-31 have "conditional" PQ security: "the collision margin is more
demanding and the concrete M31 Poseidon2 parameters require dedicated quantum
cryptanalysis to confirm the desired security level." Open research gap, audit question.

**Key nuance #3 — the wrapper problem.** Many rollups prove with a STARK and wrap
it in a small BN254 proof for cheap Ethereum verification: "That wrapper is the
part that still needs upgrading" (https://postquantumize.com/guides/post-quantum-zero-knowledge).
E.g., SP1 runs "the SP1 prover in Groth16 mode which wraps the compressed
hash-based STARK proof into a Groth16 zk-SNARK" (PRX Quantum,
https://link.aps.org/doi/10.1103/j3xf-bw18). A "quantum-safe rollup" claim must be
checked layer by layer.

### 1.2 The December 2026 inflection points (this field moved fast)

- **NSA warning, 2026-12-02**: "the NSA urged an immediate move to post-quantum
  cryptography, citing recent discoveries that weaken some cryptography already in
  use" (https://www.zcash.com/quantum).
- **Ethereum Foundation BN254 security warning, 2026-12-06**: BN254 "should be
  treated as insecure even against ordinary computers, not just future quantum
  ones" (https://blog.ethereum.org/en/2026/12/06/bn254-security-warning; analysis
  at https://blog.zksecurity.xyz/posts/migrating-from-bn254, Dec 9 2026). Justin
  Drake: "I encourage rollups and apps using BN254 proofs to upgrade to hash-based
  SNARKs in due course. To minimise contract risk, do not rush." Migration
  complexity: BN254's *scalar field* is often integral to circuits via Poseidon,
  Baby Jubjub, Grumpkin (Noir).
- **Zcash NU8 / first mainnet PQ signatures, 2026-12-17**: post-quantum
  transparent addresses live at block 3,685,000, secured by **Bonsai**, a
  hash-based signature scheme (ZIP 273 "Post-Quantum Transparent Protocol,"
  https://github.com/zcash/zips/pull/1518, merged 2026-12-09; ZIP 280 roadmap;
  https://zfnd.org/nu8-is-live-post-quantum-signatures-arrive-on-zcash-mainnet).
  Shipped 14 days after the NSA warning — first major PoW network with PQ
  signatures on mainnet. Node support: Zebra 8.0.0, `zcash_client_backend` 0.26.0.
  Next: **Ironwood** (shielded pool, ~90% of private ZEC) in-place PQ upgrade
  targeted January 2027 ("Zakura"); **Tachyon** (zk-SNARK) replaces its one
  elliptic-curve component with a hash-based one; Epoch project (Shielded Labs)
  choosing hash-based STARK vs lattice SNARK by end of Jan 2027
  (https://pqtracker.xyz/chains/zcash). ~97% of ZEC supply has a pathway to
  quantum protection. A Dec 22 2026 coordinated proposal targets a 2027-01-12 soft
  fork to pause Sapling withdrawals until PQ recovery exists.
- **Ethereum PQ plan**: target "first half of 2027 for a post-quantum Ethereum
  base layer" (set by EthLabs 2026-12-08); **Hegotá** upgrade (favored Q1 2027)
  lets accounts opt in to quantum-safe signature types via EIP-7702-style
  delegation with original-key retirement; related EIP-8479 (PQ PeerDAS)
  (https://ethereum.org/roadmap/security/quantum-resistance, https://pq.ethereum.org/plan/,
  https://pq.ethereum.org/faq). Rollups explicitly "not post-quantum on their own"
  — each L2 must upgrade its own systems.
- **Starknet** claims its proving layer needs no PQ replacement because STARK
  proving is hash-based; PQ migration there is about signatures via native account
  abstraction, not the proof system (https://quantum.starkware.co/architecture, Nov 2026).

### 1.3 Fiat-Shamir in the quantum random oracle model (QROM)

The theoretical backbone for "is hash-based ZK actually PQ-sound":

- **Don, Fehr, Majenz, Schaffner — "Revisiting Post-quantum Fiat-Shamir"** (CRYPTO
  2019, https://link.springer.com/chapter/10.1007/978-3-030-26951-7_12): mild
  conditions under which Fiat-Shamir is secure in the quantum setting; shows
  existing lattice signatures (Fiat-Shamir-based) are secure without modification.
- **Lombardi, Ma, Spooner — "Post-Quantum Security of Fiat-Shamir"** (ePrint
  2017/398, https://eprint.iacr.org/2017/398): FS is PQ-secure when the Σ-protocol
  has computational ZK + statistical soundness; extractability under quantum attacks
  remained open.
- **Chiesa, Manohar, Spooner — "Succinct Arguments in the Quantum Random Oracle
  Model"** (TCC 2019 / ePrint 2019/834, https://eprint.iacr.org/2019/834): first
  zkSNARK secure in QROM (Micali SNARG); proves SNARGs from IOPs with
  round-by-round soundness are unconditionally secure in QROM — "establishes the
  post-quantum security of many SNARGs of practical interest."
- **Kiltz, Lyubashevsky, Schaffner — "A Concrete Treatment of Fiat-Shamir
  Signatures in the QROM"** (ePrint 2017/916): UF-NMA→UF-CMA tight reduction;
  lossy-ID framework applied to Dilithium.
- **Yamakawa, Zhandry — "Classical vs Quantum Random Oracles"** (ePrint 2020/1270):
  first natural schemes secure in ROM but insecure in QROM under a standard
  assumption — ROM≠QROM is real, so "secure in ROM" arguments don't automatically
  transfer.
- **2026 frontier**: "A Forking Lemma for the Quantum Random Oracle Model" (ePrint
  2026/3549, Dec 2026) solves the open problem of a quantum forking lemma;
  "Multi-Reprogramming with Quantum Advice in the QROM" (ePrint 2026/2140) gives
  cubic-root-loss adaptive reprogramming with quantum advice.

### 1.4 Lattice-based SNARKs: the fastest-moving PQ-ZK subfield (2024→2026)

| Work | Year/venue | Contribution |
|---|---|---|
| **LaBRADOR** (ePrint 2022/1341) | Eurocrypt | First compact lattice proof system for R1CS: 2^20 constraints → 58 KB proofs; transparent, linear prover/verifier, sublinear proofs via recursion. Limitation: linear verification time |
| **Greyhound** (ePrint 2024/1293) | CRYPTO 2024 | Lattice PCS from standard assumptions; ~50× faster verification than prior lattice PCS |
| **LatticeFold** (ePrint 2024/257) | | First lattice-based *folding* scheme (Module-SIS); recursive lattice SNARK + PCD; Hypernova-level performance with plausible PQ security |
| **LatticeFold+** (ePrint 2025/247), **Neo** (ePrint 2025/294) | 2025 | Binyi Chen (StarkWare/protostar) and Srinath Setty (Nova author) lattice folding schemes |
| **RoK and Roll** | ASIACRYPT 2025 | First PQ SNARK with Õ(λ) proof size |
| **Hachi** (ePrint 2026/156), **SuperNeo** (ePrint 2026/242) | 2026 | Intermediate lattice PCS/folding results |
| **Akita** (ePrint 2026/1983) | 2026 | LayerZero Labs + a16z crypto research (Justin Thaler) + CMU/USC/Georgetown: lattice PCS achieving all three of small proofs, fast verification, Module-SIS soundness; essential for "Twist and Shout" (CRYPTO 2026) memory-checking arguments and Jolt-style zkVMs |
| **RoKoko** (ePrint 2026/575) | 2026 | Linear-time prover lattice succinct argument, ~110 KB proofs, beats Greyhound verification ~50× |
| **Lattice Jolt** | Sept 2026 (a16z crypto) | Production-grade lattice SNARK zkVM: post-quantum, 2–3× faster prover/verifier, <100 KB proofs — "shortest proofs of any post-quantum zkVM"; argues lattice SNARKs will follow lattice signatures in deployment |
| **LatticeBlindFold** | June 2026 | First attempt at zero-knowledge lattice folding, Libra-style polynomial masking + ABDLOP commitments |
| Earlier foundations | | Boschini, Camenisch, Ovsiankin, Spooner — "Efficient Post-Quantum SNARKs for RSIS and RLWE" (ePrint 2020/1190, PQCrypto 2020): statistical-ZK SNARKs for Module/Ring-LWE/SIS via Aurora, ~70 KB at 128-bit security, exact extractability, transparent setup |

**State of the art summary (Sept 2026, a16z)**: "Nearly every post-quantum SNARK in
production today is hash-based. Lattice Jolt shows that lattice-based SNARKs can be
both faster and more compact" — the field is mid-transition from hash-only to
lattice, mirroring the signature landscape.

---

## 2. Formal Verification of ZK Circuits

### 2.1 Name-check corrections (important for the knowledge base)

Three names from the tasking could not be verified to exist and should not be cited
as real tools:

- **"ZKInsideOut"** — zero GitHub repository matches, no web hits. Likely a
  misremembering. The real ecosystem names are below.
- **"CircomSAAS"** — no matches found; no such tool identified.
- **"eth-verified-contracts"** — closest real matches: `ethereumjs/ethereum-verified-contracts`
  (**deprecated** 2018-era Solidity source-verification tool, unrelated to ZK) and
  the **Verified-zkEVM** effort (https://verified-zkevm.org/) which is probably what
  was meant.
- **"DCAP"** — almost certainly a conflation with **Intel SGX/TDX DCAP**. The ZK
  intersection is **zkDCAP** (https://github.com/datachainlab/zkdcap): a RISC Zero
  zkVM guest program that verifies Intel SGX/TDX DCAP quotes and proves the result
  on-chain; audited by Quantstamp. That's *attestation-in-ZK*, not circuit FV.

### 2.2 The tool landscape (verified, current)

Best single survey: **"ZKP Security Tools and Verification: Coverage,
Effectiveness, Adoption, and Challenges"** (Sorger et al., arXiv 2607.23752, June
2026, https://arxiv.org/html/2607.23752v1; artifact:
https://github.com/t-sorger/zkp-security-tools) and the directory at
https://sorryfree.com/ (47 frameworks catalogued). Plus zkSecurity's tool surveys.

**Automated / SMT / static analysis (no proof assistant):**

| Tool | Target | Technique | Notes |
|---|---|---|---|
| **Picus** (Veridise) — https://github.com/Veridise/Picus | Circom, R1CS, gnark; Halo2/Plonky3 via LLZK | SMT (cvc5, Z3 finite-field theory) uniqueness/under-constraint checking | Implementation of QED²; fully automatic; ships in Veridise AuditHub |
| **Circomspect** (Trail of Bits) — https://github.com/trailofbits/circomspect | Circom | Static analysis/linter | ⚠️ no commits since 2024-06 |
| **ZKAP** — https://github.com/whbjzzwjxq/ZKAP | Circom | Circuit dependence graph + vulnerability description language; 9 detectors | USENIX Sec 2024; 258 circuits, 98.6% detection, 16.4% FP |
| **Correct / halo2-analyzer** (Quantstamp) — https://github.com/quantstamp/halo2-analyzer | Halo2 | Abstract interpretation + SMT | First lightweight formal methods for PLONKish |
| **CIVER** (COSTA group, U. Complutense de Madrid) — https://github.com/costa-group/circom_civer | Circom 2.1.6 | Z3-backed weak safety, tag specs, pre/post-conditions | IEEE S&P 2024; found subtle vulns in expert-designed industrial circuits |
| **zkFuzz** — https://github.com/Koukyosyumei/zkFuzz | Circom | Dynamic fuzzing | |
| **SnarkProbe** — https://github.com/BARC-Purdue/SNARKProbe | R1CS | Dynamic analysis | |
| **ConsCS** — https://github.com/jinan789/ConsCS | Circom/R1CS | Witness–circuit consistency (ICSE 2025) | First automated technique for witness/circuit mutual consistency |
| **circuzz** — https://github.com/Rigorous-Software-Engineering/circuzz | Circom toolchain | Metamorphic + differential fuzzing | |
| **Ecne** — https://github.com/franklynwang/EcneProject | R1CS | Soundness engine | ⚠️ dormant since 2022-08 |
| **ARGUZZ** | zkVMs | Metamorphic testing + fault injection for soundness/completeness bugs | USENIX Security 2026, first automated zkVM tester |
| **HERTA** | FHE frameworks (adjacent) | Metamorphic-retesting fuzzing of Zama Concrete, Google HEIR, IBM HELayers | Found 21 unknown bugs, June 2026 |

**Interactive-theorem-prover (ITP) frameworks — the current center of gravity:**

| Framework | Team | Language/backend | What it proves | Link |
|---|---|---|---|---|
| **Clean** | zkSecurity (under Verified-zkEVM; EF grant) | Lean 4 embedded DSL; AIR/PLONK/R1CS/zkVM chips | Per-gadget **soundness and completeness** theorems, composable without re-proving | https://github.com/Verified-zkEVM/clean/ |
| **zkLean** | Galois (EF-funded; James Parker) | Lean 4, Hoare-triple style | ZK statements as DSL; soundness of extracted circuits; applied to Jolt zkVM | https://github.com/GaloisInc/zkLean |
| **CertiPlonk** | Nethermind (EF-supported) | Lean 4; symbolic AIR builder extracts constraints from *unmodified* Plonky3 code | Soundness, determinism, completeness with CVC5-backed finite-field tactic; applied to OpenVM, Brevis Pico, Poseidon2 | https://github.com/NethermindEth/CertiPlonk |
| **Halva** | Nethermind (EF grant) | Lean 4; extracts Halo2 gates/copy/permutation/lookup constraints at synthesis time | Hand-written specs + soundness proofs; **found a critical bug in Scroll's deprecated Keccak-256 circuit that would allow arbitrarily claiming the Keccak output** | https://github.com/NethermindEth/Halva |
| **sp1-lean** | Succinct + Nethermind | Lean 4 on Clean | SP1 Hypercube / RV64 chip constraints proved sound against the Sail RISC-V model | https://github.com/succinctlabs/sp1-lean |
| **Garden** | Formal Land (Paris) | Rocq (Coq) | **Determinism, functional correctness, completeness** for Circom, Plonky3, LLZK circuits; includes formal verification of Zcash's **Orchard action circuit** | https://github.com/formal-land/garden |
| **LLZK** | Veridise (EF grant) | MLIR dialect for ZK | Shared IR: Circom/Halo2/Plonky3/Noir(front) → Picus, zkLean, R1CS, Rocq; **v1.0 released 2026-04-08** | https://github.com/project-llzk/llzk-lib |
| **Coda** (Veridise) | | Refinement types → Coq | "Certifying Zero-Knowledge Circuits with Refinement Types" (IEEE S&P 2024): 77 Circom circuits re-implemented, 66 verified, **6 previously-unknown vulnerabilities found** | https://eprint.iacr.org/2023/547.pdf |
| **Lampe** | Reilabs | Lean 4 | Noir/ACIR semantics-first extraction + property proofs | |
| **proven-zk + gnark-lean-extractor** | Reilabs | Lean 4 | gnark (Go) circuits extracted to Lean | https://github.com/reilabs/proven-zk |
| **zkwasm-fv** | CertiK | Coq | Verification of zkWasm (Mina) ISA/instructions | https://github.com/CertiKProject/zkwasm-fv |
| **horus-checker / Medjai** | Nethermind / Veridise | SMT / symbolic eval | Cairo program properties | |

**Proof-system-level verification (the hard layer):**

- **ArkLib** (Verified-zkEVM) — Lean 4 library formally verifying SNARK components:
  sum-check, **FRI, batched FRI, Binary Basefold, ring switching, FRI-Binius,
  Spartan, Plonk, KZG, Hachi, STIR**, Fiat–Shamir, BCS transforms; ROADMAP.md
  catalogs theorem status per protocol (https://github.com/Verified-zkEVM/ArkLib).
- **VCVio** (Verified-zkEVM) — Lean 4 framework for game-based cryptographic proofs
  via algebraic effects/handlers for oracles + modular relational program logic
  (ePrint 2026/899, https://eprint.iacr.org/2026/899); ArkLib's dependency.
- **StarkWare formal-proofs** — Lean verification of Cairo: soundness of the **Stwo
  AIR encoding**, Cairo CPU/VM semantics, Stone AIR trace encoding correctness
  (CPP 2022, Avigad et al., https://github.com/starkware-libs/formal-proofs).
- **OpenVM end-to-end verification** (Intrinsic Technologies, Nov 2026) — "the first
  zkVM to be verified this way end to end": Lean reference SWIRL verifier with
  proven soundness, **compiled from Lean to C** and shipped as the certified STARK
  verifier in OpenVM 2.1.0 (https://www.intrinsictech.com/blog/openvm-fv).
- **ZKsync Era verifier** — first honesty proof of a production ZK verifier, in
  EasyCrypt (Nethermind). Survey caveat: it "proved only that the on-chain verifier
  contract matches a specification for which no soundness properties have been
  verified."

### 2.3 The circuit↔spec gap (what verification does *not* cover)

The arXiv 2607.23752 survey's key findings:

1. **Isolated results**: verification converges on Lean + Sail RISC-V spec, but
   "results remain isolated: they mostly prove constraint soundness, leave key
   artifacts unverified, and rely on trusted extraction and modeling."
2. **No end-to-end verification of any zkVM** (OpenVM's Nov 2026 result is the
   exception and still composes layer theorems "heuristically"). Witness generators,
   lookup/permutation arguments, proof-system backends, and on-chain verifiers
   "remain largely unverified."
3. **Trusted computing base has two sources**: the modeled target (which spec is
   ground truth) and the verification environment itself.
4. FV is "blind to: a wrong or incomplete specification; the gap between the
   extracted model and the deployed binary"; a theorem "carrying an unproven
   hypothesis can exclude exactly the buggy inputs" (https://zkpick.com/audit/formal-verification).
5. The Halva/Scroll Keccak find and Coda's 6 Circom vulns are the canonical evidence
   that the gap is where bugs live: the constraint systems were "correct" per their
   own models, but wrong per the intended semantics.

---

## 3. Formal Verification of Post-Quantum Cryptography

This area industrialized hard in 2025–2026. Best overview: "Formally verified ML-KEM
and ML-DSA: what proofs cover" (PQCSmith, 2026-12-12,
https://pqcsmith.com/articles/formally-verified-post-quantum-code).

### 3.1 The major verified PQC efforts

| Project | Org | Toolchain | What's proved | What's *not* covered |
|---|---|---|---|---|
| **mlkem-native / mldsa-native** (C) | PQ Code Package (Amazon Automated Reasoning Group + AWS Cryptography) | **CBMC** (memory safety, UB), **HOL Light + s2n-bignum** (asm: functional correctness, memory safety, secret-independent timing), **SLOTHY** | Object-code correctness, constant-time asm | Functional correctness of the C layer itself; other backends; "builds whose bytes differ from the proved ones" |
| **Nativity** | (community) | HOL Light | Selected compiled builds implement FIPS 203/204, in-bounds, public-data-only branches | Other compilers/flags; two checks manual |
| **SymCrypt Rust** (SHA-3, ML-KEM, experimental ML-DSA, FrodoKEM, AES-GCM in progress) | Microsoft Research | **Aeneas** (Rust→Lean) + **Lean**; executable specs vs official test vectors | Safety, panic-freedom, functional correctness; in insiders builds of Windows (release July 2026) | Leakage resistance; the Rust compiler is trusted |
| **Apple corecrypto** (ML-KEM, ML-DSA; released 2026-05-22) | Apple Security Research | **SAW + Cryptol → Isabelle**; ARM64 asm proved equivalent to the C | Functional equivalence to FIPS 203/204; asm↔C equivalence | Compiler trusted; **timing checked by testing only** |
| **libcrux-ml-kem** (Rust) | Cryspen (https://github.com/celabshq/libcrux) | **hax → F\*** | Portable + AVX2 field arithmetic, NTT, serialization; per-module verification_status.md tables | **Admitted modules: ind_cpa (0/21), sampling (0/5), matrix (0/5), all Neon code (0 verified)**; constant-time "checked by inspection" |
| **Episode V ML-KEM in Jasmin** | PQShield + academic | **EasyCrypt + Jasmin** | **IND-CCA security + correctness**; constant-time; AVX2 rejection sampling verified (IEEE S&P 2025); "being prepared for deployment in Signal's backend" | Says nothing about other libraries' code |
| **Verified ML-KEM in Rust** | Pereq | Rust → **F\***, secret-independence proofs à la HACL* | Secret independence of F*-generated code | |
| **Seceq ML-KEM case study** | Seceq | **Coq**: spec + Rust impl match + constant-time phase | ~9,400 lines of proof incl. claimed IND-CCA2 reduction | Vendor blog — treat with caution |
| **Anthropic crypto-notes** | Anthropic | **Lean**: C + asm proved together | Computes FIPS 202/203/204 functions, in-bounds, "leaks only listed values"; SOUNDNESS.md states conditions | AI-generated proofs — independently checkable, which is the point |
| **Aristotle proofs of libcrux-ml-kem** | Harmonic (2026-12-08) | Lean (autoformalization of FIPS 202/203) | encapsulate/decapsulate safety + functional correctness for ML-KEM-768 portable | Scope limited to ML-KEM-768 portable |
| **Formally Verified Correctness Bounds for Lattice-Based Cryptography** | academic | ITP | Verified statistical bounds on ML-KEM decryption-error probability + FrodoKEM without heuristic approximation | CCS 2025 |

### 3.2 The lineage and the warning label

- **HACL\* / ValeCrypt / EverCrypt (Project Everest)** — the template everything
  follows: F*-written primitives compiled to C and verified asm, packaged with
  *verified agile multiplexing*. Deployed in Firefox/NSS (~17 algorithms), Linux
  kernel, Python, mbedTLS, Tezos, ElectionGuard SDK, WireGuard. **libcrux's PQC
  (F*-verified) is now included in Mozilla NSS** — the first PQ algorithms to enter
  that pipeline.
- **fiat-crypto** (Coq, https://github.com/mit-plv/fiat-crypto) — the earlier
  generator-based approach (verified arithmetic → C/Rust/Zig/Bedrock2/Go backends;
  drives Curve25519 in TLS in Chrome/Firefox).
- **PQClean retired** (archived read-only) — successors: the **PQ Code Package** org.
- ⚠️ **"Verification Theatre: False Assurance in Formally Verified Cryptographic
  Libraries"** (ePrint 2026/192, June 2026, https://eprint.iacr.org/2026/192.pdf) —
  audit of a verified ML-KEM library showing the NEON (ARM64) backend implicated in
  a **November 2025 platform-dependent output failure** had "needs proofs" for *all*
  modules, while the marketing said "formally verified." Read every verification
  badge as a coverage table, not a claim. Verified ≠ fully verified, and the
  admitted/unverified surface is where the bugs were.

**Symbolic execution of PQC**: covered by CBMC/SLOTHY and by "An Empirical Study
Measuring In-The-Wild Cryptographic Microarchitectural Side-Channel Patches" (CCS
2025) which builds SideBench (165 patches) + SideEval and finds **25 insecure
patches with residual leakages** among experienced developers' fixes.

---

## 4. MPC & FHE Security

### 4.1 Implementation attacks on MPC (the 2025–2026 harvest)

- **"Rushing at SPDZ: On the Practical Security of Malicious MPC"** (IEEE S&P 2025):
  novel MAC-key leakage in SPDZ's MAC check exploitable in concurrent/multi-threaded
  settings; **two of three studied implementations (MP-SPDZ, FRESCO) vulnerable**.
- **"Off-Key: Inconsistent MAC Keys Compromise Privacy in SPDZ-Family MPC"**
  (OpenCryptology 2026/2533, Oct 2026): corrupted party recovers a shared secret
  from a single authentication check when MAC keys differ across batches/threads;
  **demonstrated in evaluated versions of MP-SPDZ, SCALE-MAMBA, and FANNG-MPC**;
  PoC code public.
- **"When Trying to Catch Cheaters Breaks the MPC"** (EUROCRYPT 2026 / ePrint
  2026/234): batched consistency checks leak knowledge and reconstruct intermediate
  wire values. Concrete attacks on **Trident, Fantastic Four, Quad**; imprecise
  SWIFT spec enables a similar attack. Impact chain: MP-SPDZ, HPMPC, Orq analytics.
- **MPC-in-the-Head side channels**: first SASCA against TCitH/MPCitH; **real-key-
  recovery attack on SDitH on STM32F407 at all security levels** — SDitH is a NIST
  PQC candidate whose signature scheme is literally an MPC execution.
- **SoK: Bridging Secure MPC Protocols and Open-Source Frameworks** (arXiv
  2612.01541, Dec 2026): maps protocol families onto **33 open-source frameworks**;
  malicious security costs 2.7–12× (honest majority) but **34–112×**
  (dishonest-majority); surfaced correctness defects in three frameworks.

### 4.2 FHE attacks and implementation security

- **GlitchFHE** (USENIX Security 2025): first systematic fault-injection study on
  FHE accelerators; glitches encrypted data mid-computation across CKKS/BFV
  applications; "attacks on data integrity are a serious threat for FHE."
- **"Side Channel Analysis in Homomorphic Encryption"** (ePrint 2025/867):
  categorization of SCA against lattice-based FHE + mitigations.
- **HERTA** (arXiv 2606.22519, June 2026): metamorphic fuzzing of **Zama Concrete
  (15 bugs), Google HEIR (4), IBM HELayers (2)** — 16 silent logic errors that
  compute *wrong results without crashing*, plus 5 crashes; several confirmed/fixed
  upstream. Backend retargeting "render[s] reference audits obsolete."
- **FHE libraries (late 2026)**: **OpenFHE 1.6.1** (2026-10-09; BFV/BGV/CKKS/FHEW/
  TFHE/LMKCDEY, scheme switching, threshold FHE), **Microsoft SEAL 4.7** (CKKS),
  **Concrete/TFLite (Zama)**, **HEIR (Google)**, **HELayers (IBM)**, **HElib,
  TenSEAL**.

### 4.3 PQ-MPC and threshold PQC (the converging edge)

- **Quorus** (USENIX Security 2026): first efficient, scalable **threshold ML-DSA**
  — MPC-friendly ML-DSA signing variant proved as secure as the original;
  signatures verify under the *unmodified* standardized ML-DSA verifier.
- **Peregrine** (ePrint 2026/3192, Dec 2026): MPC-friendly Falcon variant
  (integer/fixed-point, no float), Falcon-verification-compatible; **15,281× faster
  than prior work** for N=4, Falcon-1024.
- **Kettle** (ePrint 2026/2288, Oct 2026): UC-secure threshold **HAWK** signatures
  in MP-SPDZ; as low as 2 online rounds, 2 kB online/party.
- **State of PQ-MPC**: SPDZ's lattice-based SHE preprocessing is *already*
  post-quantum, so SPDZ has a viable PQ path — but "no widely deployed product line
  has migrated all primitives to lattice equivalents"; no audited PQ MPC library
  equivalent to OpenSSL/libsodium exists. Expect PQ MPC products ~2027–2028.
- **Frameworks**: **MP-SPDZ** (v0.4.4, 2026-10-16), **SCALE-MAMBA** (**unmaintained
  since June 2022** — any production use is itself a finding), **MOTION**, **SPDZ-2**
  (inactive), **FRESCO**, **FANNG-MPC**, **HPMPC**.

---

## 5. Advanced Crypto for Security Researchers

### 5.1 FHE in practice

- **Private LLM inference is algorithmically real but operationally impractical**:
  "SoK: Private LLM Inference using Approximate Homomorphic Encryption" (ePrint
  2026/935): 21 CKKS-based frameworks demonstrate end-to-end encrypted inference up
  to **8B parameters (Llama-3-8B)**; only 5 are "model-preserving"; **~4-orders-of-
  magnitude runtime gap** vs plaintext is the barrier.
- **Cloud integration**: Amazon SageMaker AI + FHE inference via concrete-ml (June
  2026) — queries/responses/intermediates encrypted "including from SageMaker AI
  itself."
- **Homomorphic AES is approaching real-time**: "Latency-Aware, High-Throughput
  Homomorphic AES Evaluation with CKKS" (ePrint 2026/1209): single AES block
  decrypted in **26 ms on RTX-5090** (>6× faster than TFHE SOTA).

### 5.2 Attribute-based encryption & searchable encryption

- **ABE**: still mostly academic; active thread is ABE+searchable integration.
- **Searchable encryption is in an attack/defense arms race** — the most
  offsec-relevant subfield:
  - **Attacks**: "Rethinking Searchable Symmetric Encryption" (ETH Zurich, 2026):
    system-wide query-reconstruction inference attack **defeats state-of-the-art
    volume-hiding EMMs** (PRT-EMM, FP-EMM, DP-EMM) when used naturally end-to-end.
  - **Defenses**: **DDR-SSE** (USENIX Security 2026); **FROST** (CCS 2026,
    differentially-private SSE with rerandomized PIR, 4 orders of magnitude faster
    than prior DP-SSE); conjunctive dynamic SSE with forward+backward privacy.
  - **Practitioner note**: AWS Database Encryption SDK ships a *practical* (weaker-
    model) searchable encryption feature using truncated-HMAC beacons with deliberate
    false positives.

### 5.3 Attestation × ZK intersection

- **zkDCAP** (https://github.com/datachainlab/zkdcap): RISC Zero guest verifying
  Intel SGX/TDX DCAP quotes with on-chain ZK validation; Quantstamp-audited.
- **Solana L1 full STARK+PQC verification** (ePrint 2025/1741): measurement study
  running a Winterfell STARK verifier + SLH-DSA verification entirely on Solana L1
  within compute/memory limits — proof-of-feasibility that L1-constraint PQ+ZK
  verification is an engineering problem.

---

## 6. The "Everything in Between": Where the Three Fields Combine

### 6.1 Formally verified PQC
Covered in §3 — the combination is real and shipping (Windows SymCrypt, Apple
corecrypto, Signal-bound Episode V, NSS-integrated libcrux). The open frontier:
verifying *leakage* (most projects prove correctness/safety, not constant-timeness),
verifying *builds* (Nativity/CBMC prove selected artifacts, not all
compilers/flags), and the extraction gap between proven model and deployed binary.

### 6.2 Quantum-safe ZK rollups & chains
- Ethereum: Hegotá (Q1 2027 favored) + PQ base layer (H1 2027 target); L2s
  individually responsible.
- BN254-dependent rollups: migrate to hash-based SNARKs "in due course… do not
  rush" (Drake), with defence-in-depth review justified now.
- Zcash: Bonsai (hash-based sigs) live; Ironwood in-place PQ upgrade Jan 2027;
  Tachyon's EC component → hash-based; Sprout already unspendable (NU7).
- Starknet: proving layer already PQ (hash-based STARKs); PQ = signature migration
  via account abstraction.
- **zkLLVM** aims at interchangeable SNARK backends so deployed circuits can migrate
  as PQ constructions mature — the crypto-agility play at the compiler level.

### 6.3 Verifiable delay functions go post-quantum
- **Papercraft** (IEEE S&P 2025): **first implemented lattice-based VDF** — verifies
  a ~6-minute sequential computation in 7 seconds.
- **Gordias** (ePrint 2026/3346, Dec 2026): VDF from Richelot (2,2)-isogeny chains
  between genus-two Jacobians; perfectly sound.
- Isogeny VDF lineage: pairing-free PQ VDF via SNARGs over isogeny walks; DEFEND
  (endomorphism-ring VDF, no trusted setup). Original pairing-based isogeny VDFs
  (DFMPS19/FMPS19) are only "quantum annoying," not PQ.

### 6.4 Post-quantum signatures *inside* ZK / on-chain
- **NIROPoK-based PQ sidechain** (ePrint 2026/401): encodes the **Dilithium
  verification relation exactly as an arithmetic circuit** with hash-based PCS;
  ~140 KB proofs.
- **In-circuit SPHINCS+**: pq-sap research — SPHINCS-C13 verification in-circuit;
  the trap: "The pairing-based backend (UltraHonk on BN254/KZG) is not
  quantum-sound, but the statement is fixed, so the backend can be swapped for a
  hash-based one later."
- **poqeth** (AsiaCCS 2025): on-EVM verification of W-OTS+/XMSS/SPHINCS+/MAYO; full
  on-chain SPHINCS+ verification ~11.6–13.4M gas (prohibitive); first implementation
  of **Naysayer proofs (FC'24)** for PQ signatures.
- **SPHINCS-** (ethresear.ch, June 2026): EVM-optimized SPHINCS variants at
  **150K gas**, aligned with NIST draft SP 800-230, **with formal proofs of the
  verifiers in Lean 4 + Verity** — a concrete example of PQC + ZK-adjacent + formal
  verification in one artifact.
- Cost reality check: full FIPS 205 SPHINCS+-128s on L1 is >30M gas — "physically
  impossible today" without precompiles/ZK/naysayer paths; ML-DSA direct verify
  13.7–14.9M gas; EIP-8164 native-key draft at ~50K.

### 6.5 The synthesis pattern
The recurring architectural pattern: **hash-based ZK for PQ soundness + formally
verified reference implementations for the crypto + Lean/Coq/EasyCrypt as the shared
proof language**, with the trust boundary pushed to (a) specs, (b) extraction/compiler
gaps, and (c) parameter choices (Poseidon2-over-M31 quantum margins, Grover/BHT
sizing) that no theorem currently covers.

---

## 7. Notable Researchers, Teams & Projects

**Formal verification of ZK:** zkSecurity (Clean, zk.golf), Veridise (Picus, LLZK
v1.0, ZKAP, Medjai, AuditHub), Nethermind FV team (CertiPlonk, sp1-lean, Halva,
ArkLib FRI fork, ZKsync EasyCrypt verifier), Formal Land/Paris (Garden/Rocq),
Galois (zkLean, verified Jolt), Verified-zkEVM effort (ArkLib, VCVio, Clean; EF
grant; zkVM verification tracked at EthProofs.org), Succinct (sp1-lean), Reilabs
(Lampe, proven-zk), COSTA group/Madrid (CIVER), Intrinsic Technologies (OpenVM
end-to-end), StarkWare (Cairo/Stwo formal-proofs). Directory: sorryfree.com (47
frameworks).

**Formal verification of PQC:** PQ Code Package / Amazon Automated Reasoning Group
(mlkem-native, mldsa-native, SLOTHY, s2n-bignum, Nativity), Microsoft Research
(SymCrypt Rust, Aeneas→Lean), Apple Security Research (corecrypto, SAW/Cryptol/
Isabelle), Cryspen (hax, libcrux; honest verification-status tables), PQShield
(Jasmin/EasyCrypt ML-KEM, Signal path), Pereq (verified ML-KEM in Rust), Harmonic
(Aristotle autoformalization), Anthropic (crypto-notes Lean proofs), MIT CSAIL
High-Assurance Cryptography (fiat-crypto), "Verification Theatre" authors (ePrint
2026/192).

**ZK+PQC theory:** a16z crypto research (Justin Thaler — Akita; folding-scheme line:
Binyi Chen/LatticeFold+, Srinath Setty/Neo; Lattice Jolt), Chiesa/Spooner/Lombardi/
Manohar/Boncini/Camenisch/Ovsiankin/Unruh/Yamakawa/Zhandry/Kiltz/Lyubashevsky/
Schaffner/Don/Fehr/Majenz (QROM/Fiat-Shamir/lattice-SNARK theory), StarkWare.

**MPC/FHE security:** Marcel Keller (MP-SPDZ), Nigel Smart/KU Leuven COSIC
(SCALE-MAMBA), Brüggemann & Schneider (EUROCRYPT 2026 MPC breaks), OpenCryptology/
CSIRO+UW (Off-Key), Mankali et al. (GlitchFHE), Zama (Concrete), Google (HEIR),
IBM (HELayers).

---

## 8. What This Means for an Offsec Researcher

1. **The BN254 warning is a live audit finding class, today.** As of Dec 2026, EF
   says treat BN254 as insecure even classically. Any engagement touching a rollup,
   bridge, or privacy pool: (a) inventory which proof system verifies on-chain and
   on which curve; (b) check whether a *hash-based wrapper* actually provides ZK or
   just succinctness (SP1's Groth16-wrap pattern); (c) check whether the BN254
   *scalar field* is baked into circuits via Poseidon/Baby Jubjub/Grumpkin —
   migrating the proof system without migrating the field is half a fix.

2. **"Formally verified" is a coverage table, not a status.** The Verification
   Theatre paper (ePrint 2026/192) shows a verified ML-KEM library whose *shipped*
   NEON backend had zero proofs and a real platform-dependent output failure. When
   a target claims formal verification: demand the per-module proof-status file
   (libcrux's `verification_status.md` is the model of honesty), check which
   backends/compilers/builds are in scope, and test the *unproven* surface — admitted
   modules, Neon code, timing. The consistent uncovered properties across every 2026
   project: **leakage/constant-time, build reproducibility, and the extraction gap**.

3. **ZK bug hunting has matured tooling — use the automated layer first, FV for the
   money paths.** Underconstrained-signal detection is now commodity (Picus/LLZK,
   CIVER, ZKAP, circomspect, Correct/halo2-analyzer). The high-value manual work is
   where the surveys say bugs actually live: witness/circuit consistency (ConsCS-class),
   prover/verifier mismatches, lookup/permutation arguments, and the integration
   seams. The Halva/Scroll Keccak find and Coda's 6 vulns are the template: **verify
   the spec, not just the constraints.** ARGUZZ and zkFuzz give dynamic
   soundness/completeness testing without an ITP budget.

4. **MPC/FHE implementations are actively exploitable and under-audited.** Three
   2025–2026 results should change engagement scope: SPDZ-family MAC-key-consistency
   attacks working in *evaluated releases* of MP-SPDZ/SCALE-MAMBA/FANNG-MPC;
   batched consistency-check leaks in Trident/Fantastic Four/SWIFT/Quad with a
   working attack chain through MP-SPDZ and HPMPC; and FHE integrity attacks
   (GlitchFHE fault injection; HERTA's 21 silent-wrong-result bugs). If a target runs
   MPC/FHE: check framework versions against these papers, test multi-threaded/
   concurrent MAC usage, and treat GPU/backend retargeting as an untrusted
   transformation. SCALE-MAMBA is unmaintained (2022) — any production use is itself
   a finding.

5. **The PQ migration is now a timeline-driven, testable surface.** Concrete dated
   checkpoints: Zcash Ironwood in-place PQ upgrade (Jan 2027), Zcash
   Sapling-withdrawal-pause soft fork proposal (2027-01-12 target), Ethereum Hegotá
   (favored Q1 2027), Ethereum PQ base layer target (H1 2027). Attack surface during
   migration: hybrid signature fallback logic, key-retirement enforcement ("adding a
   new signature type is not enough… the account's original key also has to be
   retired"), PQ address types with weaker-reviewed verifiers, and naysayer-proof
   trust assumptions. Also: watch for scams — pq.ethereum.org warns that
   "EIP-7702 delegation alone does not" make an account quantum-safe.

6. **Store-now-decrypt-later makes historical ZK privacy a graded risk.** Because ZK
   properties in Groth16/Halo2/Bulletproofs are mostly perfect/statistical, harvested
   SNARK-protected data does *not* decrypt later the way harvested ECC traffic does —
   but *soundness*-based systems (anywhere a false proof = stolen funds) do break,
   and lattice-SNARK migration (Lattice Jolt, <100 KB PQ proofs) plus hash-based VDFs
   (Papercraft) mean the "we'll fix it at Q-Day" argument is now a 12–24 month window.

---

## Appendix: Primary Sources Index

**PQ-ZK theory:** arxiv.org/html/2512.13333 · eprint.iacr.org/2019/834 ·
eprint.iacr.org/2017/398 · eprint.iacr.org/2017/916 · eprint.iacr.org/2020/1270 ·
eprint.iacr.org/2026/3549 · eprint.iacr.org/2026/2140 ·
link.springer.com/chapter/10.1007/978-3-030-26951-7_12 · eprint.iacr.org/2020/1190 ·
link.aps.org/doi/10.1103/j3xf-bw18

**Lattice SNARKs:** eprint.iacr.org/2022/1341 · eprint.iacr.org/2024/1293 ·
eprint.iacr.org/2024/257 · eprint.iacr.org/2025/247 · eprint.iacr.org/2025/294 ·
eprint.iacr.org/2026/156 · eprint.iacr.org/2026/1983 · eprint.iacr.org/2026/242 ·
eprint.iacr.org/2026/575 · a16zcrypto.com/posts/article/lattice-snarks-jolt-post-quantum-faster

**PQ deployment:** zfnd.org/nu8-is-live-post-quantum-signatures-arrive-on-zcash-mainnet ·
zcash.com/quantum · github.com/zcash/zips/pull/1518 · pqtracker.xyz/chains/zcash ·
ethereum.org/roadmap/security/quantum-resistance · pq.ethereum.org/plan ·
pq.ethereum.org/faq · blog.ethereum.org/en/2026/12/06/bn254-security-warning ·
blog.zksecurity.xyz/posts/migrating-from-bn254 · quantum.starkware.co/architecture

**ZK FV:** arxiv.org/html/2607.23752v1 · github.com/t-sorger/zkp-security-tools ·
sorryfree.com · verified-zkevm.org · github.com/Verified-zkEVM/ArkLib ·
github.com/Verified-zkEVM/VCVio · eprint.iacr.org/2026/899 ·
github.com/Verified-zkEVM/clean · github.com/GaloisInc/zkLean ·
github.com/NethermindEth/CertiPlonk · github.com/NethermindEth/Halva ·
github.com/succinctlabs/sp1-lean · github.com/formal-land/garden ·
github.com/project-llzk/llzk-lib · eprint.iacr.org/2023/547 ·
github.com/Veridise/Picus · github.com/costa-group/circom_civer ·
github.com/trailofbits/circomspect · github.com/whbjzzwjxq/ZKAP ·
github.com/starkware-libs/formal-proofs · intrinsictech.com/blog/openvm-fv ·
github.com/reilabs/proven-zk · github.com/CertiKProject/zkwasm-fv ·
zkpick.com/audit/formal-verification

**PQC FV:** pqcsmith.com/articles/formally-verified-post-quantum-code ·
eprint.iacr.org/2026/192 (Verification Theatre) ·
microsoft.com/en-us/research/blog/verifying-rust-cryptography-in-symcrypt-from-standards-to-code ·
security.apple.com/blog/formal-verification-corecrypto ·
amazon.science/blog/verifying-and-optimizing-post-quantum-cryptography-at-amazon ·
github.com/pq-code-package/mlkem-native · github.com/celabshq/libcrux ·
cryspen.com/post/strengths-and-limitations ·
pqshield.com/formally-verifying-avx2-rejection-sampling-for-ml-kem ·
ieeexplore.ieee.org/document/11023411 · pereq.eu/blog/ml-kem-implementation ·
github.com/anthropics/crypto-notes · github.com/hacl-star/hacl-star ·
project-everest.github.io · github.com/mit-plv/fiat-crypto ·
dl.acm.org/doi/10.1145/3719027.3744881 (SideBench/SideEval)

**MPC/FHE:** eprint.iacr.org/2026/234 · opencryptology.org/2026/2533.pdf ·
ieeexplore.ieee.org/document/11023414 ·
usenix.org/system/files/usenixsecurity25-mankali.pdf (GlitchFHE) ·
eprint.iacr.org/2025/867 · arxiv.org/html/2606.22519v1 (HERTA) ·
arxiv.org/pdf/2612.01541 (SoK 33 frameworks) · github.com/data61/MP-SPDZ ·
nigelsmart.github.io/SCALE · usenix.org/system/files/usenixsecurity26-bienstock.pdf
(Quorus) · eprint.iacr.org/2026/3192 (Peregrine) · eprint.iacr.org/2026/2288 (Kettle) ·
eprint.iacr.org/2026/935 (private LLM SoK) · eprint.iacr.org/2026/1209 (AES-CKKS)

**Advanced crypto:** dl.acm.org/doi/10.1145/3830454.3832727 (FROST) ·
usenix.org/system/files/usenixsecurity26-gui.pdf (DDR-SSE) ·
research-collection.ethz.ch (Rethinking SSE) ·
docs.aws.amazon.com/database-encryption-sdk/latest/devguide/searchable-encryption.html ·
github.com/datachainlab/zkdcap · eprint.iacr.org/2025/1741 (Solana L1 STARK+PQC)

**VDF/PQ-in-ZK:** eprint.iacr.org/2025/879 (Papercraft) · eprint.iacr.org/2026/3346
(Gordias) · eprint.iacr.org/2023/1537 (DEFEND) · eprint.iacr.org/2026/057 (LEIBNITC) ·
mdpi.com/1099-4300/28/1/33 · eprint.iacr.org/2026/401 (NIROPoK Dilithium) ·
dl.acm.org/doi/10.1145/3708821.3736193 + github.com/ruslan-ilesik/poqeth ·
ethresear.ch/t/sphincs-minus-efficient-stateless-post-quantum-signature-verification-on-the-evm/25165 +
github.com/nconsigny/SPHINCS- · github.com/Skanislav/pq-sap ·
github.com/kota1026/quantum-shield