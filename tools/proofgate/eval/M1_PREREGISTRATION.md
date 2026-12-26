# M1 pre-registration — mutation recall, corpus runs and invariance

Committed 2026-12-01 **before any held-out unit was opened, run or labelled**
for this round. The bullets below are fixed; a later change is a dated
amendment at the bottom, never a silent edit. This follows the style of
`eval/P2R_PREREGISTRATION.md`.

## 0. The frozen tool

| Field | Value |
|---|---|
| Tool commit | `597012a` (D2 fix PR; rules frozen at this tree) |
| Tool version | `1.5.6` (`Cargo.toml`; no bump in this round) |
| Binary | `realism-gate.exe`, `cargo +1.95.0-x86_64-pc-windows-gnu build --release --locked` |
| Binary SHA-256 | `e404377fde9256c99cc0e27291a15f8af5ca90c55e5ddb78874c2a9011620e8a` |
| Rule code | **frozen** at that commit for every held-out run |

The binary above is host-specific (Windows GNU linker); the release artefact is
not byte-identical to it. Every number this round is produced by the binary
whose hash is in this table, and the reproduce command names it. A later rule
change (recall misses on the *tuning* half may motivate one, §2.5) moves the
frozen commit forward in a dated amendment and the held-out number is reported
for the new commit only.

## 1. Corpora (pinned commits, never vendored)

Solidity (`eval/corpus.json`):

| Corpus | Repository | Commit | Licence | Files |
|---|---|---|---|---|
| in_sample | SunWeb3Sec/DeFiHackLabs | `2c99b565ae24ea2006adf181da20c4419b3edc30` | Apache-2.0 | 891 |
| later | SunWeb3Sec/DeFiHackLabs | `d4bd931e758a375ed7fcecf52322dfeab54f8c0d` | Apache-2.0 | 70 new |
| fresh | SunWeb3Sec/DeFiVulnLabs | `f61f6ee5c3f89eb7685030647f8df19997596f8b` | none stated | 57 |

Solana (`eval/solana-poc-v6/corpus.json`): 40 sources pinned by commit and
`listing_sha256`, seed `rg-solana-poc-v6-2026-12-01`. **Caveat, quoted from its
README:** the pool was built and labelled by the project author and drove the
rule changes between 1.0.4 and this census, so it is **in-sample** for those
rules. A number from it is reported as in-sample and never called held-out.

**Excluded:** `eval/solidity-poc-v3/` (its README: all 35 units are near-copies
of opened DeFiHackLabs tests; no slice is opened, no number is computed from
it). `eval/near-poc-v1` is X-tier only (exploit-by-construction) and is
reported separately, never pooled with J.

Fetching is `eval/fetch.sh` / `eval/solana-poc-v6/fetch.sh`; the cache is
gitignored. Public sources only.

## 2. Recall set built by mutation (2.1)

### 2.1 Sources and split

- **Sources:** a PoC is eligible when the frozen binary reports no active
  finding on it and a human/model read judges it sound. Pools:
  `tests/fixtures/good/`, `tests/fixtures/bad/` (the *undefective* sibling is
  not used), and the pinned corpora above.
- **Split by source**, committed seed `rg-m1-mutation-2026-12-01`:
  `int(sha256(seed + "|" + source_id)[:8], 16) % 100` -> `0-49` tuning,
  `50-99` held-out. A source is wholly in one half; no unit is split.
- The held-out half is **not opened** until the tuning half is finished and
  any tuning-driven fix is committed and the frozen commit amended.

### 2.2 Operators (one or more per rule; each injects the rule's defect)

| Rule | Operator |
|---|---|
| RG01 | grant the attacker the role the setup already grants a non-attacker (or make the attacker the role holder by a `set_authority`-style call) |
| RG02 | make the exploit step sign/send as the role holder |
| RG03 | make the deployer wallet run the gated exploit step |
| RG04 | add a storage/account write to the protocol account in the exploit |
| RG05 | load mock-named program code at a real program's address |
| RG06 | fabricate a balance (lamports/token) for the account read by the assertion |
| RG08 | delete the assertion |
| RG09 | make the assertion tautological (`assert!(true)`, `assert_eq!(x, x)`) |
| RG10 | remove the before-value read, leaving one post-attack read |
| RG11 | point the client/ fork at a live URL with no pin |
| RG20 | remove a citation the PoC makes |

Renaming operators (lesson 1), applied to **already-defective** inputs:
`withdraw` -> `initializeWithdraw`, `mint` -> `sync`, and a helper renamed to
and from a setup word (`fund`, `init`, `create`, `setup`, `deploy`).

### 2.3 Validity

A mutant counts only if it contains the injected defect. Each operator is
checked on a sample by reading the result; equivalent or invalid mutants are
excluded with a reason. A mutant that fails to parse, compile or type-check
where that can be checked is excluded.

### 2.4 Metrics

- Recall per `(rule, language, half)` = detected / valid mutants, Wilson 95%
  interval, `z = 1.959964`.
- A cell with `n < 5` is a count, never a percentage headline.
- Tuning and held-out are separate tables; misses are grouped by cause.

### 2.5 Handling misses

A tuning-half miss may motivate a fix under the Phase 1 rules (a test that
fails, the smallest fix, the test passes). It never motivates a severity,
default, flag or rule-meaning change. The held-out number is reported for the
frozen commit only.

### 2.6 Artefacts

`eval/recall-mutation-v1/` with the generator, the mutant manifests (seed,
operator, source path and commit) and `run.py --check` that reproduces every
number. Mutant files themselves need not be committed.

## 3. End-to-end runs on the corpora (2.2)

For each pinned corpus: files read vs skipped vs unreadable (and why), panics,
timeouts, run time, peak memory, findings per rule and severity, and how many
tests hit the no-exploit-step fallback (lesson 3).

**Precision is not measured here.** Any flags sampled for labelling are
**model labels** under the `eval/README.md` rubric, kept separate from the
human-labelled tables in `docs/precision.md`.

## 4. Invariance tests (2.3)

Property tests over every committed fixture and a sample of each corpus, so
they run in CI:

- alpha-renaming of locals, helpers, test titles and modules;
- instruction names to and from setup words (`init`, `create`, `fund`, `mint`,
  `setup`, `deploy`, `update config`, ...), with the expected effect pinned
  wherever a rule documents that it reads the name;
- whitespace, comments and formatting;
- reordering independent statements and test functions;
- inlining or extracting a helper with no other change;
- moving/renaming a file (for findings other than the path itself);
- the same PoC in two harness styles where both frontends support it.

Each violation is a defect (Phase 1 rules) or a documented exception listed in
the test with its reason. The violation rate per relation is reported.

## 5. Metrics and failure criteria

Every number is k/n with its Wilson 95% interval, marked **in-sample** or
**held-out**, and **model label** or **human label**. Labels assigned by an
agent or a model are model labels, never human.

A result counts as a **failure** if any of these holds:

1. any mutant, fixture or corpus file causes a panic, a hang or a timeout on
   the frozen binary;
2. two runs of the same input differ (output is not byte-identical);
3. any JSON/SARIF output violates schema 1 or SARIF 2.1.0;
4. a held-out recall cell the tool claims to cover has a Wilson **lower**
   bound below 0.50;
5. an invariance relation has a non-zero violation count not listed as a
   documented exception.

Failures (1)-(3) are Phase 1 defects and are fixed, not reported as a result.
(4) and (5) are reported as the round's result and never repaired by changing
a rule's meaning.

## 6. Freeze record

| Field | Value |
|---|---|
| Frozen commit | `597012a` |
| Binary SHA-256 | `e404377fde9256c99cc0e27291a15f8af5ca90c55e5ddb78874c2a9011620e8a` |
| Mutation seed | `rg-m1-mutation-2026-12-01` |
| Opened held-out slices | none |

## Amendments

### 2026-12-02 — D2 fixed; freeze moved to `597012a`

The helper-contract RG02 false negative (D2) is fixed: RG02 reads a function of
a contract the PoC defines in its own file, and only RG02 changes. The frozen
commit and binary are moved to `597012a` / `e404377f…`; every §2-§4 number was
re-run with that binary. The corpus counts are unchanged (658 / 665 / 64
findings) and the golden manifest is byte-identical, so no result here moved.
Still **in-sample**; no held-out slice was opened.

### 2026-12-01 — Phase 2 executed as in-sample only

The mutation cases did not exist when this file was committed, and they were
all authored and run in one pass afterwards. The tuning/held-out split is
reported as assigned, but **neither half was protected**: every case was
executed together, and no rule code changed as a result. Both halves are
therefore **in-sample**, and no cell here is a held-out number.

The mutation set covers RG01-RG03 and RG04, RG06, RG08, RG09, RG10, RG11 (not
the declaration rules RG12-RG20), with 14 cases and one per `(rule, language)`
cell. A `1/1` cell's Wilson interval is `[0.21, 1.0]`; it is not a rate.

The corpora were fetched and run (§3) and the invariance sample was run (§4);
the results are in `eval/e2e-v1/` and `eval/invariance-v1/`. All are in-sample
or corpus counts, not precision. No severity, default, flag or rule meaning
changed.
