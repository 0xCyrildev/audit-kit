#!/usr/bin/env bash
# Run one pocsmith PoC and print a one-line verdict.
# Usage: prove.sh <package_dir> <test_filter>
# Output: PASS | FAIL <reason> | BUILD_ERROR <first error> | NO_MATCH
set -uo pipefail

pkg="${1:?package dir}"
filter="${2:?test name filter}"
cd "$pkg" || { echo "BUILD_ERROR cannot cd to $pkg"; exit 2; }

out="$(snforge test "$filter" 2>&1)"
summary="$(printf '%s\n' "$out" | grep -E '^Tests: ' | tail -1)"

if [ -z "$summary" ]; then
  err="$(printf '%s\n' "$out" | grep -m1 -E 'error(\[|:)' || printf '%s\n' "$out" | tail -1)"
  echo "BUILD_ERROR ${err}"
  exit 2
fi

passed="$(printf '%s' "$summary" | sed -E 's/^Tests: ([0-9]+) passed.*/\1/')"
failed="$(printf '%s' "$summary" | sed -E 's/.* ([0-9]+) failed.*/\1/')"

if [ "$passed" = "0" ] && [ "$failed" = "0" ]; then
  echo "NO_MATCH no test name contains '$filter'"
  exit 3
fi

if [ "$failed" = "0" ]; then
  echo "PASS"
  exit 0
fi

reason="$(printf '%s\n' "$out" | grep -A1 'Failure data' | grep -v 'Failure data' | head -1 | sed -E 's/^ +//')"
echo "FAIL ${reason:-see snforge output}"
exit 1
