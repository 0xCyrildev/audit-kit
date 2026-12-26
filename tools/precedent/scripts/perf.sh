#!/usr/bin/env bash
# P3 M2 (eval/P3_PREREGISTRATION.md): wall time and max RSS of priorart build
# and check on the largest benchmark program folder and on a 500-page
# synthetic one. Writes nothing into the repository (scratch dir + eval/cache).
#
#   bash scripts/perf.sh            # REPS=5 by default
#
# Needs GNU time at /usr/bin/time, python3 with PyYAML, and the benchmark cache
# (python eval/benchmark/fetch.py --corpus-dir <corpus> for each corpus).
set -euo pipefail
REPS="${REPS:-5}"
root="$(cd "$(dirname "$0")/.." && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

cargo build --release --locked --manifest-path "$root/Cargo.toml" >&2
bin="$root/target/release/priorart"
echo "binary sha256 $(sha256sum "$bin" | cut -d' ' -f1)"
echo "source $(git -C "$root" rev-parse HEAD)$(git -C "$root" diff --quiet || echo ' (dirty)')"
echo "host $(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2 | sed 's/^ //'); $(nproc) cores; $(awk '/MemTotal/ {printf "%.1f GiB", $2/1048576}' /proc/meminfo)"
echo "reps $REPS"

largest="$(python3 "$root/scripts/perf_prepare.py")"
python3 "$root/scripts/gen_synthetic_dossier.py" --pages 500 --seed 3 --out "$work/synthetic" >/dev/null
finding="$work/synthetic/finding.md"

measure() {
  local label="$1"; shift
  local walls=() rss=()
  for _ in $(seq "$REPS"); do
    /usr/bin/time -f "%e %M" -o "$work/t" "$@" >/dev/null 2>"$work/err" || { cat "$work/err" >&2; exit 1; }
    read -r w m < "$work/t"
    walls+=("$w"); rss+=("$m")
  done
  python3 - "$label" "${walls[*]}" "${rss[*]}" <<'PY'
import statistics, sys
label, walls, rss = sys.argv[1], [float(x) for x in sys.argv[2].split()], [int(x) for x in sys.argv[3].split()]
print(f"| {label} | {statistics.median(walls):.3f} | {min(walls):.3f}-{max(walls):.3f} | "
      f"{statistics.median(rss)/1024:.1f} | {min(rss)/1024:.1f}-{max(rss)/1024:.1f} |")
PY
}

for name in benchmark synthetic; do
  if [ "$name" = benchmark ]; then dir="$largest"; else dir="$work/synthetic"; fi
  files=$(find "$dir" -type f | wc -l); bytes=$(find "$dir" -type f -printf '%s\n' | awk '{s+=$1} END {print s}')
  echo
  echo "$name: $files files, $bytes bytes ($(basename "$dir"))"
  echo "| step | wall median s | wall range s | max RSS median MiB | RSS range MiB |"
  echo "|---|---:|---:|---:|---:|"
  measure "build" "$bin" build "$dir" --out "$work/$name.dossier" --json
  echo "| dossier size | $(stat -c %s "$work/$name.dossier") bytes | | | |"
  measure "check --top-k 5 --json" "$bin" check "$finding" --dossier "$work/$name.dossier" --top-k 5 --json
done
