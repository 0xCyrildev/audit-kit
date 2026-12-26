#!/usr/bin/env bash
# Regenerates the recorded traces with forge 1.5.1. They are what
# tests/trace.rs reads, so the tests need neither forge nor a container.
set -euo pipefail
cd "$(dirname "$0")/project"
forge --version | grep -q "Version: 1.5.1" || { echo "needs forge 1.5.1" >&2; exit 1; }
rm -rf ../forge-1.5.1 out cache
mkdir -p ../forge-1.5.1/out
for poc in Honest Fakes NotClean Single Roles; do
  # A failing test is part of the data, so forge's exit code is not checked.
  forge test --json -vvvv --match-path "test/$poc.t.sol" > "../forge-1.5.1/$poc.json" || true
done
for f in Vault.sol/Vault Vault.sol/Token Fakes.t.sol/Exploit Fakes.t.sol/Sender \
  Honest.t.sol/Drainer Single.t.sol/Bank Single.t.sol/Attack; do
  cp "out/$f.json" "../forge-1.5.1/out/$(basename "$f").json"
done
rm -rf out cache
