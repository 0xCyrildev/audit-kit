# Quantum Threats to Blockchain Cryptography — Knowledge Base Report (late Dec 2026)

**Scope note:** All figures below are as published/observed between roughly May and
26 December 2026. The single most important recent development: on **2 December 2026**
the NSA/CISA/ONCD issued a joint statement plus an NSA advisory urging immediate PQC
migration, citing "recent discoveries" disclosed by frontier AI companies (Anthropic
and OpenAI) affecting "some cryptography currently in use" — widely reported as
pointing at elliptic curves, though **not officially confirmed and not a public break
of secp256k1/Ed25519** ([CISA](https://www.cisa.gov/news-events/news/joint-statement-recent-advances-cryptographic-and-cybersecurity-capabilities),
[NSA](https://www.nsa.gov/Press-Room/Press-Releases-Statements/Press-Release-View/Article/4662430/nsa-advises-immediate-transition-to-post-quantum-cryptography-to-protect-nation),
[Anthropic/OpenAI](https://www.anthropic.com/news/joint-statement-cryptography),
[NYT](https://www.nytimes.com/2026/12/07/us/politics/nsa-encryption-ai.html)). This
triggered the largest on-chain migration wave in crypto history (§2.4).

---

## 1. The quantum threat to ECDSA/secp256k1 and Ed25519

### 1.1 The mechanism: Shor's algorithm against ECDLP

Every major chain's signature security reduces to the **elliptic-curve
discrete-logarithm problem (ECDLP)** on a ~256-bit curve: given generator `G` and
public key `Q = dG`, recover the private scalar `d`. Shor's algorithm solves this in
polynomial time on a fault-tolerant quantum computer; the best classical attack
(Pollard's rho / kangaroo) costs ~√N ≈ 2^128 operations on a 256-bit curve.

| Curve | Chains / uses | Quantum exposure |
|---|---|---|
| **secp256k1** | Bitcoin (ECDSA + Schnorr/Taproot), Ethereum EOAs, BNB, Polygon, Base, Arbitrum, OP, Avalanche C-Chain | ECDLP-256 → Shor |
| **Ed25519** | Solana (txs + validator), NEAR, Algorand, Tezos, Cardano (UTXO), Polkadot | ECDLP-256 → Shor; same cost class |
| **BLS12-381** | Ethereum consensus (validator sigs), Solana Alpenglow vote aggregation, BNB | Pairing-group DLP → Shor; plus the aggregation problem |
| **BN254** | Tornado Cash, RAILGUN, Privacy Pools, many SNARK/zk systems | **Classically broken** — EF warning 6 Dec 2026: "BN254 should now be treated as insecure, including against classical, non-quantum attackers" ([EF blog](https://blog.ethereum.org/2026/12/06/bn254-security-warning)) |

SHA-256 (Bitcoin mining, Merkle trees) is different: Grover gives only a **quadratic**
speedup. A fault-tolerant Grover preimage attack on SHA-256 needs ~2^166 logical-qubit-
cycles ([arXiv:1603.09383](https://arxiv.org/abs/1603.09383)); Grover mining at
Jan-2025 difficulty would need ~10^23 physical qubits ([arXiv:2603.25519](https://arxiv.org/abs/2603.25519)).
The Qourat forecast puts a practical SHA-256/HASH160 break at **<0.5% probability
through 2050** — mining is not the quantum target; signatures are.

### 1.2 "Breaking a single signature" vs "breaking the curve"

1. **Key recovery, not one-off forgery.** Shor's against ECDLP recovers the *private
   key* from an exposed public key. Once `d` is recovered, the attacker can forge
   **every** signature that key would ever make and spend **all** coins under it,
   forever. Categorically worse than classical ECDSA failures (nonce reuse, bad RNG —
   historically the actual cause of chain thefts).
2. **One algorithm, every key on the curve.** Solving ECDLP-256 once produces a recipe
   applicable to **any** 256-bit ECDLP instance. A secp256k1 break hits Bitcoin,
   Ethereum, BNB, Polygon, and every EVM L2 simultaneously; an Ed25519 break hits
   Solana, NEAR, Algorand, Tezos, Cardano, Polkadot simultaneously.
3. **Long-exposure vs short-exposure (the timing axis).** BIP-360's glossary defines
   the two regimes ([BIP-360](https://github.com/bitcoin/bips/blob/master/bip-0360.mediawiki)):
   - **Long exposure**: key already on-chain and at rest (P2PK, reused addresses,
     revealed Taproot keys). A machine that recovers a key in **hours to days** suffices.
   - **Short exposure**: key visible only while a spend sits in the **mempool**. This
     requires a machine fast enough to run Shor in **minutes or seconds** — "the first
     fast-clock CRQCs would enable on-spend attacks on public mempool transactions"
     ([arXiv:2603.28846](https://arxiv.org/abs/2603.28846)); a Dec 2026 distributed-
     machine design claims **~21 seconds per key** across 13–37 linked machines
     ([arXiv:2612.13694](https://arxiv.org/abs/2612.13694)).
   - Migration designs split accordingly: BIP-360/P2MR protects against long exposure
     only; PQ signatures are needed for short exposure.
4. **Quantum ≠ the only way curves die.** The BN254 warning shows *classical,
   curve-specific* cryptanalysis is live: pairing curves fell to classical attacks in
   Dec 2026.

### 1.3 The 2026 resource-estimate collapse

The cost of breaking secp256k1-class ECDLP fell by **more than three orders of
magnitude between 2017 and 2026** ([Qourat](http://qourat.com/research/bitcoin-cryptography-horizon)):

| Estimate | Date | Logical qubits | Toffoli gates | Physical qubits / time | Source |
|---|---|---|---|---|---|
| Roetteler–Naehrig–Svore–Lauter | 2017 | ~2,330 | ~1.3×10^11 | — | [eprint 2017/598](https://eprint.iacr.org/2017/598) |
| Häner et al. | 2020 | ~2,124 | large reductions | — | [arXiv:2001.09580](https://arxiv.org/abs/2001.09580) |
| Litinski | 2023 | — | ~5×10^7 | ~7M physical | [arXiv:2306.08585](https://arxiv.org/abs/2306.08585) |
| **Babbush et al. (Google Quantum AI)** | **30 Mar 2026** | **<1,200 or <1,450** | **<90M or <70M** | **<500,000 physical, minutes** | [arXiv:2603.28846](https://arxiv.org/abs/2603.28846), [PRX Quantum](https://journals.aps.org/prxquantum/abstract/10.1103/j3xf-bw18), [Google blog](https://research.google/blog/safeguarding-cryptocurrency-by-disclosing-quantum-vulnerabilities-responsibly/) |
| Cain et al. (Caltech, neutral atoms) | 30 Mar 2026 | — | — | ~26,000 atoms, days | [arXiv:2603.28627](https://arxiv.org/abs/2603.28627) |
| Häner et al. (IonQ, trapped ions) | 4 Sep 2026 | ~1,450 | ~40M | 19,397 physical, ~25.7 days | [arXiv:2609.05625](https://arxiv.org/abs/2609.05625) |
| Khattar et al. (distributed) | 8 Dec 2026 | — | — | 13–37 machines, **~21 s/key** | [arXiv:2612.13694](https://arxiv.org/abs/2612.13694) |

Key facts about the Google result:
- Two circuits for ECDLP-256: **<1,200 logical qubits + <90M Toffoli** or **<1,450
  logical qubits + <70M Toffoli**; executable on **<500,000 physical superconducting
  qubits in minutes** at 10^-3 physical error rate.
- The **Toffoli budget fell ~1,400–1,800×** since 2017 — that collapse is what makes
  the attack *fast*.
- **Circuits deliberately withheld**; existence validated by a **zero-knowledge proof**
  — a proposed responsible-disclosure model for quantum cryptanalysis.
- Authors include Dan Boneh and Justin Drake — the Ethereum PQ effort's own technical
  lead co-signed the estimate that Ethereum's curve is breakable "in minutes."

**Bottom line:** the algorithmic question is **answered — yes, and the resource bill
is now published and ZK-verified**. The open question is purely hardware: nobody has
built a machine with ~1,200+ logical qubits sustaining 70–90M Toffoli gates. State of
the art (Dec 2026): **70 logical qubits with 468 logical T gates** (IBM/UChicago,
30 Jul 2026) — the same order of magnitude short.

---

## 2. Address reuse & exposed public keys — the "quantum-exposed" problem

### 2.1 Why keys get exposed on each chain

- **Bitcoin**: **Structural exposure** (key visible at creation): P2PK, Taproot P2TR,
  bare multisig. **Operational exposure** (key revealed on first spend, then exposed
  forever if reused): P2PKH, P2WPKH, P2SH, P2WSH.
- **Ethereum**: an address reveals its public key **with its first outgoing
  transaction**. Because accounts keep one address, the whole future balance of a
  previously-used address is exposed. Cross-chain correlation: a Bitint study found
  **19% (95% CI 15–23%)** of a sampled cohort's receiving addresses on EVM chains had
  keys recoverable from verified signatures on *another* EVM network ([Bitint](https://bitint.com/resources/blog/never-sent-on-ethereum-signed-elsewhere)).
- **Solana**: every account's Ed25519 public key is visible once the account is used;
  program-derived addresses have no key, but the *authorities above them* do.

### 2.2 How much BTC is exposed (measurements differ by method/date; never add them)

| Publisher | Date / block | Figure | Method note |
|---|---|---|---|
| QDay Index | 3 Dec 2026 | **7.26M BTC (36.1%)** behind visible keys | scan of public chain data |
| ChainQuery | 29 Nov 2026, block 978,029 | 7,223,596 BTC (~35.9%) | visible keys + reused addresses |
| bykaranteli | 5 Dec 2026, block 978,828 | **~7.1M BTC (35.5%)**: 1.91M structural + ~5.2M via reuse | full-node census |
| Glassnode | 20 May 2026 | 6.04M BTC (30.2%) | coins whose spending key is visible while still |
| Glassnode | **20 Dec 2026** | **5.61M BTC (27.9%)**, down from 6.76M a year earlier — post-migration-wave | structural 1.86M + reuse 3.75M |
| bitcoinyears.com | 24 Dec 2026 | **5.46M BTC (27.1%) — lowest on record** | P2PK: 1.69M BTC in 37,217 keys |

Exposure by script type (bykaranteli, block 975,019):

| Class | BTC in class | Exposed BTC | Exposed share | Exposed keys/scripts |
|---|---|---|---|---|
| P2PK | 1,714,619 | 1,714,619 | 100% | 38,067 |
| P2TR | 222,545 | 222,545 | 100% | 5,114,606 |
| P2PKH | 4,502,294 | 1,162,511 | 25.8% | 3,991,254 |
| P2WPKH | 8,310,067 | 2,137,832 | 25.7% | 3,859,077 |
| P2SH | 3,678,167 | 1,177,705 | 32.0% | 1,103,774 |
| P2WSH | 1,678,829 | 749,474 | 44.6% | 94,557 |
| **Total** | **20,109,207** | **7,164,754 (35.6%)** | | 16,738,135 |

**Value concentration matters for attack economics:** the 38,067 P2PK keys average 45
BTC each, while the ~15.5M remaining exposed keys average 0.23 BTC.

### 2.3 How much ETH is exposed

- **Glassnode** (20 Dec 2026): **42.05M ETH (34.4% of supply)** on addresses with
  on-chain public keys; exchanges hold **13.17M ETH (31%)**. Addresses >1,000 ETH hold
  ~29.37M ETH (~70% of exposed); **14.46M ETH of keys became public in 2025–26 alone**.
- **University of Pittsburgh + SeQure study** (Nov 2026): ~**42M ETH (~$72B)** =
  **54.6% of execution-layer ETH excluding staking**; **61% of staked ETH is set to
  return to exposed accounts on withdrawal**; migration simulation: **29.4 days** if
  all enroll before ECDSA retirement vs **235 days** for batched post-retirement
  recovery ([CoinDesk](https://www.coindesk.com/markets/2026/11/23/ethereum-wallets-holding-usd72-billion-eth-are-under-threat-of-a-future-quantum-attack)).

### 2.4 The December 2026 migration wave (post-NSA advisory)

- **Chainalysis** (11 Dec): **>$30B in BTC moved out of quantum-vulnerable addresses
  in ~a week**, 610,000+ transactions; vulnerable share fell **35.9% → 33%**.
- **Galaxy Research** (21 Dec): since late October, six large holders moved **~1.6M
  BTC (7.9% of supply)** to fresh addresses — Coinbase ~785k, Binance 526k, Upbit 201k.
- **Beosin** (22 Dec): 3,198,946 new addresses reducing exposure; but **1,079,907
  addresses *added* exposure (1,301,600 BTC)** in the same window.
- **The Block** (24 Dec): exposed share fell **36.0% (1 Dec) → 27.8% (21 Dec)**;
  Binance plans single-use addresses for all eligible cold-wallet ops by end of March
  2027 and committed **≥$10M** to industry quantum-resistance work.
- **Coinbase**: began migrating BTC wallets to **single-use wallet architecture** on
  4 Dec; **100% of BTC quantum-resistant by 19 Jan 2027; 85% of all assets by end of
  Feb 2027**.
- **Satoshi's coins moved**: spends from long-dormant P2PK outputs ran at **126× their
  prior 107-day daily rate** in the week to 5 Dec 2026.
- **But retail reuse barely changed**: among 0.01–1 BTC transactions with change,
  **49.8% still returned coins to the sending address** both before and after the
  advisory.
- **The structural floor:** lost-key coins, Satoshi's ~1.1M BTC of Patoshi-pattern
  P2PK, and dormant early holdings **cannot migrate themselves** — this is why BIP-361's
  freeze/recovery debate exists.

---

## 3. Blockchain PQC migration proposals

### 3.1 Bitcoin

| Proposal | What it is | Status (26 Dec 2026) |
|---|---|---|
| **BIP-360 — Pay-to-Merkle-Root (P2MR/P2TSH)** | Taproot-like output with the **key-path spend removed**, so no public key is exposed until a spend. Protects against **long-exposure** only. | Draft; rewritten Dec 2025, renamed P2TSH; v0.13.0 dated 4 Dec 2026; **no activation mechanism** |
| **BIP-361 — legacy signature sunset / phased freeze** | Phase A: bar sends to quantum-vulnerable outputs 160,000 blocks (~3 yrs) after activation; Phase B: invalidate legacy signatures ~2 yrs later, with possible ZK proof-of-seed-ownership recovery. Critics call it confiscatory; P2PK coins have **no known rescue**. | Informational BIP merged **14 Apr 2026**; not active |
| **BIP-363 — SHRINCS** | "Shrunken SPHINCS": one 48-byte public key covering **two** hash-based schemes — a stateful Flexible-XMSS component (548–4,619 bytes) and a stateless SLH-DSA fallback (5,777 bytes). SHA-256-only; NIST category 1. | Draft BIP PR [#2407](https://github.com/bitcoin/bips/pull/2407) opened **10 Dec 2026** |
| **Joint statement (9–10 Core contributors)** | "We intend to draft a set of proposals by the end of **January 2027**… a post-quantum signature scheme, its integration into Bitcoin Script, and at least one new output type." | Posted **3 Dec 2026** on bitcoin-dev |
| **"Design for a Bitcoin cryptography upgrade"** (Poinsot + 9 devs) | Merkle tree of Tapscript-like scripts with **PQC leaves** (SHRINCS, SHRINCS+P-521) and **ECC leaves** (P-521, P-521+secp256k1); a **"Tripwire"** to disable P-521-only paths if P-521 breaks. | Posted **7 Dec 2026** on Delving Bitcoin |
| **Waystone** (Pieter Wuille et al., 17 Dec 2026) | Revision: **drops the Tripwire, makes SHRINCS backup branches optional**. One-byte key-type tag; options: **P-521 alone** (66-byte key, *not* quantum-safe), **SHRINCS** (48-byte key), or **hybrid P-521+SHRINCS**; proposed **"bc1z"** address prefix. Wuille: *"Waystone isn't a PQC migration to begin with… a proposal to move Bitcoin to P-521."* | Published **17 Dec 2026**; no activation date |

**Net position:** Bitcoin has **zero** live PQ code. Two draft BIPs cover migration
containers, one covers a signature (SHRINCS), and consensus is still forming — with a
self-imposed "drafts by end of January 2027" deadline.

### 3.2 Ethereum — the most advanced migration program of any major chain

**Targets (three, in tension):**

| Target | Who | When |
|---|---|---|
| Full L1 PQ across execution + consensus + data | EF Protocol cluster | **December 2029** (milestone L*); "plan for Q-day as early as **2030** — a deliberately aggressive assumption" |
| Post-quantum + post-AI ("PQAI") Ethereum | Justin Drake (Devcon, 3 Nov 2026) | December 2028 |
| **H1 2027** — "PQAI27" | Ethlabs (11 Nov 2026), reaffirmed 8 Dec; EF "favors" Hegotá mainnet **Q1 2027** | H1 2027 |

EF declared **"cryptographic war mode"** on 8 Dec 2026: PQAI is now the top priority
of everyone at the EF. After a year of evaluation, the EF advocates **hash-based
cryptography to replace elliptic curves** — "this does not add a new assumption."

**Execution layer (fork "Hegotá"; EF favors Q1 2027):**
- **EIP-8141 Frame Transactions** — the cornerstone: each account sets its own
  validation rules; **PROOF frames** enshrine **leanSPHINCS** (hash-based SPHINCS-
  family) as a *native verifier*, so frame transactions ship quantum-safe from day one.
- **EIP-8151** (account code restricted `ecrecover`), **EIP-8298** (SETCODEFROM code
  reuse), **EIP-7851** (account migration), **EIP-4758**, **EIP-8483** (PQ material
  registration).
- **leanSPHINCS / leanXMSS parameter freeze** ~8–13 Dec 2026, so wallets can build.
- Devnets: **Daisugi**, **hegota-devnet-0** (14 Dec 2026), hegota-devnet-1.
- Interim user protection: **"Bunker mode"** (Drake) and **ERC-4337 PQ smart accounts**.
  EF explicitly warns: **EIP-7702 delegation alone does NOT make an account quantum-
  safe**, and "quantum-safe now" migration services can **lock you out** — avoid.
- Contract exposure: the **`ecrecover`-assumption problem** — contracts that call
  `ecrecover` assume secp256k1; EF runs **pq-chain-analysis** to flag affected
  contracts ([tool](https://ethereum.github.io/pq-chain-analysis/)).

**Consensus layer (validators, BLS12-381 → hash-based):**
- **EIP-8483 Post-Quantum Material Registration** (scheduled for Hegotá): validators
  register a **40-byte leanXMSS key + 40 bytes reserved for a VRF root** with a
  2,264-byte proof-of-possession bound to the BLS key.
- **0x00 (BLS) withdrawal credentials disabled at Hegotá** — unregistered validators
  are **forcibly exited** at the PQ migration fork.
- **EIP-8530** (replace BLS with **leanXMSS + STARK aggregation**) and **EIP-8450**
  (PQ key registry in beacon state).
- **EIP-8558 "PQ Orbit"** — the *interim* design scheduled by **ACDC #194 (22 Dec
  2026) as the lead change for the Izar fork**: non-aggregated leanXMSS attestations
  from a sampled set; temporary until **leanVM** can aggregate.
- Research alternative: **"Transient Quantum Resistance"** ([eprint 2026/1660](https://eprint.iacr.org/2026/1660))
  — keep BLS with SNARK-verified *transitional* security.

**Vitalik/strawmap lineage:** the Aug 19 update added the **MV-PQ** (minimum viable
post-quantum) milestone at J* — a temporary safeguard to keep Ethereum *operating
through* Q-day with reduced guarantees.

### 3.3 Solana — fastest formal timeline of any L1

- **SIMD-0759** (Blueshift + Anza): **v2 transaction format with typed signers** —
  each signer names its signature scheme; first new scheme **ML-DSA-44** (FIPS 204).
  Ships in **Solana 3.0**; v2 transactions live on **edgenet** since **October 2026**.
- **PQ Key Registry** (native program, `solana-program/pq-key-registry`): maps a
  wallet's Ed25519 pubkey to a **set of PQ pubkeys** (e.g., Falcon-512 + ML-DSA-44 +
  SLH-DSA-128s registered simultaneously — no single scheme is a point of failure).
  Keys derived from the existing seed phrase; **addresses do not change**; pulled
  forward to **December 2026**.
- **Timeline (Solana Foundation, 17 Dec 2026 roadmap):** post-quantum **asset security**
  on mainnet by **February 2027**; **post-quantum consensus** by **end of 2027**.
- **SIMD-0782** (0xNyk, 20 Dec 2026) — the **Q-day emergency plan**: feature gates
  `qday_disable_ed25519` + `qday_registry_recovery` activate together at a "Q-Day
  Cutover Snapshot Slot" (last pre-forgery slot chosen by **social consensus**);
  validators restart from that AccountsDB snapshot and **reject 100% of Ed25519
  signatures**; recovery uses scheme byte **0xFE** with a PQ pubkey + signature +
  **160-byte membership proof**.
- Ecosystem: transaction size limit proposal 8KB → 12KB (PR #791) because PQ signatures
  are bigger; Anza's **Falcon-512 prototype averaged 18,400 TPS**.
- Note from Anza: Solana's Ed25519 and BLS12-381 "are **not affected by the lattice
  research**. It was already known that both are vulnerable to a future quantum
  computer, and this research found no new attack on either."

### 3.4 Cosmos stack

- **Cosmos SDK v0.55 + CometBFT v0.40** support post-quantum signatures (**ML-DSA-65**)
  for validators and user accounts — opt-in per chain. Live on **Dora Vota mainnet
  since October 2026**; **Cosmos Hub has not upgraded yet**.
- Cosmos Labs' **Q1 2027 stack release** will add ML-DSA-65 account + validator keys
  and rekeying support.

### 3.5 Every other chain (snapshot, 24 Dec 2026)

| Chain | Today's sig | Live PQ | Target |
|---|---|---|---|
| **Algorand** | Ed25519 | **Falcon-1024 accounts live since Aug 2026 (v5.0.0)** | Broad quantum resilience end of **2027** |
| **NEAR** | Ed25519 | **ML-DSA-65 opt-in account keys live since 20 Jul 2026** | Validator consensus end of **2027** |
| **Sui** | Ed25519 | **ML-DSA-65 live on mainnet 9 Dec 2026** | Validator sigs **Feb 2027** |
| **Aptos** | Ed25519 default | **Optional SLH-DSA accounts since 21 Dec 2026** | Stage 1 early **2027** |
| **BNB Chain** | ECDSA | ML-DSA + SLH-DSA checks for smart accounts on testnet since 21 Dec 2026 | Checks mid–late Jan **2027** |
| **Cardano** | Ed25519 | **CIP-0206** merged as Proposed 8 Dec 2026 | Emergency plan H1 2027; rest Dec **2029** |
| **Zcash** | ECDSA + ECC shielded | **NU8 live 17 Dec 2026: PQ transparent addresses via Bonsai** — first major PoW network with live PQ signatures; ~97% of ZEC supply has a PQ pathway | Ironwood in-place PQ upgrade **Jan 2027** |
| **Monero** | ECDSA-based | **None; no date** | research-lab issue [#167](https://github.com/monero-project/research-lab/issues/167) |
| **XRPL** | ECDSA/Ed25519 | 4 schemes on experimental network; **AlphaNet ran ML-DSA-44 on 3 Dec 2026** | Full transition by **2028** |
| **TRON** | ECDSA | Optional Falcon/ML-DSA; Falcon-512 on Nile testnet | Q1 **2027** |
| **Tezos** | Ed25519 | **Quantumnet** public PQ testnet since Sep 2026 | No mainnet timeline |
| **Starknet** | ECDSA (STARK proofs already PQ) | Proofs behind txs already post-quantum | 2027 for every component |

TheChainObserver counts **11 blockchains with post-quantum work in the last 90 days**.

---

## 4. Quantum-resistant signature schemes for blockchains

### 4.1 The standardized menu (bytes)

| Scheme | Family | Level | Pubkey | Signature | vs Ed25519 |
|---|---|---|---|---|---|
| Ed25519 (baseline, not PQ) | ECC | — | 32 | 64 | 1× |
| **ML-DSA-44** | Lattice | 2 | 1,312 | 2,420 | 37.8× |
| **ML-DSA-65** | Lattice | 3 | 1,952 | 3,309 | 51.7× |
| **ML-DSA-87** | Lattice | 5 | 2,592 | 4,627 | 72.3× |
| **Falcon-512 (FN-DSA-512)** | Lattice | 1 | 897 | 666 | 10.4× |
| **Falcon-1024** | Lattice | 5 | 1,793 | 1,280 | 20.0× |
| **SLH-DSA-128s** | Hash, stateless | 1 | 32 | 7,856 | 122.8× |
| **SLH-DSA-128f** | Hash, stateless | 1 | 32 | 17,088 | 267× |
| **SHRINCS** (Bitcoin draft) | Hash, semi-stateful | 1 | 48 | 548 (stateful) / 5,777 (stateless) | — |
| **Bonsai** (Zcash NU8) | Hash (SPHINCS+-derived) | — | — | 7,812 | — |

### 4.2 Speed (order-of-magnitude is the point)

- **OpenSSL 4.0.3 on Apple M3 Max**: Ed25519 sign 36 µs / verify 86 µs; ML-DSA-44
  295/60 µs; **SLH-DSA-128s 77.7 ms sign** / 82 µs verify.
- **Blockchain-throughput study** ([arXiv:2611.34229](https://arxiv.org/html/2611.34229v1)):
  crypto throughput ECDSA 18,748 tx/s → Falcon-512 4,251 → ML-DSA-44 4,325 →
  **SLH-DSA 3.58 tx/s**. Ledger growth: ECDSA 6.05 MB → **SLH-DSA 161.76 MB**.
- **Ethereum gas**: ML-DSA-44 ≈ 94.4K gas, ML-DSA-65 ≈ 118.3K, Falcon-512 ≈ 47.8K,
  sphincs-shake-256s ≈ 828.7K.
- **Falcon keygen is slow**: 5.2 ms (level 1) to 16.8 ms (level 5).

### 4.3 Tradeoffs — which scheme fits which blockchain role

- **ML-DSA (Dilithium)** — the default for chains wanting a *standard now*: FIPS 204
  final, integer-only (easy constant-time), fast. Cost: 2.4–4.6 KB sigs. **Adopters:
  Solana (-44), NEAR (-65), Sui (-65), Cosmos (-65), BNB, TRON, Algorand, XRPL test.**
- **Falcon (FN-DSA)** — the *compact* lattice option: smallest PQ sigs (666 B), verify
  as fast as Ed25519. But: **signing relies on floating-point Gaussian sampling — hard
  to make constant-time, vulnerable to timing/power side channels**; FIPS 206 not
  final; portable builds ~20× slower. **Adopters: Algorand (Falcon-1024 live), TRON,
  Solana (registry option), Aptos (validator stage).**
- **SLH-DSA (SPHINCS+)** — the *conservative* option: security rests **only on hash
  functions** (the assumption blockchains already make), tiny 32–64-byte keys, fully
  stateless. Cost: 7.9–49.9 KB sigs, signing 0.5–0.9 s. Chains that name both ML-DSA
  and SLH-DSA keep a hash-based escape hatch if lattice math is weakened. **Adopters:
  Ethereum (leanSPHINCS), Zcash (Bonsai), Aptos, Solana, Bitcoin drafts.**
- **Stateful schemes (XMSS/SHRINCS-stateful)** — compact signatures but the wallet
  **must never reuse a one-time key / must keep exact state**; state loss or reuse =
  fund-lock or key-compromise. **SHRINCS** pairs stateful FXMSS with a stateless
  SLH-DSA fallback *under one public key*.
- **Hybrids** (ECDSA+PQ, or PQ+PQ): secure as long as *either* component holds.
- **Consensus-layer special problem — aggregation:** BLS's native aggregation is
  central to Ethereum's scale (~96-byte aggregate per epoch). Hash-based schemes
  don't aggregate natively. Two answers: **STARK aggregation** (EIP-8530 + leanVM)
  and the **PQ Orbit** interim (EIP-8558), or **transient BLS-with-SNARK-fallback**.

---

## 5. Harvest-now-decrypt-later (HNDL) for blockchains

### 5.1 The short answer: mostly no for transparent chains, yes for privacy and off-chain secrets

HNDL = record encrypted data today, decrypt it when a quantum computer exists.
**NIST's position: "signatures are not vulnerable to HNDL attacks"** — the quantum
risk to coins is a *different* attack (deriving a private key from an already-visible
public key, at the moment a capable machine exists).

- **Transparent chains (Bitcoin, Ethereum, Solana):** transactions are public by
  design. "There is nothing to decrypt"; a ledger replica "does not let anyone take
  coins after the fact." Justin Thaler (a16z crypto): sources including the Federal
  Reserve "**incorrectly claim that Bitcoin is vulnerable to HNDL attacks**… Bitcoin's
  blockchain is public; the quantum threat is signature forgery."
- **The disagreement on record:** a **Federal Reserve staff paper** (Sep 2025)
  concludes HNDL threatens Bitcoin in two ways — "revealing confidential encrypted
  data and stealing funds" — and that privacy of previously recorded transactions
  "cannot be protected by a later upgrade." Thaler and others reject the "stealing
  funds" framing for public data.
- **Where HNDL genuinely applies:**
  - **Privacy chains:** Zcash's **ZIP 2005** states note encryption for Ironwood,
    Orchard, Sapling, Sprout pools "is subject to 'Harvest Now, Decrypt Later'
    attacks." Monero's ECC-based ring signatures/stealth addresses protect historical
    transactions the same way.
  - **Encrypted off-chain data:** node↔node and wallet↔node traffic, RPC/API payloads,
    encrypted mempool content, anything archived today.
  - Coinbase's advisory board: because of HNDL, moving to post-quantum *encryption*
    "is more urgent than the transition to post-quantum digital signatures."

### 5.2 Confidentiality vs authentication — the structural asymmetry

| | Confidentiality (HNDL) | Authentication / signatures |
|---|---|---|
| What the attacker needs | A recording of ciphertext + a quantum computer **at any later time** | A **visible public key** + a quantum computer **at the moment of the attack** |
| Retroactivity | Fully retroactive | **Not retroactive** — "recording transactions today does not enable retroactive theft of funds" |
| Cost of "harvesting" | Free (archive the ledger/traffic) | **Zero and already done** — public keys are *already* public on-chain |
| Clock | Starts at harvest time | Starts at capability time |

The subtle point: the "harvest" phase of HNDL is **already complete by construction**
on transparent chains — every public key is permanently archived by every full node.
That's why the exposed-supply numbers (§2) are the right risk metric.

---

## 6. Quantum computing status and Q-day estimates (late 2026)

### 6.1 What has actually been demonstrated

| Milestone | Detail |
|---|---|
| Google **Willow** (Dec 2024) | 105-qubit chip; distance-7 surface code **below threshold**; quantum memory only, no logical Toffoli computation |
| **IBM + UChicago (30 Jul 2026)** | "Quantum advantage" on logical circuits: **70 logical qubits, 2,415 logical two-qubit operations, 468 logical T gates** |
| Quantinuum (Helios) | **48 error-corrected** logical qubits from 98 physical; 99.9995% logical memory fidelity |
| QuEra | 30 logical qubits from 1,000+ physical (2025); **Libra: 256 logical qubits on Amazon Braket, 2028** |
| IBM hardware now | **Nighthawk** (2025): up to 360 qubits; **Nighthawk r3** (11 Nov 2026): 520 qubits, 10,000 operations; **2027: two linked r3 = 1,040+ qubits** |

### 6.2 QC vs CRQC — the distinction that keeps reports honest

- **QC (a quantum computer)** ≠ **CRQC (cryptographically relevant quantum computer)**.
  The standing expert definition (Global Risk Institute) is a machine that **breaks
  RSA-2048 in 24 hours**. Per the 2026 resource estimates, **secp256k1 ECDLP-256 needs
  a *smaller and faster* machine than that** — so a GRI-style CRQC date is an *upper
  bound* on signature-break timing.
- **Quantum advantage ≠ cryptanalysis.** IBM's 2026 "quantum advantage" and Google's
  sampling claims are on non-cryptographic tasks. No full-round AES, ECDSA, Schnorr or
  SHA-256 break has been claimed by any machine.
- **NISQ era:** current machines lack the error correction and depth (10^7–10^8
  Toffoli) for Shor-256. The gap to the attack target is ~1,200 logical qubits vs
  **70 demonstrated** — same order of magnitude, not close.
- **The December 2026 wildcard — AI-assisted cryptanalysis:** Anthropic published four
  lattice papers (30 Nov 2026, with Lean 4 formalization) describing a **quantum
  quasi-polynomial-time algorithm for certain module-lattice problems**. Independent
  review (CIRG, NCSC, NIST, Cloudflare) agrees it is **not practical against any
  standardized parameter set**. Separately, Anthropic and OpenAI disclosed (to the US
  government) weaknesses "in the underlying mathematics" of "some of the cryptography
  that protects the internet" — the algorithms affected were never named. **As of
  26 Dec 2026: no public confirmation that secp256k1 or Ed25519 is broken or
  practically weakened.**

### 6.3 Q-day estimates

| Source | Estimate |
|---|---|
| **Global Risk Institute Quantum Threat Timeline 2025** (26 experts; CRQC = RSA-2048 in 24h) | Within a decade (~2036): **~28% (pessimistic) to ~49% (optimistic)**; experts moved up year on year |
| **Qourat study** (13 Dec 2026) | Practical secp256k1 break: **~4% by 2030**, **~19% by 2035**, **~38% by 2040**, **~63% by 2050**; SHA-256/HASH160 break <0.5% through 2050 |
| **bykaranteli Monte Carlo** (15 Dec 2026) | **12%** probability a key-break-at-rest machine exists by end-2030; **40% by 2032**; **65% by 2035** (median **2033.9**); mempool-fast variant median **2038.9** |
| **Ethereum Foundation** | Plan for Q-day **as early as 2030** — "a deliberately aggressive assumption" |
| **NIST IR 8547** (final, 2026) | Policy clock: quantum-vulnerable PKC **deprecated after 2030, disallowed after 2035**; ECDSA deprecated after 2030 at every strength |

Synthesis: the credible planning window for a key-recovery-capable machine is
**roughly 2030–2040**, with the *mempool-fast* variant later (~2038 median); expert
opinion has been ratcheting **up** through 2025–26, and the Dec 2026 AI-disclosure
event compressed industry timelines.

---

## 7. Notable research, projects and tools

### 7.1 Key papers

- **Babbush, Zalcman, Gidney, … Boneh (Google Quantum AI)** — PRX Quantum, Aug 2026
  ([arXiv:2603.28846](https://arxiv.org/abs/2603.28846)). The reference resource
  estimate + ZK-validated responsible-disclosure model.
- **Khattar et al. (Dec 2026)** — distributed multi-machine Shor, ~21 s/key
  ([arXiv:2612.13694](https://arxiv.org/abs/2612.13694)).
- **"Beyond Cryptographic Vulnerability: The Economic Limits of Quantum Attacks on
  Bitcoin"** ([arXiv:2612.17500](https://arxiv.org/html/2612.17500)).
- **"Cryptocurrencies in the Quantum Age: Migration Paths to PQC"**
  ([arXiv:2608.22924](https://arxiv.org/html/2608.22924)).
- **"Quantum Risk to Bitcoin: A Quantitative, Reproducible Assessment"** (bykaranteli,
  Dec 2026) ([paper](https://bykaranteli.com/research/papers/quantum-risk-to-bitcoin.v1.0.pdf)).
- **"Transient Quantum Resistance, with Application to Ethereum Consensus"**
  ([eprint 2026/1660](https://eprint.iacr.org/2026/1660)).
- **Federal Reserve HNDL paper** (Sep 2025) ([PDF](https://www.federalreserve.gov/econres/feds/files/2025093pap.pdf)).
- **Foundational algorithm papers:** Roetteler et al. ([eprint 2017/598](https://eprint.iacr.org/2017/598)),
  Gidney RSA ([arXiv:2505.15917](https://arxiv.org/abs/2505.15917)), Willow
  ([arXiv:2408.13687](https://arxiv.org/abs/2408.13687)).
- **AI cryptanalysis:** CryptanalysisBench ([arXiv:2607.18538](https://arxiv.org/abs/2607.18538));
  Anthropic lattice papers + Lean formalization.

### 7.2 Projects, tools and trackers

- **Ethereum:** [pq.ethereum.org](https://pq.ethereum.org/), [pq-chain-analysis](https://ethereum.github.io/pq-chain-analysis/),
  [leanVM](https://github.com/leanEthereum/leanVM), [strawmap](https://strawmap.org).
- **Bitcoin:** [BIP-360](https://github.com/bitcoin/bips/blob/master/bip-0360.mediawiki) /
  [BIP-361](https://github.com/bitcoin/bips/blob/master/bip-0361.mediawiki) /
  [BIP-363 SHRINCS](https://github.com/bitcoin/bips/pull/2407) /
  [Waystone](https://delvingbitcoin.org/t/waystone-bitcoin-cryptography-upgrade-proposal/3789).
- **Solana:** [pq-key-registry](https://github.com/solana-program/pq-key-registry),
  [SIMD-0759](https://github.com/solana-foundation/solana-improvement-documents/pull/759),
  [SIMD-0782](https://github.com/solana-foundation/solana-improvement-documents/pull/782).
- **Exposure dashboards:** [Glassnode quantum](https://quantum.glassnode.com/),
  [ChainQuery](https://chainquery.com/reports/quantum-exposure),
  [bykaranteli daily census](https://bykaranteli.com/quantum),
  [TheChainObserver](https://thechainobserver.com/observatory/quantum).
- **Wallets/custody:** [Trezor Safe 7](https://trezor.io/trezor-safe-7) — first
  "quantum-ready" hardware wallet (SLH-DSA-128 + Ed25519 hybrid); **Ledger** ML-KEM/
  ML-DSA in SDK (experimental, June 2026), **Ledger Atom PQ-accelerated secure element
  planned 2027**; **Coinbase** single-use wallet migration (100% BTC by 19 Jan 2027);
  **Binance** cold-wallet moves + $10M commitment.

---

## 8. What this means for an offsec researcher hunting blockchain targets

**Framing rule first:** "Bitcoin/Ethereum is vulnerable to quantum computers" is
**not a vulnerability** — it is an accepted, dated, actively-managed future risk with
funded migration programs on every major chain. Reporting it as a bug wastes a
submission and burns credibility. What *is* reportable lives in the seams the
migration creates:

1. **Migration-implementation bugs are the new attack surface.** Every PQ feature
   shipped in 2026–27 is new signature-verification code: Ethereum's **EIP-8141 frame
   transactions + leanSPHINCS native verifier**, EIP-8483 registration proofs
   (2,264-byte proofs-of-possession), Solana's **v2 typed-signer format**, the
   **pq-key-registry** (32-byte commitments, multi-scheme sets), SIMD-0782's recovery
   path (scheme byte 0xFE, 160-byte membership proofs, restart-fork replay binding),
   Zcash's Bonsai verifier. Look for: signature-scheme confusion, replay across scheme
   switches or across Q-day restart forks, registration/proof-of-possession bypasses,
   fee-payment paths that still require the legacy key, and gas/size-limit edge cases
   when PQ signatures hit block/tx ceilings.

2. **The `ecrecover` assumption is a live contract-audit class.** Smart contracts that
   call `ecrecover` (or reimplement secp256k1 verification) silently assume classical
   signatures forever. When frame transactions / PQ account abstraction land, any
   contract path that authenticates via legacy ECDSA becomes a bypass around a migrated
   account — EF's guidance: "retiring a legacy key has to close **both** transaction-
   level and contract-level paths." Run/extend **pq-chain-analysis**-style checks;
   audit signature-based access control (ownership, roles, permits, session keys) in
   any protocol whose accounts may migrate.

3. **Stateful-scheme misuse is a fund-loss bug class.** XMSS/SHRINCS-stateful security
   depends on never reusing a one-time key and never losing the counter. Wallet
   firmware, multisig coordinators, and smart-account modules that integrate
   SHRINCS/leanXMSS need state-loss recovery design reviewed *before* shipping. A
   state-reuse bug here is equivalent to an ECDSA nonce-reuse bug: total key compromise.

4. **Q-day emergency plans are governance/oracle surface.** SIMD-0782's cutover depends
   on a "Q-Day Cutover Snapshot Slot chosen by social consensus" and validator restarts;
   Ethereum's plan forcibly exits unregistered validators. Attack surface: coordination
   failures, snapshot-selection manipulation, recovery-transaction replay across
   competing restarts, and the economic pressure such plans create.

5. **HNDL is in scope for privacy protocols and encrypted channels — not for
   transparent-chain "theft".** If you hunt privacy tech (Zcash shielded pools, Monero,
   encrypted mempools, RPC/TLS, archived node traffic), retroactive decryption of
   *historical* confidential data is a legitimate, documented threat (ZIP 2005 admits
   it). Conversely, don't sell "HNDL on Bitcoin" — the consensus is that signatures
   aren't HNDL-vulnerable and public data isn't retroactively exposed.

6. **Classical curve breaks bite first — BN254 is the template.** The 6 Dec 2026 EF
   warning (BN254 insecure "including against classical, non-quantum attackers")
   created an immediate, actionable target class: every SNARK/zk system, mixer, and
   privacy protocol on BN254. The generalizable lesson: **curve/assumption-specific
   classical cryptanalysis produces same-day, high-impact findings** — watch for
   pairing-curve and lattice-parameter breaks, not just "quantum someday."

7. **Exposure measurement is a legitimate research craft.** Nonce-based key-reveal
   detection on EVM chains, UTXO script classification, cross-chain key correlation
   (the Bitint 19% finding), and per-scheme exposure accounting are all reproducible,
   publishable research. For custodians/exchanges with bug bounties, *operational*
   key-hygiene failures (reuse, reused deposit addresses, exposed multisig keys) remain
   classic findings — quantum just gave them a deadline narrative.

8. **Scam surface is live now.** EF warns that products sold as "making your account
   quantum-safe now" — including free/discounted migration services and EIP-7702-only
   "fixes" — can **lock users out of their accounts**. Fake quantum-safe wallets, fake
   PQ migration sites, and phishing around the migration wave are reportable
   abuse/brand-safety targets.

9. **Disclosure discipline.** If you ever find something that *looks* like a classical
   break of secp256k1/Ed25519 or a broken PQ parameter set: Google's Mar 2026 model is
   the emerging norm — engage the government, withhold the circuit/attack details,
   publish a ZK proof of the claim's validity, and give migration programs time.

**Numbers worth memorizing:** ~1.2–1.5k logical qubits / 70–90M Toffoli / <500k
physical qubits / minutes = the secp256k1 attack budget (Google 2026); 70 logical
qubits demonstrated (IBM/UChicago Jul 2026); 28–49% GRI expert probability of a CRQC
by ~2036; BTC exposure peaked ~36% (7.2M BTC) Dec 2026 → ~27–28% (5.5M BTC)
post-migration; ETH exposure ~34.4% (42M ETH, ~$72B); ML-DSA-44 = 1,312/2,420 bytes;
Falcon-512 = 897/666; SLH-DSA-128s = 32/7,856; SHRINCS = 48/548–5,777; NIST deprecates
ECC signatures after 2030, disallows after 2035 (IR 8547).

---

*Report compiled 26 December 2026 from the sources cited inline. Exposure figures and
Q-day estimates are point-in-time measurements and forecasts, not facts about
present-day breakability; no source consulted reports a working quantum (or confirmed
classical) break of secp256k1 or Ed25519 as of this date.*