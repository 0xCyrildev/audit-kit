#!/usr/bin/env bash
# Runs `realism-gate trace` in its real container. Needs Docker and the image
# from `realism-gate trace --print-dockerfile` with solc 0.8.30.
#
#   bash scripts/test-trace-container.sh path/to/realism-gate
set -euo pipefail
bin=$(realpath "$1")
repo=$(cd "$(dirname "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
failed=0

# expect NAME WANTED_EXIT ROOT POC PYTHON_CHECK
# The check sees the JSON as `r`, the tests by name as `t`, and stderr as `err`.
expect() {
  local code=0
  "$bin" trace --format json --root "$3" --poc "$4" >"$work/out" 2>"$work/err" || code=$?
  if [ "$code" = "$2" ] && python3 - "$work/out" "$work/err" "$5" <<'PY'
import json, sys
out, err = (open(p, encoding="utf-8").read() for p in sys.argv[1:3])
r = json.loads(out) if out else {"tests": []}
t = {x["test"].split("(")[0]: x for x in r["tests"]}
sys.exit(0 if eval("(" + sys.argv[3] + ")", {"r": r, "t": t, "err": err}) else 1)
PY
  then
    echo "ok    $1"
  else
    echo "FAIL  $1 (exit $code, wanted $2)"
    cat "$work/out" "$work/err"
    failed=1
  fi
}

project="$repo/tests/trace/project"
expect "every fake is shown" 1 "$project" test/Fakes.t.sol \
  'len(t) == 16 and all(x["findings"] or x["privileged"] for x in t.values()) and "Vault (src/Vault.sol)" in str(r)'
expect "honest PoCs are clean" 0 "$project" test/Honest.t.sol \
  'len(t) == 6 and r["verdict"] == "nothing_found"'
expect "owner steps alone are listed, not found" 0 "$project" test/Roles.t.sol \
  'len(t) == 3 and len(t["test_owner_acts_five_times"]["privileged"]) == 1
   and t["test_one_byte_owner"]["privileged"]'
expect "a failed, skipped or mocked test is not clean" 2 "$project" test/NotClean.t.sol \
  'len(t) == 4 and r["verdict"] == "incomplete"'
expect "a target in the PoC file is judged" 1 "$project" test/Single.t.sol \
  't["test_deal_to_bank"]["findings"] and not t["test_own_helper_is_fair"]["findings"]'

export RG_TRACE_PROBE=visible
expect "nothing gets out of the container" 2 "$repo/tests/trace/escape" test/Escape.t.sol \
  'len(t) == 5 and all(x["not_checked"] for x in t.values())
   and "FFI is disabled" in t["test_command"]["not_checked"]
   and "environment is empty" in t["test_environment"]["not_checked"]
   and "not allowed" in t["test_read"]["not_checked"]
   and "not allowed" in t["test_write"]["not_checked"]
   and {"ffi", "fs_permissions"} <= set(r["ignored_settings"])'

cp -r "$repo/tests/trace/escape" "$work/inline"
sed -i 's|^    function test_read|    /// forge-config: default.isolate = true\n&|' "$work/inline/test/Escape.t.sol"
expect "a comment cannot change how the PoC is run" 2 "$work/inline" test/Escape.t.sol \
  '"Escape.t.sol" in err and "changes how the PoC is run" in err'

# Twelve return values are "stack too deep" without the optimizer.
cp -r "$project" "$work/deep"
sed -i '/^optimizer/d' "$work/deep/foundry.toml"
cat >"$work/deep/test/Deep.t.sol" <<'SOL'
// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

contract Many {
    function get()
        external
        pure
        returns (uint256, uint256, uint256, uint256, uint256, uint256, uint256, uint256, uint256, uint256, uint256, uint256)
    {}
}

contract DeepTest {
    function test_deep() public {
        (uint256 first,,,,,,,,,,,) = new Many().get();
        require(first == 0);
    }
}
SOL
expect "the optimizer is turned on when the code needs it" 0 "$work/deep" test/Deep.t.sol \
  'len(t) == 1 and r["optimizer_turned_on"]'
sed -i '$a optimizer = false' "$work/deep/foundry.toml"
expect "a project that turns the optimizer off keeps it off" 2 "$work/deep" test/Deep.t.sol \
  '"tack too deep" in err'

# Forge refuses a comment that names a profile its config does not have.
cp -r "$project" "$work/profiles"
printf '\n[profile.default.fuzz]\nruns = 5\n[profile.ci]\noptimizer_runs = 9\n' >>"$work/profiles/foundry.toml"
sed -i '0,/^    function test_/s||    /// forge-config: ci.fuzz.runs = 4\n&|' "$work/profiles/test/Honest.t.sol"
grep -q "forge-config: ci" "$work/profiles/test/Honest.t.sol"
expect "a comment for another profile is accepted" 0 "$work/profiles" test/Honest.t.sol \
  'len(t) == 6 and r["verdict"] == "nothing_found" and r["ignored_settings"] == []'

# The target comes from npm and from a linked file, as real projects have it.
cp -r "$project" "$work/deps"
mkdir -p "$work/deps/node_modules/@acme/vault" "$work/deps/lib/vault/src"
mv "$work/deps/src/Vault.sol" "$work/deps/lib/vault/src/Vault.sol"
ln -s src/Vault.sol "$work/deps/lib/vault/Vault.sol"
echo 'import "../../../lib/vault/Vault.sol";' >"$work/deps/node_modules/@acme/vault/Vault.sol"
sed -i 's|"../src/Vault.sol"|"@acme/vault/Vault.sol"|' "$work/deps/test/"*.sol
printf 'remappings = ["@acme/=node_modules/@acme/"]\n' >>"$work/deps/foundry.toml"
expect "npm packages and linked files are used" 0 "$work/deps" test/Honest.t.sol \
  'len(t) == 6 and r["verdict"] == "nothing_found"'

if [ -n "$(docker ps -aq --filter name=realism-gate-)" ]; then
  echo "FAIL  a container was left behind"
  failed=1
fi
if ! git -C "$repo" diff --quiet -- tests/trace; then
  echo "FAIL  a run changed the project"
  failed=1
fi
exit "$failed"
