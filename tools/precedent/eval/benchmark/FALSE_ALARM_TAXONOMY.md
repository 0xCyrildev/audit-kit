# False-alarm taxonomy (P3 A1), mechanical part

Status: **half done.** The reader-free features (pre-registered as M5a in
`eval/P3_AMENDMENT_1.md`) are measured below. The class labels of M5 (same
function different bug, shared library symbol, contract name only, generic
term, boilerplate) need two readers and are **not done**: no human rows exist
and no AI rows were produced in P3.

Everything here is **in-sample**. Nothing here picks a Phase C rule.

## Reproduce

```bash
for c in eval/benchmark eval/benchmark/*/; do python eval/benchmark/fetch.py --corpus-dir "$c"; done
cargo build --release --locked
python eval/benchmark/fa_features.py --bin target/release/priorart          # writes fa_features.json
python eval/benchmark/fa_features.py --bin target/release/priorart --check  # byte-identical
python eval/benchmark/a2_predict.py                                         # A2 paper table
```

Run of 2026-12-15: binary sha256
`90b8a403e4d8a8fbb5157fbbb046aad52d0ea8b4c137560a7c048fd0520a3e48` (matcher
unchanged since 0.1.3). **All six corpora passed the reproduction gate**: the
re-run's alarming paid+unique findings and duplicate hits equal each committed
`results.json` (false alarms 15, 8, 6, 3, 4, 9; duplicate hits 35, 87, 38, 40,
23, 32) [Certain].

Rows: 45 false alarms (all of them, six corpora) and 45 rank-1 true
duplicates (seeded per-corpus sample, `p3-a1:<corpus>`).

## Features, pooled (Wilson 95%)

| feature | false alarms | rank-1 true duplicates |
|---|---|---|
| a shared identifier is in the title | 4/45 = 8.9% [3.5-20.7] | 11/45 = 24.4% [14.2-38.7] |
| shared identifiers only in links/recommendation | 0/45 = 0.0% [0.0-7.9] | 0/45 = 0.0% [0.0-7.9] |
| a shared identifier is a path or file name | 13/45 = 28.9% [17.7-43.4] | 24/45 = 53.3% [39.1-67.1] |
| every shared identifier is in > 20% of the corpus's findings | 0/45 = 0.0% [0.0-7.9] | 0/45 = 0.0% [0.0-7.9] |
| a shared identifier is in code | 45/45 = 100.0% [92.1-100.0] | 45/45 = 100.0% [92.1-100.0] |
| a shared identifier is in body prose | 15/45 = 33.3% [21.4-47.9] | 27/45 = 60.0% [45.5-73.0] |
| exactly two shared identifiers (the minimum) | 14/45 = 31.1% [19.5-45.7] | 3/45 = 6.7% [2.3-17.9] |

Per corpus (counts; most cells are n < 5 or close to it). C1-C6 are the corpora
in the order of CORPORA in fa_features.py; the JSON keeps the directory ids:

| corpus | FA | TD | FA title | TD title | FA two shared | TD two shared |
|---|---:|---:|---|---|---|---|
| C1 | 15 | 15 | 0/15 | 0/15 | 7/15 | 2/15 |
| C2 | 8 | 8 | 1/8 | 6/8 | 2/8 | 0/8 |
| C3 | 6 | 6 | 2/6 | 2/6 | 1/6 | 0/6 |
| C4 | 3 | 3 | 1/3 | 2/3 | 1/3 | 0/3 |
| C5 | 4 | 4 | 0/4 | 1/4 | 0/4 | 1/4 |
| C6 | 9 | 9 | 0/9 | 0/9 | 3/9 | 0/9 |

## What separates them (counts, not adjectives)

1. **Bare-minimum overlap.** 14/45 false alarms share exactly two
   identifiers, against 3/45 true duplicates; the intervals do not overlap
   [Likely; in-sample].
2. **Prose and title.** True duplicates more often repeat a shared identifier
   in body prose (27/45 vs 15/45) or the title (11/45 vs 4/45) [Likely].
3. **Paths.** True duplicates more often share a file or path name (24/45 vs
   13/45) [Likely].
4. **Not separating:** code spans (45/45 both), boilerplate-only (0/45 both)
   and corpus-level document frequency (no row is all-generic on either side).
   The last one is consistent with the rejected 0.3.0 redesign, which leaned on
   absolute document frequency and gained nothing on false alarms [Guessing on
   the causal link].

Caveat fixed in the amendment: false alarms are matched against the prior
audit (dossier-a), the contrast rows against judged representatives
(dossier-b), so part of any difference may come from the dossier.

## A2: candidate alarm rules, on paper

Predicted from the rank-1 rows only (`a2_predict.py`). A real alarm fires if
any of the top 5 passes, so the "false alarms kept" counts are lower bounds and
the true reduction will be smaller [Certain about the direction, Guessing
about size].

| rule | false alarms kept (pooled) | rank-1 true duplicates kept (pooled) |
|---|---:|---:|
| D1: >= 3 shared identifiers, or one is a path/file name | 31/45 | 42/45 |
| D2: a shared identifier in the title or body prose | 18/45 | 32/45 |
| D3: >= 3 shared identifiers, or one in the title or body prose | 34/45 | 43/45 |

Per-corpus counts are printed by `a2_predict.py`. Predictions written before
any DEV run of these rules:

- **D1** cuts in-sample false alarms by at most a third (31/45 kept), most on
  C1 (8/15 kept), with a small rank-1 recall cost (42/45). Best
  ratio of the three; the first one to try on DEV.
- **D2** cuts the most false alarms (18/45 kept) but drops 13/45 rank-1 true
  duplicates. Expect a recall loss in the same family as 0.3.0, smaller.
- **D3** is close to the shipped rule (34/45, 43/45); expect little change.

How they differ from the rejected 0.3.0 design: 0.3.0 changed which
identifiers count (shared claim component plus absolute document frequency).
D1-D3 keep the shipped identifier set and the generic-symbol rule, and only
raise the evidence a match needs (count, path, or position in the text). The
document-frequency feature above does not separate the classes, which is the
reason not to touch it again.

None of these runs on held-out data until a DEV result exists, the Phase C
decision rule of `eval/P3_PREREGISTRATION.md` §4 applies, and the maintainer
approves a matcher PR.
