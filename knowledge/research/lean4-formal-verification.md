# Lean 4 & Formal Verification for Software/Crypto Security — State of the Art (late 2026)

*Research snapshot: 26 December 2026. Primary sources (repos, papers, official blogs)
preferred; secondary coverage flagged where used. Every significant claim carries a URL.*

---

## 0. Executive summary — what changed in 2025–2026

1. **Lean became the default AI-proof ecosystem.** Anthropic's Claude produced the
   first end-to-end computer-checked proof of Fermat's Last Theorem in Lean (Sept
   2026, ~11 days, 30,300 theorems; [Anthropic](https://anthropic.com/research/formalizing-fermats-last-theorem));
   Alpöge's Lean-verified Riemann Hypothesis proof landed Nov 2026; OpenAI refuted the
   Exponential Time Hypothesis in Lean (Oct 2026). Proofs at scale now cost tokens, not
   expert-years.
2. **Security moved into Lean in force.** Microsoft verified SymCrypt's production Rust
   crypto (SHA-3, ML-KEM, ML-DSA, FrodoKEM, HPKE) via Aeneas→Lean
   ([arXiv:2609.15648](https://arxiv.org/abs/2609.15648)); Certora shipped **Lusterna**
   (Solana Rust→Lean, [github.com/Certora/lusterna](https://github.com/Certora/lusterna));
   Yakovenko rewrote Percolator in Lean compiled to sBPF
   ([github.com/aeyakovenko/percolator-lean](https://github.com/aeyakovenko/percolator-lean));
   EVM bytecode refinement proofs appeared in **EquiVM** and **Blanc/Jaune**
   ([arXiv:2610.19764](https://arxiv.org/abs/2610.19764)); **Verity** is a formally
   verified Solidity→EVM compiler ([github.com/lfglabs-dev/verity](https://github.com/lfglabs-dev/verity));
   audit firms (Certora, Pashov, Nethermind, Paradigm, Panda) now ship Lean-based services.
3. **The trust boundary is now the interesting attack surface.** A July 2026 Lean
   **kernel bug** let an AI-generated "disproof" of Collatz through the kernel (fixed in
   Lean 4.32.2, [lean4 PR #14577](https://github.com/leanprover/lean4/pull/14577)); an
   independent Rust checker (Nanoda) accepted it too. Meanwhile the ecosystem built
   counter-infra: **con-leche**, **Comparator**, **Lean Kernel Arena**, **Nanoda**,
   **lean4checker**.
4. **Signal Shot** (Beneficial AI Foundation + Signal + Lean FRO, launched 20 Apr 2026)
   is attempting full formal verification of the Signal protocol/app in Lean; Google
   DeepMind's **AlphaProof Code** already verified Signal's encryption code at
   machine-code level using Lean + DyLean + Aeneas. 80% completion announced Nov 2026.
5. **Apple chose Isabelle, not Lean,** for corecrypto's verified ML-KEM/ML-DSA (May 2026)
   — a reminder the prover choice is still a real decision.

---

## 1. Lean 4 core

### 1.1 What it is

Lean is a programming language + interactive theorem prover built on dependent type
theory (propositions-as-types / Curry–Howard). A theorem is a type; a proof is a value
of that type; Lean's small **kernel** type-checks every proof term regardless of how it
was produced (tactics, macros, AI agents are all untrusted provers, not trusted
checkers). Started by Leonardo de Moura at Microsoft Research in 2013; Lean 4.0 released
September 2023. Apache 2.0 licensed; developed by the **Lean FRO** (Focused Research
Organization, founded July 2023; funders include Alex Gerko/XTX, Sloan, Merkin, Simons;
Amazon made the largest single donation in July 2026).

The kernel rests on three standard axioms — `propext`, `Classical.choice`, `Quot.sound`
— and `sorryAx` marks unfinished proofs; `#print axioms` is the standard hygiene check.

### 1.2 Versions (as of 26 Dec 2026)

| Item | Value |
|---|---|
| Stable release | **v4.37.1 (2026-12-17)**; v4.38.0-rc2 in flight |
| Cadence | ~monthly minor releases |
| Notable recent features | `grind` + new compiler (v4.22.0, Aug 2025); `bv_decide` perf (v4.28.0); kernel fix v4.32.2 (Jul 2026) |
| Toolchain | `elan` (version manager) + `lake` (build); VS Code extension passed 300k installs |

### 1.3 Mathlib

[Mathlib](https://github.com/leanprover-community/mathlib4) is the community mathematics
library: **~290k–299k theorems and ~138k–143k definitions**. Mathlib won the **Demailly
Prize for open science in 2026**; the **Mathlib Initiative** launched Sept 2025 with $5M
from Alex Gerko. For security work, Mathlib supplies the number theory, finite fields,
linear algebra and bitvector machinery that crypto specs are built on.

### 1.4 Why Lean matters for security

- **Small, re-checkable kernel + independent checkers.** `lean4checker --fresh` replays
  declarations; `lake comparator --paranoid` re-checks with several independently written
  kernels; independent checkers include **Nanoda** (Rust), **lean4lean** (Lean-in-Lean),
  **con-leche** (proven consistent in Lean itself).
- **One language for program, spec, and metaprogramming.** Tactics are Lean programs;
  Lean core even ships an `mvcgen` tactic for symbolic execution.
- **Executable specifications.** Lean models *run*: Jaune's EVM semantics passes 34,205
  blockchain test cases; Paradigm's SolidCore "typechecks, lowers, and *runs* real
  single-contract Solidity."
- **AI economics.** The kernel gives language models an unambiguous accept/reject signal;
  for security this means proof *maintenance* cost — historically the killer — is collapsing.
- **Industrial validation.** AWS: Cedar policy language verified in Lean, SampCert
  differential-privacy primitives, and Dec 2026's **Project C2** ("finds bugs AI models
  miss") + **Greenlight** formal-logic agents, both built on Lean. Lean won the 2025 ACM
  SIGPLAN PL Software Award and the 2025 Skolem Award.

### 1.5 How Lean differs from Coq/Rocq and Isabelle

- **vs Rocq (ex-Coq):** Renamed "The Rocq Prover" at v9.0 (Dec 2024; current 9.3.x).
  Rocq has the more mature *extraction* pipeline (to OCaml/Haskell) and the CompCert/Iris
  ecosystems; Lean has the stronger metaprogramming story, faster release cadence, and
  overwhelmingly more AI momentum.
- **vs Isabelle:** Isabelle2026 released Oct 2026. Isabelle's sledgehammer automation and
  the seL4 pedigree made it the choice for Apple's corecrypto verification.
- Lean has no first-class analog of Rocq's `Extraction` to C; the "verified compiler"
  story in Lean is built per-project (Verity, solidus, powdr).

---

## 2. Formal verification of smart contracts in Lean

### 2.1 The Rust→Lean pipeline: Charon + Aeneas (+ hax)

This is the backbone of virtually every "verify existing code in Lean" effort.

**Charon** ([github.com/AeneasVerif/charon](https://github.com/AeneasVerif/charon), Inria)
is a rustc driver that extracts a crate's complete MIR into **LLBC** (Low-Level Borrow
Calculus), with JSON + OCaml interfaces. Paper: CAV 2025. Self-described **beta**:
"correctness of its translation is well-tested" but with open bugs.

**Aeneas** ([github.com/AeneasVerif/aeneas](https://github.com/AeneasVerif/aeneas), OCaml 5)
translates LLBC to a **pure functional model** — every borrow becomes a value, so pointer
liveness/aliasing reasoning disappears. Backends: **F\*, Coq, HOL4, Lean** — Lean and HOL4
are the most mature. **Subset limitations**: safe sequential Rust only; no `unsafe`, no
concurrency; no `break`/`continue` to outer loops with labels.

Sibling projects: **Eurydice** (Rust→C via KaRaMeL; flagship: ML-KEM compiled to C for
**Mozilla's NSS** through libcrux) and **Scylla** (C→Rust).

**hax** ([github.com/cryspen/hax](https://github.com/cryspen/hax), Cryspen/Pereq) is the
multi-prover front-end: "high assurance translations of a large subset of Rust into formal
languages such as Lean, F*, Rocq, ProVerif." **hax 0.4** (29 Sep 2026) added a **new Lean
backend built on Charon+Aeneas**. Note the TCB caveat from their own blog: models of Rust
dependencies provided in the backend are "crucially part of the *Trusted Computing Base*."

**What invariants are provable:** functional correctness against a formal spec,
panic-freedom, memory safety, termination, Hoare-triple rules and struct invariants,
refinement/equivalence relations, and protocol security properties. What is *not*: unsafe
code, concurrency, side channels.

### 2.2 EVM / Solidity in Lean

- **EVMYulLean** ([github.com/NethermindEth/EVMYulLean](https://github.com/NethermindEth/EVMYulLean),
  Nethermind) — "executable formal model of the EVM and Yul in Lean 4"; passes **22,330 of
  22,332 Cancun tests**.
- **EquiVM** ([github.com/argotorg/EquiVM](https://github.com/argotorg/EquiVM), Argot
  Collective) — proves EVM **bytecode refines** a high-level program written in **Stele**,
  a Solidity-like semantic specification language embedded in Lean. Capstone theorem per
  contract: `theorem erc20Correct : runtimeRefinement erc20Config erc20Bytecode
  erc20Contract`. Proven contracts include **MakerDAO's Dss, WETH9, several OpenZeppelin
  contracts**; proofs generated by LLM agents by design. Their TCB "deliberately does not
  compare gas consumption, logs and substate, or revert payloads."
- **Blanc / Jaune** ([arXiv:2610.19764](https://arxiv.org/abs/2610.19764), 14 Oct 2026) —
  "Verifying deployed bytecode against executable EVM semantics, with exact gas and no
  added axioms." **Jaune** is an executable semantics of EVM *and block processing* passing
  all **34,205** blockchain-test cases. **Blanc** reads fixed runtime bytes via
  kernel-checked certificates. Results on 8 real artifacts: for the **EIP-7002** contract,
  proves the end-of-block call succeeds whatever its storage holds; for a **Uniswap V2
  pair**, proves storage represents the Solidity model, a balanced liquidity ledger stays
  balanced; exact gas makes **liveness** provable. AI agents wrote the proofs in fifteen days.
- **Verity** ([github.com/lfglabs-dev/verity](https://github.com/lfglabs-dev/verity), LFG
  Labs) — a **formally verified smart contract compiler**: write contracts in an embedded
  DSL or **import Solidity** (checksum-pinned solc), prove properties, compile to EVM
  bytecode "through a compiler whose layers are themselves proved." **0 axioms, no
  `sorry`** in the compiler stack; Yul→bytecode trusted to pinned solc.
- **SolidCore / solidity-lean** ([github.com/paradigmxyz/solidity-lean](https://github.com/paradigmxyz/solidity-lean),
  Paradigm) — "executable, machine-checked semantics of Solidity" (0.8.35) in Lean 4.
- **Clear** ([github.com/NethermindEth/Clear](https://github.com/NethermindEth/Clear),
  Nethermind) — interactive verification framework for Yul/Solidity.
- **Powdr Labs** — a ZK-prover company that built a formally verified Yul→EVM compiler in Lean.
- **Cross-model equivalence:** [runtimeverification/evm-equivalence](https://github.com/runtimeverification/evm-equivalence)
  proves equivalence between **EvmYul (Lean 4)** and **KEVM (K)**.

### 2.3 Solana in Lean

- **Percolator-Lean** ([github.com/aeyakovenko/percolator-lean](https://github.com/aeyakovenko/percolator-lean))
  — Anatoly Yakovenko's cross-margin perpetuals engine **written in Lean 4**, compiled to
  **sBPF v3** with **lean-svm**. Context: all 16 Rust versions of Percolator "were drained
  or failed within 24 hours" in a public security challenge (Dec 2026). A third-party
  **Lean.directory kernel check accepted all 22,107 theorems** on 8 Dec 2026. The repo is
  unusually audit-honest: ~190k lines of proofs, but a ~900-line human surface
  (Headline.lean, Never.lean, Exit.lean). **The critical limitation, stated by the repo
  itself: "There is at the moment no theorem in this repository that ties a promise to the
  bytes"** — the `lean-svm build --certify` compile step is checked as native code but
  unproven.
- **Lusterna** ([github.com/Certora/lusterna](https://github.com/Certora/lusterna), Certora)
  — Certora's open-source Rust→Lean verification orchestrator: five agent stages (Infer →
  Pre-translate → Translate via Charon+Aeneas → Formalize → Prove), properties as **Rules**
  (Hoare triples) or **Invariants**, verdicts **Proven / Refuted / Unprovable / Open**, with
  a harness that rejects `sorryAx` and agent-declared axioms. ToyVault demo: 5 properties,
  4 proven, **1 refuted** — a liveness bug. Runs cost ~$10–300 in tokens.
- **Move:** no Lean-based Move verifier exists as of late 2026. The established tools are
  Boogie/Z3-based: Aptos **Move Prover** and **sui-prover**.

### 2.4 "HECTOR" — not found in this space

Could not find any Lean-based or Rust-verification tool named **HECTOR**. The name
collisions are: (1) **Hector** — resource-release omission fault detector for C; (2)
**Synopsys Hector** — hardware formal property verification; (3) **HECTOR** — CAV'12
observational-equivalence checker; (4) **Hector Network** — DeFi protocol. The closest
real siblings of Aeneas/Charon are **Eurydice** and **Scylla**.

---

## 3. Crypto formal verification

### 3.1 The 2026 headline: production crypto verified in Lean (Microsoft SymCrypt)

"Scaling Verification of Cryptographic Software with Aeneas, Rust, and Lean"
([arXiv:2609.15648](https://arxiv.org/html/2609.15648v1), 14 Sep 2026) verifies
**SymCrypt**, Microsoft's crypto provider:

- **Scope:** safety, panic-freedom, and functional correctness of **16.7 KLOC of Rust** in
  a **237 KLOC Lean development**, covering SHA-3/SHAKE, **ML-KEM**, AES/AES-GCM,
  **FrodoKEM**, **ML-DSA**, HPKE — i.e., post-quantum TLS 1.3 cipher suites — for **x86-64
  (SSE2/AVX2) and AArch64 (NEON)**.
- **Method:** NIST/IETF prose ported to Lean "syntactically aligned... line-by-line, symbol
  by symbol"; AI agents write proofs (kernel-checkable, so not in the TCB), humans review
  specs/intrinsics/top-level theorem statements. "At the time of writing, it takes about a
  week for an agent and a few days of human review to formalize, implement, and verify an
  additional algorithm."
- **Trust assumptions:** Rust toolchain + backends; Charon extraction; Aeneas translation;
  Lean kernel; `native_decide`/`bv_decide` soundness; stdlib/intrinsic axiomatizations;
  faithfulness of each Lean spec to the standard. **"Side channels are out of scope at the
  Rust level: 'constant-time' code is verified for correctness but not leakage protection."**

### 3.2 Verified crypto libraries

- **libcrux** ([github.com/celabshq/libcrux](https://github.com/celabshq/libcrux), Cryspen)
  — "the formally verified crypto library for Rust": combines **HACL\*-generated** code
  (F\*-verified for memory safety, functional correctness, and **secret independence**) with
  Rust code verified directly via the **hax** toolchain. Crates: ML-KEM, P256 DHKEM, X25519,
  hybrid XWing KEM, AES-GCM/CCM, ChaCha20Poly1305, BLAKE2, SHA2, SHA3, P256 ECDSA, ML-DSA,
  Ed25519, RSA-PSS, HKDF, HMAC, Poly1305, PSQ. Explicit statement: executables are "**not**
  verified to be side-channel resistant."
- **HACL\* / EverCrypt** (F\*) — the decade-old baseline: F\* Low\* → KaRaMeL → C.
- **Apple corecrypto** (May 22 2026) — **Isabelle**, not Lean: portable C hand-translated
  to **Cryptol**, matched to the implementation with **SAW** (Galois), then
  `cryptol-to-isabelle` lifts both into Isabelle for equivalence proofs (>50,000 proof
  steps). Found a missing step in an early ML-DSA implementation. Claims "the strongest
  known correctness results for any widely-deployed production implementation" of
  ML-KEM/ML-DSA; functional correctness only — side channels still handled by DIT/PAC
  hardware features + conventional testing.
- **EasyCrypt** — computational (game-based) security proofs: machine-checked IND-CCA
  security and correctness of ML-KEM ("Episode V," CRYPTO 2024).

### 3.3 Constant-time & side-channel proofs — the honest picture

**No mainstream toolchain proves microarchitectural side-channel freedom.** The pattern
across all 2026 artifacts: functional correctness is proved; constant-time-ness is a
*coding discipline* (secret-independent source, HACL*'s F\* secret-independence typing
being the strongest formal analog) plus tooling outside the prover (leakage fuzzing,
symbolic execution on binaries). Any vendor claim of "verified constant-time" in Lean
should be read against these statements.

### 3.4 Protocol security in Lean: DyLean and Signal Shot

- **Bob DyLean** ([github.com/BobDyLean/dylean](https://github.com/BobDyLean/dylean)) —
  "a framework for the symbolic analysis of cryptographic protocols in Lean"; supports
  custom equational theories. A companion work gives a **formal semantics for the Tamarin
  Prover's language in Lean**.
- **Signal Shot** — BAF moonshot (launched 20 Apr 2026 with Signal and the Lean FRO) to
  formally verify the Signal protocol and app in Lean; 80% completion announced Nov 2026.
  **Google DeepMind's AlphaProof Code** is the complementary machine-code-level effort:
  verified key security properties of Signal's encryption code, modeling the Double Ratchet
  as a DyLean state machine and using **Aeneas** to bridge Signal's Rust implementation.

---

## 4. The Lean ecosystem for security

### 4.1 Institutions and money

- **Lean FRO** — stewards of Lean; funders: Alex Gerko ($10M), Amazon (largest donation,
  Jul 2026), Harmonic, XTX Markets, Sloan, Merkin, Simons.
- **Startups:** **&Truth** — $70M seed for Lean-based software verification (Oct 2026);
  **Pramaana Labs** — $27M Khosla seed (Jun 2026); **Harmonic** (Aristotle); **Axiom**;
  **LFG Labs** (Verity); **Cryspen/Pereq** (hax, libcrux).
- **Industry verification teams:** Microsoft (SymCrypt), Apple (corecrypto — Isabelle),
  AWS (Cedar, SampCert, Project C2, Greenlight), Google DeepMind (AlphaProof Code/Signal),
  Nethermind (EVMYulLean, Clear, ZK), Paradigm (SolidCore, solidus), Galois (SAW/Cryptol),
  Runtime Verification (KEVM), LambdaClass (ZK), Inria (Charon/Aeneas), CISPA (DyLean).
- **Audit firms adopting Lean:** **Certora** (Lusterna + AutoProver), **Pashov Audit Group**
  (Lean FV service), **Nethermind Security** (Clear), **Panda Security**.

### 4.2 Tooling worth knowing

| Tool | What it is |
|---|---|
| `#print axioms` / sorryAx hygiene | per-theorem axiom footprint |
| `lean4checker --fresh`, `lake comparator` | kernel replay; multi-kernel recheck |
| Nanoda / con-leche / con-ron / lean4lean | independent checkers |
| Lean Kernel Arena | public benchmark of checkers |
| `grind`, `bv_decide`, `native_decide`, `omega`, `mvcgen` | core automation |
| Aeneas Lean backend + std models | extracted-Rust libraries |
| hax 0.4 | Rust→Lean/F\*/Rocq/ProVerif extraction + specs |
| Verso, LeanCopilot, Leanstral, Aristotle | authoring/AI assistance |
| turbo-lean | content-addressed incremental Lean build DAG |
| Iris-Lean, Velvet, SymM, Veil | concurrency SL / imperative verifier |

### 4.3 Benchmarks (how good is AI proof automation, really?)

- **VeriSoftBench** ([arXiv:2602.18307](https://arxiv.org/abs/2602.18307), COLM 2026) —
  500 Lean 4 proof obligations from real formal-methods repos. Findings: Mathlib-tuned
  provers **transfer poorly** to repository-scale software verification.
- **Aegis / EasyProver** ([arXiv:2610.38174](https://arxiv.org/abs/2610.38174), AWS) —
  EasyProver solves 669/672 PutnamBench, all six IMO 2026 formalizations; Aegis generates
  implementation-level tasks via Rust→Aeneas→Lean — on which the same system proves only
  **52.7%** of statements within 30 minutes. That gap is the honest measure of where
  software verification stands.

---

## 5. Limitations — what Lean cannot (yet) do for you

### 5.1 The spec–implementation gap (the #1 real-world failure mode)

Certora CEO Mooly Sagiv: across the complex software Certora verifies, missed bugs came
from **writing the wrong specification**, never from verification technology failing.
EF's Roberto Saltini: draw the model's executions as one circle and reality's as another —
a proof covers only the first. Pashov's four concrete failure modes of a "green build":
**circular specifications**, **vacuous preconditions**, **hidden axioms/sorries**,
**unreadable models**. The classic toy: a balance-preservation theorem still holds under
u64 wraparound.

### 5.2 Trust assumptions in the translation chain

Every "verified code" claim decomposes into: spec faithfulness → extraction faithfulness
(Charon/Aeneas/hax — all beta-class) → model faithfulness (EVMLean/Jaune vs real EVM;
lean-svm vs sBPF; solc bridges) → kernel/runtime correctness. Percolator-Lean states
plainly that **no theorem ties promises to compiled bytes**.

### 5.3 The kernel and runtime are not magic

- **July 2026 Collatz incident:** an AI-generated Lean "disproof" of Collatz passed the
  kernel by exploiting a bug in inductive-declaration checking; fixed in **Lean 4.32.2**.
  Paulson notes the independent **Nanoda** checker accepted it too.
- **Runtime TCB:** a fuzzer found a heap buffer overflow in the Lean 4 runtime beneath
  **lean-zip** — the verified code was clean; the runtime underneath was not.
- **No public relative-consistency proof** for Lean's type theory exists.

### 5.4 What's hard or out of scope in Lean today

- **Concurrency & unsafe code:** Aeneas excludes both; Iris-Lean is still in development.
- **Side channels:** proved-nowhere in this stack.
- **Distributed systems:** timing, clocks, crashes, Byzantine behavior must be *in the
  model* or the proof is silent.
- **Scale & maintenance:** theorems get hard as systems grow; monolithic AI-generated
  proofs are expensive to maintain.
- **Build cost:** large Lean developments are slow to build.
- **Counterexamples aren't kernel-checked:** Lusterna's "Refuted" verdicts rest on
  agent-produced counterexamples that "go to a reviewer."

---

## 6. Comparison: Lean vs Rocq vs Isabelle vs Why3 vs F\*

### 6.1 Versions (late 2026)

| System | Latest | Notes |
|---|---|---|
| **Lean 4** | v4.37.1 (2026-12-17), monthly | |
| **Rocq (Coq)** | 9.3.x (V9.3.0 19 Sep 2026) | Renamed at 9.0 (Dec 2024) |
| **Isabelle** | Isabelle2026 (Oct 2026) | Annual; sledgehammer |
| **F\*** | v2026.12.06 (weekly) | |
| **Why3** | 1.9.0 (Oct 2026) | |

### 6.2 Head-to-head

| Dimension | Lean 4 | Rocq | Isabelle | F\* | Why3 |
|---|---|---|---|---|---|
| Foundation | Dependent type theory (3 axioms) | CIC | HOL | Dependent + refinement types + effects | First-order WhyML → VCs |
| Proof style | Tactics + terms; metaprogramming **in the same language** | Tactics (Ltac) | Tactics + Isar; **sledgehammer** | SMT-driven (Z3) | Fully automated VC discharge |
| Code relation | Program & proof in one language; executable specs; no classic extraction-to-C | **Extraction** to OCaml/Haskell | Code generation | **KaRaMeL** extraction to C | WhyML → Why3 logic; Creusot for Rust |
| Flagship security artifacts | Cedar (AWS), SymCrypt (MS), libcrux Rust parts (hax), EquiVM/Blanc/Verity (EVM), Percolator-Lean (Solana), Signal Shot/DyLean | CompCert, Iris, Certora Prover components | **seL4**, **Apple corecrypto** | **HACL\***, **EverCrypt**, Project Everest | Creusot (Rust) |
| AI ecosystem | Largest by far | Growing but behind | Isabellm | Modest | n/a |

### 6.3 When to use which (security decision guide)

- **Quick answers with counterexamples on existing bytecode/source, bounded reasoning:**
  SMT family — Certora Prover, Halmos, hevm, Kontrol; Move: Move Prover / sui-prover.
- **Unbounded mathematical invariants, AMM/lending/vault math, protocol state transitions,
  clean-room specs:** Lean (Pashov's Layer 1; EquiVM/Blanc for bytecode-linked guarantees;
  Lusterna for Solana Rust).
- **Production cryptographic implementation correctness:** Lean+Aeneas/hax (SymCrypt
  pattern), Isabelle+SAW/Cryptol (Apple pattern), F\* (HACL\*/libcrux pattern), EasyCrypt
  (for the *security reduction* side).
- **Compiler correctness:** Lean (Verity, solidus, powdr), Rocq (CompCert), F\* (KaRaMeL).
- **Protocol symbolic security:** DyLean (Lean), Tamarin, ProVerif, EasyCrypt.
- **Rust general verification:** hax → Lean/F\*/Rocq/Why3/ProVerif; Aeneas → Lean/HOL4/F\*/Coq;
  Creusot → Why3; Verus (SMT) for pragmatic systems proofs.
- **Concurrency-heavy systems:** still Isabelle/seL4-class tools or Iris (Rocq); Iris-Lean
  immature.

---

## 7. What this means for an offsec researcher

### 7.1 The provable-now menu (what "verified" can mean in a 2026 report)

| Claim | Evidence to demand |
|---|---|
| "EVM bytecode implements spec X for all states/gas" | EquiVM/Blanc-style refinement theorem + `#print axioms` + artifact SHA pinning |
| "Crypto implementation is functionally correct vs FIPS 203/204/…" | Lean spec aligned to standard text + Aeneas/hax extraction + trust list |
| "Solana program satisfies invariant I" | Lusterna Proven verdict with axiom report, or hand-written Lean model |
| "Compiler emits correct bytecode" | Per-layer theorems + trusted solc/version pin |
| "Protocol resists active attack in symbolic model" | DyLean/Tamarin-style trace proofs + threat-model statement |
| Nothing about | Side channels, compiler/runtime below the model, upgrade authorities, economic/game-theoretic attacks, spec adequacy |

### 7.2 The attack surface moved — here's where to hunt

1. **Translators are the new TCB.** Charon (beta, self-admitted open bugs), Aeneas (subset
   gaps), hax core-models (explicitly "part of the Trusted Computing Base"), lean-svm's
   certify step, Verity's Solidity importer, solc bridges. A mis-translation is a silent
   soundness hole that *no kernel check will ever catch*. Differential-test extraction:
   extract the same crate twice across tool versions; fuzz the MIR→LLBC→Lean pipeline.
2. **The spec is the vulnerability.** Sagiv's data point: missed bugs are spec bugs. Review
   Lean *statements*, hunt vacuous preconditions and hypotheses that constrain the function
   itself, and check theorem *completeness* (what's not promised?).
3. **Model≠deployment gaps.** Percolator-Lean proves the Lean program, not the sBPF bytes;
   Verity trusts solc for Yul→bytecode; EquiVM's refinement ignores gas/logs/revert
   payloads; Blanc is the current high-water mark but still trusts Jaune's EVM model. In
   an audit: verify the *artifact* the proof is about — pinned hashes, conformance-suite
   passes, and whether the verified frontend is what produced the deployed bytecode.
4. **Checker-of-checkers is young.** The Collatz kernel bug (July 2026) fooled Nanoda too;
   con-leche is only months old; there's no public relative-consistency proof. Treat
   "independently checked" claims as a spectrum, and run `lean4checker --fresh` /
   `lake comparator --paranoid` yourself on anything load-bearing.
5. **AI-proof infrastructure is attack surface.** Lusterna's verdict logic, EquiVM's agent
   prompts, Rattle/AnTT (a "verified" parser already shipped three bugs), agent-authored
   specs — every layer between intent and kernel is a place for adversarial alignment.
   Counterexamples in "Refuted" verdicts are *unchecked by the kernel*.
6. **Trivial-theorem inflation.** Chronos-Vault-style showcase proofs demonstrate how "100+
   theorems proved" marketing can coexist with zero real assurance. Measure: does any
   theorem quantify over *all* inputs/states/gas? Does it mention the deployed artifact?

### 7.3 Practical playbook (audit-day commands)

```
#print axioms <theorem>            -- must be only propext/Classical.choice/Quot.sound
lake build <Module>.Correct        -- rebuild from source, don't trust shipped oleans
lean4checker --fresh <module>      -- independent kernel replay
lake comparator --paranoid         -- multi-kernel recheck against a challenge file
nanoda / con-leche                 -- cross-checker validation
```

Read: TRUST_ASSUMPTIONS.md / AXIOMS.md / VERIFICATION_STATUS.md (Verity pattern), the
capstone theorem statement, the spec pages, and the "what is not covered" sections
(Percolator AUDIT.md pattern). Differential: replay the Lean model against the live client.

### 7.4 Learning path

1. [Theorem Proving in Lean 4](https://leanprover.github.io/theorem_proving_in_lean4/) +
   browser playground ([live.lean-lang.org](https://live.lean-lang.org)).
2. Aeneas [Lean tutorial](https://github.com/AeneasVerif/aeneas/blob/main/tests/lean/Tutorial).
3. hax [Lean quick start](https://pereq.dev/hax/manual/lean/quick_start/).
4. Run [Lusterna on ToyVault](https://github.com/Certora/lusterna/blob/main/examples/toyvault.md) (~$10).
5. Read [EquiVM's ERC20 `Correct.lean`](https://github.com/argotorg/EquiVM) and Percolator's
   [Headline.lean](https://github.com/aeyakovenko/percolator-lean/blob/main/Percolator/Core/Audit/Headline.lean).
6. Follow [SVIL workshops](https://beneficial-ai-foundation.github.io/SVIL2026/),
   [VeriSoftBench](https://github.com/utopia-group/VeriSoftBench), and the
   [ethereum FV overview repo](https://github.com/leonardoalt/ethereum_formal_verification_overview).

### 7.5 Strategic read

Verification is being industrialized *around* the prover: fund flow (&Truth $70M, Pramaana
$27M, AWS C2/Greenlight, Gerko $10M), audit-firm service lines (Certora, Pashov,
Nethermind, Panda), and standards-shaped artifacts (Apple publishing verification
libraries). For an offsec researcher, the durable skills are: **reading specifications
critically, auditing trust boundaries and translation tooling, differential-testing models
against production, and running the checker-of-checkers stack** — not writing tactics by
hand (the AI is doing that now). The next DeFi/incident post-mortems will increasingly
ask: *which circle was the bug in — the model, the translation, or the bytes?*

---

## Confidence notes

- **High confidence** (primary sources): everything in §1–§6 except line-count claims
  about Signal Shot proofs and exact theorem counts for Mathlib (two snapshots cited).
- **Medium confidence** (secondary coverage, single source): Percolator challenge details;
  Rattle "230k imported proofs"; Chronos Vault's "3 bugs found" is self-reported.
- **Explicitly unresolved:** the identity of "HECTOR" as a Lean security tool; exact
  Lean-proof line counts for Signal Shot; whether Lean 4.38.0 ships before year-end.