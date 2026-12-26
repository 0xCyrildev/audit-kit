# P3 pre-registration (priorart)

Committed before any P3 measurement runs. Each later P3 measurement either is
registered here or gets its own amendment (`eval/P3_AMENDMENT_<n>.md`), merged
before the run. Nothing in this file is a result.

## 0. Starting point and data roles

- Binary under test: `main` at the merge commit of this file, `priorart 0.2.4`
  matcher (unchanged since 0.1.3). Every run records the binary sha256 and the
  source commit.
- In-sample (DEV for P3): every corpus under `eval/benchmark/` (the default
  corpus and its four sibling corpus directories), Dup-Bench train and
  validation, and the V1 pairs (`eval/rounds/round-1-pairs.json`), which are
  in-sample since their 2026-11-27 run.
- Sealed and **not opened by P3** unless an amendment approved by the
  maintainer says so: Dup-Bench FINAL (17 contests, `eval/dupbench/manifest.json`
  split `final`). Whether P3's Phase C may use it in place of, or beside, the
  new corpus of Phase B is a maintainer decision, recorded in the gate packet.
- The Phase B held-out corpus does not exist yet. It is split by the committed
  seed below and sealed (manifest, labels, harness hash, seed, binary sha256,
  source commit) before Phase C opens it. A held-out unit read while building
  moves to DEV and the move is logged.
- Split seed for Phase B: `p3-2026-12-15`. Unit = one later contest. Assignment:
  held-out iff the first byte of `sha256(seed + ":" + contest_slug)` is even.

## 1. Label roles

- Human cells need two readers and Cohen's kappa >= 0.70 on a shared overlap.
- Labels from an AI model or subagent are tagged `ai`, reported in their own
  cell, never pooled with human labels and never called independent.
- Judge grouping (contest judges' duplicate labels) is reported as `judge`.

## 2. Reporting

Every figure: a committed command that reproduces it at the merged commit, a
Wilson 95% interval, and a claim tag ([Certain] / [Likely] / [Guessing]). n < 5
is reported as a count, never a rate. No finding text and no program, platform
or protocol name is committed; pointers and labels only.

## 3. Registered measurements

### M1 (F2) Fuzzing budget

- Command: `scripts/fuzz_budget.sh <seconds>` with `<seconds> = 600`, run once,
  targets in the order of `.github/workflows/fuzz.yml`, one at a time, from the
  committed seed corpus `fuzz/corpus/<target>`, libFuzzer options
  `-timeout=10 -rss_limit_mb=2048 -max_total_time=600`, nightly toolchain,
  `cargo-fuzz 0.13.2`.
- Recorded per target: total execs, exec/s, final `cov` and `ft`, corpus size,
  crashes/timeouts/OOMs. The raw libFuzzer tail per target is kept out of the
  repo; the table goes to `docs/fuzzing-2026-12-15.md`.
- Outcome rule: any crash becomes a minimized regression test plus a fix (a
  separate PR). Zero crashes is reported as "0 crashes in N execs", not as
  "no bugs".

### M2 (F4) Performance

- Command: `scripts/perf.sh` (writes nothing into the repo). Inputs:
  1. the largest program folder that `eval/benchmark/run.py` builds from the
     gitignored cache, by total input bytes (chosen by the script, not by hand);
  2. a synthetic program folder written by `scripts/gen_synthetic_dossier.py
     --pages 500 --seed 3`: `scope.md`, a known-issues file and 500 audit
     pages under `audits/`, one page = one finding of about 3,000 bytes with
     generated identifiers.
- Measured with GNU `/usr/bin/time -v`: wall time and max RSS of
  `priorart build` and of `priorart check` (one fixed generated finding,
  `--top-k 5 --json`) on the release binary, 5 repetitions, median and range
  reported, with the host (CPU model, cores, RAM) stated. These are
  descriptive engineering numbers, not a benchmark claim; no interval applies.

### M3 (F1) Mutation verdict

- A "complete verdict" is one `mutants.yml` run on `main` in which every shard
  finishes and uploads `outcomes.json`. Each MISSED mutant is killed by a
  test (separate PR) or justified in one line in `docs/mutants-2026-12-15.md`.
  A mutant that runs away (TIMEOUT or a killed test process) counts as
  detected only if the test process is stopped by the per-process limit set in
  the workflow; a shard that hits the job timeout is re-split, never ignored.

### M4 (B2) Known-prior recall, protocol only

Not run under this file. The positive set (later findings a judge excluded
because an earlier audit or the contest's known-issues list already reported
them) is built, frozen and hashed in a later amendment that also states the
denominator rule. Then: recall@5 of `check` on DEV only, Wilson interval,
target n >= 30 positives, with the reached n reported if lower.

### M5 (A1) False-alarm taxonomy, protocol only

Not run under this file. Unit: every in-sample false alarm listed in
`eval/benchmark/results.json` and the four sibling corpora, plus an equal-sized
seeded sample (seed `p3-a1`) of true duplicates at rank 1. Classes, fixed
before reading: (a) same function, different bug; (b) shared library or
standard symbol; (c) shared contract or file name only; (d) generic term;
(e) shared identifier only in boilerplate (title template, recommendation,
links); (f) other, with a note. For each row: the shared identifiers, and
where each occurs (title, root-cause sentence, code reference, boilerplate).
An AI reader's rows are tagged `ai`; the deliverable is "two readers", so the
table stays labelled single-reader `ai` until a human second reader returns
rows and kappa is computed.

## 4. Phase C decision rule (fixed now, before any held-out unit is read)

The duplicate warning is turned on only if **all** hold, on the sealed
held-out half, binary frozen before opening, run once:

1. held-out FAR's Wilson 95% upper bound < 30%;
2. held-out duplicate recall@5 of the candidate rule is not lower than the
   current binary's on the same units by more than the current binary's
   Wilson half-width;
3. the held-out half meets >= 60 judged paid+unique findings and >= 100
   duplicates; if it does not, the result is reported as descriptive and the
   warning stays off;
4. the maintainer approves the matcher PR.

Otherwise the warning stays off and the rejection is reported with numbers.
