#!/usr/bin/env bash
# P3 M1 (eval/P3_PREREGISTRATION.md): run every fuzz target for a fixed budget,
# one at a time, from the committed seed corpus, and print one summary line per
# target. libFuzzer logs go to a scratch dir, not the repository.
#
#   bash scripts/fuzz_budget.sh 600
#
# Needs a nightly toolchain and cargo-fuzz 0.13.2.
set -euo pipefail
budget="${1:?usage: fuzz_budget.sh <seconds per target>}"
root="$(cd "$(dirname "$0")/.." && pwd)"
logs="${FUZZ_LOG_DIR:-$(mktemp -d)}"
targets=$(awk '/target:$/ {on=1; next} on && /^ *- / {print $2; next} on {exit}' "$root/.github/workflows/fuzz.yml")
echo "logs $logs"
echo "| target | seconds | execs | exec/s | cov | ft | corpus | crash/timeout/oom files |"
echo "|---|---:|---:|---:|---:|---:|---:|---:|"
cd "$root/fuzz"
for t in $targets; do
  rm -rf "artifacts/$t"
  work="$logs/corpus-$t"; mkdir -p "$work"; cp -r "corpus/$t/." "$work/" 2>/dev/null || true
  set +e
  cargo +nightly fuzz run "$t" "$work" -- -timeout=10 -rss_limit_mb=2048 -max_total_time="$budget" -print_final_stats=1 >"$logs/$t.log" 2>&1
  rc=$?
  set -e
  execs=$(grep -m1 '^stat::number_of_executed_units' "$logs/$t.log" | awk '{print $2}' || true)
  last=$(grep -E '^#[0-9]+' "$logs/$t.log" | tail -1 || true)
  cov=$(sed -n 's/.* cov: \([0-9]*\).*/\1/p' <<<"$last" || true); ft=$(sed -n 's/.* ft: \([0-9]*\).*/\1/p' <<<"$last" || true)
  corp=$(sed -n 's/.* corp: \([0-9]*\)\/.*/\1/p' <<<"$last" || true)
  arts=$(find "artifacts/$t" -type f 2>/dev/null | wc -l)
  rate=$(( ${execs:-0} / budget ))
  echo "| $t | $budget | ${execs:-?} | $rate | ${cov:-?} | ${ft:-?} | ${corp:-?} | $arts (exit $rc) |"
done
