# solana-poc-v6 census — 2026-12-01

A read-only census of public Solana PoCs against `realism-gate 1.5.4`. Counts
only: **no labels, no scorer, no precision number.** Written 2026-12-01
(Europe/Budapest). Branch `p4/v6-census`; local only, not pushed, no PR.

## 0. Provenance

| Item | Value |
|---|---|
| Branch | `p4/v6-census` from `origin/main` (`35ca3d9561b7b76333897b80d9171a15e3840802`) |
| Census binary | `realism-gate 1.5.4`, built `--release --locked --bin realism-gate` |
| Binary sha256 | `cd76843f9bafedd1ac355190360c0c36553fa46d3660ac7ef083b76ab6c79070` |
| Corpus | the 40 P1 sources, pinned by commit (`corpus.json` sha256 `ba9079a8ffd9f82a65bfd3c847ed8c6f16203231fb7d485947c07027d5a99ded`) |
| Inventory | 103 units, 4 duplicates, 99 counted; sha256 `4671efaadcfc1283779ec013e2464af2c3bcedef48b6382450efcffdb33b548e` |
| Split seed | `rg-solana-poc-v6-2026-12-01` |
| Sample seed | the same (`corpus.seed`) |
| Sample | 102 J+X flags, all sampled (no rule/source over the 30 cap); sha256 `7c9bae9be388533396b284d767de20f047eb1a202fe6f63bc9197545de4cb437` |
| Toolchain | `cargo +1.95.0-x86_64-pc-windows-gnu`, `-j 2`, private target dir `_p4-target` |

The inventory's drift from the P1 pre-registration text is recorded, not
hidden: P1's `inventory.json` at `p1/poc-corpus-2026-11-25` carries 103 units
but the earlier prompt expected 82 X. The rebuilt v6 inventory reproduces
**99 counted = J 12, X 82, NC 5**, matching `PREREGISTRATION.md`. The difference
was the P1 inventory's own later state, not a v6 change.

## 1. Units

| Tier | Units | Readable | k/n (Wilson 95%) |
|---|---:|---:|---|
| J | 12 | 8 | 66.7% [39.1–86.2] |
| X | 82 | 82 | 100.0% [95.5–100.0] |
| J+X | 94 | 90 | 95.7% [89.6–98.3] |
| NC | 5 | 5 | 100.0% [56.6–100.0] |

By kind (J+X only; NC counted separately):

| Kind | Readable | k/n |
|---|---|---|
| test-file | 73 | 98.6% [92.7–99.8] |
| test-fragment | 3 | 100.0% [43.9–100.0] |
| rust-unit-test | 4 | 100.0% [51.0–100.0] |
| script | 3 | 50.0% [18.8–81.2] |
| binary-main | 5 | 100.0% [56.6–100.0] |
| ctf-solve-program | 2 | 100.0% [34.2–100.0] |

(J's readable count is higher than P1's 1/12: the reader fixes after 1.0.4
turn fragments and unit tests into readable units. That is a readability
change, not a precision claim.)

## 2. Freshness audit

`git log --oneline 6019773..35ca3d9 -- crates/rg-rules crates/rg-model` lists
every rule/model change since the P1 frozen commit. The ones that cite or
consume the P1 labels or the P1 study:

| Commit | Subject | P1-linked? |
|---|---|---|
| `7779ce2` | fix(solana): read the PoCs judges receive, and stop the eight false positives | **Yes**: the "eight false positives" are P1's labelled FPs |
| `a371bb4` | feat(measured): ship the Solana PoC held-out numbers; release 1.1.0 | **Yes**: ships the P1 held-out numbers into `measured.json` |
| `89e8677` | docs(precision): publish the Solana PoC measurement and correct P1's claim | **Yes**: publishes P1's result |
| `d4bc4bd` | feat(precision): publish measured rule status and the P1 evidence | **Yes** |
| `5888284` | fix(solana): evaluate RG09 constants, track RG10 baselines, narrow RG04/RG06 | **Yes**: `PRECISION-FIXES-2026-11-30.md` says it fixes the L19-labelled FPs on the P1/v3-v4 pool |
| `a5c6fd0`, `eb46211` | RG02/RG03 bind the authority holder (F1) | Yes: tuned on the DEV error classes drawn from the same pool |
| `fcc401c`, `6eee2d9`, `4cb7e38`, `e72de32` | model, workspace split, release plumbing | No rule-logic change |

**Result: the P1 pool is in-sample for RG01, RG02, RG03, RG04, RG06, RG09 and
RG10.** The rules that changed most (RG01/RG02/RG03/RG04/RG06/RG09/RG10) were
changed *because of* labels on exactly these units. `solana-poc-v6` is new to
v3/v4/v5, but it is **not held-out** for these rules. Any FINAL cell built on
it would be in-sample, and must be reported as such or not reported as held-out
at all.

Under the prompt's rule ("if a rule used the P1 labels, the pool is in-sample
for that rule"), the census cannot certify a fresh FINAL cell for those rules.

## 3. Census counts (v1.5.4)

Flags by rule × language, over all 99 units (114 flags total; 102 on J+X, 12 on
NC):

| Rule | rust | typescript | javascript |
|---|---:|---:|---:|
| RG01 | — | 2 | — |
| RG02 | 8 | 1 | — |
| RG03 | 1 | — | — |
| RG06 | 1 | — | — |
| RG08 | 22 | 52 | 4 |
| RG09 | 1 | 13 | — |
| RG10 | 3 | 3 | — |
| RG11 | — | — | 3 |

J+X flags per split (source-level split):

| Split | Sources | Counted units | J+X flags |
|---|---:|---:|---:|
| DEV | 12 | 53 | 47 |
| V1 | 9 | 11 | 7 |
| V2 | 6 | 6 | 3 |
| FINAL | 10 | 29 | 45 |

FINAL PoC flags by rule × language:

| Rule | rust | typescript |
|---|---:|---:|
| RG01 | — | 1 |
| RG02 | 6 | — |
| RG03 | 1 | — |
| RG06 | 1 | — |
| RG08 | 11 | 22 |
| RG09 | — | 1 |
| RG10 | 1 | 1 |

FINAL per source (units, flags):

| Source | Units | Flags |
|---|---:|---:|
| solana-security-patterns | 10 | 23 |
| cs-alphar2--soteria | 6 | 10 |
| neodyme-solana-ctf | 5 | 7 |
| cs-solizardking--clawd-percolator | 1 | 3 |
| cs-captainlevi2k04--solaudits | 2 | 1 |
| cs-zsh28--rektoff | 1 | 1 |
| cs-hifey62--solana-security-pitfalls | 1 | 0 |
| cs-justuzair--audits | 1 | 0 |
| cs-mm88nl-web--casi-app | 1 | 0 |
| cs-onlybolu--solana-security-examples | 1 | 0 |

Pooled PoC flags, top two sources: `solana-security-patterns` 23 (22.5%) and
`cs-danielasaboro--solana_badger` 18 (17.6%) — **together 40.2% of all 102
pooled PoC flags.**

## 4. Go / no-go

**A FINAL cell needs at least 60 labelled J+X flags from at least 4 source
clusters, after the sample cap.**

What the census reaches on the v6 corpus:

- FINAL has **45 J+X flags from 6 source clusters with a flag** (10 clusters
  with units). Clusters: 6 ≥ 4 — **the cluster bar is met.**
- **45 < 60 — the flag bar is not met.**

And the freshness audit makes the flag count moot for a held-out claim: the
rules were tuned on these labels, so even 45 would be an in-sample number for
RG01/RG02/RG03/RG04/RG06/RG09/RG10.

**Decision (per B5, written before any label):** the v6 census **cannot**
reach the FINAL bar with a held-out claim. Do **not** lower the bar. Take
option **(b)** of the prompt: pre-register a **PARTIAL / descriptive** Solana
claim, and reserve a genuine held-out option as **(a)** — screen sources
published after 2026-11-25 for a future FINAL — which this session does not
build. The pre-registration draft
(`eval/rounds/solana-v6.json`) states PARTIAL and the in-sample status of every
rule the audit touched.

## 5. Exact commands run

```
# census binary
CARGO_TARGET_DIR=...\_p4-target CARGO_BUILD_JOBS=2 \
  cargo +1.95.0-x86_64-pc-windows-gnu build --release --locked --bin realism-gate -j 2
sha256sum ...\_p4-target\release\realism-gate.exe
#   cd76843f9bafedd1ac355190360c0c36553fa46d3660ac7ef083b76ab6c79070

# inventory (rebuilds from cache and the checkouts; asserts v3/v4/v5 overlap)
python -I eval/solana-poc-v6/inventory.py --no-overlap
#   99 counted: J 12, X 82, NC 5; 0 overlapping dedupe keys in v3, v4, v5

# census
python -I eval/solana-poc-v6/run.py <abs>/_p4-target/release/realism-gate.exe
#   99 units, 95 readable, 114 flags (102 on PoCs), 102 sampled
```

## 6. What is not verified / not done

- **No network fetch was re-run.** The P1 cache (`.corpus/solana-poc/`) was
  already present and complete (46 dirs; all 45 source pins resolve), and the
  extracted work tree was present; v6 points at them through a junction
  (`.corpus/solana-poc-v6`). `fetch.sh --check` was **not** re-run in this
  session, so the pin verification is inherited from P1, not re-established
  here. Re-run `fetch.sh --check` and `inventory.py --check` before relying on
  the hashes in a FINAL freeze.
- **No labels were collected.** The 45 FINAL flags are unlabelled counts. There
  is no precision number and this report claims none.
- **No V2/FINAL unit was read or tuned.** The census ran every counted unit
  once, counts only; nothing was sampled for tuning.
- The `run.py` output is named by `frozen_rule_version`; the P1 copy wrote
  `v1.0.4.jsonl` until `corpus.json` was repointed to `1.5.4`. The committed
  `corpus.json` carries `1.5.4`, so a re-run reproduces `runs/v1.5.4.jsonl`.
- The visible local-flag counts (RG08 dominating, RG02 next) are counts, not
  rates, and are expected from the audit: the rules were tuned on this pool.
