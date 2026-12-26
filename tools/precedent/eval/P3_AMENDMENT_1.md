# P3 Amendment 1: A1 mechanical false-alarm features (M5a)

Committed and merged before the run it registers. Amends
`eval/P3_PREREGISTRATION.md` §3 M5 by adding a mechanical, reader-free part
(M5a). The class labels of M5 (same function different bug, shared library
symbol, ...) still need readers and are not touched here.

## What runs

`python eval/benchmark/fa_features.py` (stdlib + PyYAML, offline, after
`eval/benchmark/fetch.py` for each corpus). For each of the six corpora
under `eval/benchmark/` (all in-sample):

1. Build dossier-a and dossier-b exactly as `run.py` does, with the binary
   given by `--bin` (sha256 recorded), and re-run `check --top-k 5 --json`
   on every judged paid+unique finding against dossier-a and on every judged
   duplicate against dossier-b, as `run.py` does.
2. **Reproduction gate:** the set of alarming paid+unique findings and the set
   of duplicate hits must equal the committed `results.json` `per_query` of
   that corpus. If either differs, the corpus is reported as "not reproduced"
   and its rows are excluded.
3. Rows: every false alarm (paid+unique finding with a non-empty `prior_art`),
   and an equal-sized contrast sample per corpus of duplicates whose expected
   representative is returned at **rank 1**, drawn with
   `random.Random("p3-a1:" + corpus).sample` from the rank-1 hits sorted by id
   (all of them when fewer are available).
4. Features per row, from the rank-1 item's `shared_identifiers` and the
   query text only (no reader):
   - `n_shared`: number of shared identifiers;
   - for each shared identifier, where it occurs in the query: title (first
     non-empty line), code (inside backticks or a fenced block), link (inside a
     URL), recommendation (after a heading or line containing "recommend",
     "mitigation" or "fix"), body (anywhere else);
   - `title_hit`: some shared identifier occurs in the title;
   - `boilerplate_only`: every occurrence of every shared identifier is in a
     link or the recommendation;
   - `path_like`: some shared identifier contains `/` or a file extension;
   - `min_df`, `max_df`: the share of that corpus's judged findings (all
     labels) whose text contains the identifier (case-insensitive);
     `generic` = `min_df` > 0.20.
5. Output: a per-corpus and pooled table of counts, false alarms vs contrast,
   each share with a Wilson 95% interval (n < 5 reported as a count), written
   to stdout and to `eval/benchmark/fa_features.json`. Only ids, counts and
   identifier strings are written; no finding text.

## Caveats fixed in advance

- False alarms are matched against the prior audit (dossier-a); the contrast
  rows against judged representatives (dossier-b). The two dossiers differ, so
  a feature difference may come from the dossier, not from the alarm.
- Everything here is in-sample. Nothing here may pick an alarm rule for
  Phase C on its own; A2 designs written from it are predictions, tested on
  DEV first.
- Identifier strings from public contest code may appear in the JSON; no
  program, platform or protocol name is written by the script beyond the
  corpus directory names that already exist in the repository.
