# Performance, 2026-12-15 (P3 F4, pre-registered as M2)

Descriptive engineering numbers for one host, not a benchmark claim; no
interval applies (`eval/P3_PREREGISTRATION.md` M2). Reproduce from the
repository root, after fetching the benchmark cache:

```bash
for c in eval/benchmark eval/benchmark/*/; do python eval/benchmark/fetch.py --corpus-dir "$c"; done
bash scripts/perf.sh          # REPS=5; needs GNU time at /usr/bin/time
```

`scripts/perf_prepare.py` writes the program folders `eval/benchmark/run.py`
builds (dossier-a and dossier-b of every corpus) into the gitignored cache and
picks the largest by input bytes; `scripts/gen_synthetic_dossier.py --pages 500
--seed 3` writes the synthetic folder (500 audit pages of about 3,000 bytes
each, plus scope, known issues and one finding). The same synthetic finding is
checked against both dossiers.

## Run of 2026-12-15 [Certain for this host]

The six benchmark caches matched their committed `cache.lock.json` pins
(`fetch.py --check`; only `fetched_at` differed). The largest folder was a
Code4rena corpus's dossier-b (one file per judged finding).

```text
binary sha256 90b8a403e4d8a8fbb5157fbbb046aad52d0ea8b4c137560a7c048fd0520a3e48
source 2c59141eb855f00cab4eb54f9c2278471385cd4e
host Intel(R) Xeon(R) Processor; 8 cores; 15.6 GiB
reps 5

benchmark: 404 files, 1641856 bytes (dossier-b)
| step | wall median s | wall range s | max RSS median MiB | RSS range MiB |
|---|---:|---:|---:|---:|
| build | 0.310 | 0.200-0.490 | 15.8 | 15.6-15.9 |
| dossier size | 2607518 bytes | | | |
| check --top-k 5 --json | 0.050 | 0.050-0.060 | 12.8 | 12.7-12.9 |

synthetic: 504 files, 1436214 bytes (synthetic)
| step | wall median s | wall range s | max RSS median MiB | RSS range MiB |
|---|---:|---:|---:|---:|
| build | 0.110 | 0.070-0.160 | 13.9 | 13.8-14.1 |
| dossier size | 1985611 bytes | | | |
| check --top-k 5 --json | 0.110 | 0.110-0.120 | 11.5 | 11.3-11.7 |
    Finished `release` profile [optimized] target(s) in 0.36s
```

Reading: on this host `build` and `check` each take well under a second and
stay below 16 MiB peak RSS on both inputs. The host is a shared virtual
machine; the ranges show run-to-run noise. Windows and macOS were not
measured.
