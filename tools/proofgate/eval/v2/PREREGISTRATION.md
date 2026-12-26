# v2 pre-registration — mutation recall, corpus runs and invariance

Committed 2026-12-02 **before any Phase C result was produced**. Everything
below is fixed. A later change is a dated amendment at the bottom, never a
silent edit. This follows `eval/M1_PREREGISTRATION.md`, with the M1 failures
(the synthetic suite, the in-sample "held-out" labels, the ignored
`only_new_vs`) corrected in the design rather than the prose.

## 0. The frozen tool

| Field | Value |
|---|---|
| Frozen commit | `134d05185eea47ca440b72d7054f4d96a1a307d4` (`main`, 2026-12-02) |
| Tool version | `1.5.6` (`Cargo.toml`; no bump) |
| Build | `cargo +1.95.0-x86_64-pc-windows-gnu build --release --locked` |
| Binary | `target/release/realism-gate.exe` |
| Binary SHA-256 | `96ffbcf94a0524f1939d7bcf247e2cac3e7f15081399641214baffe4dd4d1fc7` |

Rule code is **frozen at that commit** for every held-out number. A release
artefact from the release workflow is not byte-identical to this
host-specific Windows GNU build; every number names the binary whose hash is
in this table. A tuning-half miss may motivate a defect fix; the fix goes in
a new PR, the frozen commit moves in a dated amendment, and the held-out
number is reported for the new commit only. Binaries are never mixed in one
table.

## 1. Corpora (pinned commits, never vendored)

Solidity (`eval/corpus.json`); `only_new_vs` is honoured as `eval/corpus.py`
selects it:

| Corpus | Repository | Commit | Licence | Files |
|---|---|---|---|---|
| in_sample | SunWeb3Sec/DeFiHackLabs | `2c99b565ae24ea2006adf181da20c4419b3edc30` | Apache-2.0 | 891 |
| later | SunWeb3Sec/DeFiHackLabs | `d4bd931e758a375ed7fcecf52322dfeab54f8c0d` | Apache-2.0 | 70 new |
| fresh | SunWeb3Sec/DeFiVulnLabs | `f61f6ee5c3f89eb7685030647f8df19997596f8b` | none stated | 57 |

Solana (`eval/solana-poc-v6/corpus.json`): 45 sources pinned by commit and
`listing_sha256`, seed `rg-solana-poc-v6-2026-12-01`. Quoted from its README:
the pool was built and labelled by the project author and drove the rule
changes between 1.0.4 and this census, so it is **in-sample** for those rules.
It is never called held-out.

Move: `tests/fixtures/good/*.move` and `tests/fixtures/move/good/*.move`.
These are committed fixtures, not a corpus; the brief's mutation set explicitly
includes them as sound sources.

**Excluded:** `eval/solidity-poc-v3/` (near-copies of opened DeFiHackLabs
tests), `eval/near-poc-v1` (X-tier, exploit-by-construction), and any
report-only judging repository with no source files.

Fetching is `eval/fetch.sh` / `eval/solana-poc-v6/fetch.sh`; the cache is
gitignored. Public sources only. No new corpus is added in this round; that is
recorded as a deviation, not a result.

## 2. Recall set built by mutation (C1)

### 2.1 Sources and split

A source PoC is eligible for a `(rule, language)` cell when the frozen binary
reports **no active finding for that rule** on it and the file parses without
error. The source is a whole file; a file is never split between halves.

**Split by source**, committed seed `rg-v2-mutation-2026-12-02`:
`int(sha256(seed + "|" + source_id)[:8], 16) % 100` -> `0-49` tuning,
`50-99` held-out. `source_id` is the repository-relative path. Sources are
assigned before any mutant is generated. The held-out half is not opened
until the tuning half is finished and every tuning-driven fix is merged and
the frozen commit amended. No source is in both halves.

The superseded `eval/recall-mutation-v1/` is a **synthetic regression suite**,
not a recall measurement; it is kept and labelled as such.

### 2.2 Operators

Each operator injects exactly the defect the rule claims to catch, into a
sound real PoC. The set actually implemented and run in this round:

| Rule | Language | Operator | Validity predicate |
|---|---|---|---|
| RG08 | solidity | delete every assertion statement (`assert*`, `assertEq`, `assertTrue`, `assertGt`, `require`) from the exploit test | the file still has a test body; the target rule was silent on the base and fires on the mutant |
| RG08 | rust | delete every `assert!`/`assert_eq!`/`assert_ne!` in the test | same |
| RG08 | typescript | delete every `assert.*` / `expect(..)` statement in the test | same |
| RG08 | move | delete every `assert!` in the `#[test]` | same |
| RG09 | solidity | `assertEq(a, b)` -> `assertEq(a, a)`; `assertTrue(x)` -> `assertTrue(true)` | the mutant parses and the target rule fires |
| RG09 | rust | `assert_eq!(a, b)` -> `assert_eq!(a, a)`; `assert!(x)` -> `assert!(true)` | same |
| RG09 | typescript | `assert.equal(a, b)` -> `assert.equal(a, a)`; `assert.ok(x)` -> `assert.ok(true)` | same |
| RG10 | solidity | delete the before-value binding and replace its uses with `0` in a directional assertion | same |
| RG10 | rust | same, on the `let before = ...` / `assert!(after > before)` shape | same |
| RG10 | typescript | same, on the `const before = ...` / `expect(after).to.be.gt(before)` shape | same |
| RG11 | solidity | `vm.createSelectFork(url, block)` -> `vm.createSelectFork(url)` | same |

Cells not in this table are **not done** and are listed as such. They are not
reported as zero recall or as covered.

### 2.3 Validity

A mutant counts only if it parses and contains the injected defect. Every
operator is checked by reading a seeded sample of at least 10 mutants per
operator (or all, if fewer); invalid, non-parsing and equivalent mutants are
excluded with a one-line reason. The validity rate per operator is reported.
The parse check is the frozen binary's own parse-error list for the file.

### 2.4 Metrics

- Recall per `(rule, language, split)` = detected / valid, Wilson 95%,
  `z = 1.959964`.
- A cell with fewer than 10 valid mutants is reported as `k/n`, not a rate
  headline.
- Tuning and held-out are separate tables. Every miss is grouped by cause:
  (a) the operator did not inject the defect, (b) the rule's pattern does not
  match the source's spelling, (c) the rule's model lost the fact, (d) other.
- Pooled numbers are shown with the per-cell table, never instead of it.

### 2.5 Handling misses

A tuning-half miss may motivate a defect fix under the Phase A rules (a test
that fails, the smallest fix, the test passes, the full gate). It never
motivates a severity, default, flag or rule-meaning change. The held-out
number is reported for the frozen commit only.

### 2.6 Artefacts

`eval/v2/recall.py` (generator and runner), `eval/v2/recall/` (per-mutant
manifest with seed, operator, source path and commit; generated mutant files
are not committed), `eval/v2/recall/results.json` and `results.md`, and
`--check` to reproduce every count from the frozen binary.

## 3. End-to-end runs (C2)

For each pinned corpus: URL, commit, licence, file count, files
read/skipped/unreadable and why, panics, timeouts, run time, peak memory,
findings per rule and severity, and **concentration** (the share of a rule's
findings in its top source). Any rule with >25% of a corpus's findings, any
source with >50% of a rule's findings, and any rule whose count moved by >2x
between releases is an anomaly and is reviewed before the table is final.
Precision, if estimated, is a **model-labelled** sample under the
`eval/README.md` rubric, kept apart from human labels.

## 4. Invariance (C3)

The relation set over a seeded sample of at least 50 files per corpus (or all,
if fewer): alpha-renaming of locals, helpers, test titles, modules and
contracts; instruction/setup-word renames in first, middle and last
transaction positions with the expected effect pinned; reordering independent
statements and tests; inlining and extracting a helper; moving and renaming
files; whitespace and comments. Violation rate per relation with Wilson 95%.
A violation is a defect or a documented exception listed with its reason.

## 5. Metrics and failure criteria

Every number is k/n with its Wilson 95% interval, marked **in-sample** or
**held-out**, and **model label** or **human label**.

A result is a **failure** if:

1. any mutant, fixture or corpus input causes a panic, a hang or a timeout on
   the frozen binary;
2. two runs of the same input differ (output not byte-identical);
3. any JSON/SARIF output violates schema 1 or SARIF 2.1.0;
4. a held-out recall cell the tool claims to cover has a Wilson lower bound
   below 0.50;
5. an invariance relation has a non-zero violation count not listed as a
   documented exception.

Failures (1)-(3) are Phase A defects and are fixed, not reported as a result.
(4) and (5) are reported as the round's result and are never repaired by
changing a rule's meaning.

## 6. Freeze record

| Field | Value |
|---|---|
| Frozen commit | `134d05185eea47ca440b72d7054f4d96a1a307d4` |
| Binary SHA-256 | `96ffbcf94a0524f1939d7bcf247e2cac3e7f15081399641214baffe4dd4d1fc7` |
| Mutation seed | `rg-v2-mutation-2026-12-02` |
| Opened held-out slices | none |

## Amendments

(none yet)
