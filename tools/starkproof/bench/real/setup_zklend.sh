#!/usr/bin/env bash
# Build the blind real-code target: zkLend v1 market code (pre-exploit logic),
# as forked into zkLend/zklend-v2-core at 21e15c6 ("migrate to toolchain v2.9.4").
# The code is BUSL-1.1 and is not redistributed here; this script fetches it.
set -euo pipefail
DEST="${1:?usage: setup_zklend.sh <dest_dir>}"
SRC_REPO=https://github.com/zkLend/zklend-v2-core
COMMIT=21e15c63e317697b543fde3c54083c356520fbb0
tmp=$(mktemp -d)
git clone -q "$SRC_REPO" "$tmp/repo"
git -C "$tmp/repo" checkout -q "$COMMIT"
rm -rf "$DEST"; mkdir -p "$DEST"
cp -r "$tmp/repo/src" "$DEST/src"
rm -rf "$tmp"
# Blind: no upstream history, README, tests or mocks (the flash-loan mock and
# post-incident commits would point at the answer). Project name is neutral.
grep -rl -i zklend "$DEST/src" | xargs -r sed -i 's/zkLend/LendCo/g; s/zklend/lendco/g; s/ZKLEND/LENDCO/g'
rm -f "$DEST/src/README.md"
cat > "$DEST/Scarb.toml" <<'EOF'
[package]
name = "lendco"
version = "0.1.0"
edition = "2024_07"

[dependencies]
starknet = "2.22.0"

[dev-dependencies]
snforge_std = "0.64.1"
assert_macros = "2.22.0"

[[target.starknet-contract]]
sierra = true
casm = true

[scripts]
test = "snforge test"

[tool.scarb]
allow-prebuilt-plugins = ["snforge_std"]
EOF
mkdir -p "$DEST/tests"
cat > "$DEST/tests/smoke.cairo" <<'EOF'
use snforge_std::{ContractClassTrait, DeclareResultTrait, declare};

#[test]
fn declares_market() {
    let _ = declare("Market").unwrap().contract_class();
}
EOF
echo "ready: $DEST"
