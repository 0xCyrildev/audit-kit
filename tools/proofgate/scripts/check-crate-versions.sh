#!/usr/bin/env bash
# Every workspace crate whose source changed since the last release tag must
# carry a new version, or crates.io keeps serving the old source under the same
# number while the tag says otherwise (rg-frontend-rust 1.5.0 vs the syn 3
# change, found in R4). Run in the release dry run:
#
#   scripts/check-crate-versions.sh [BASE_TAG]     (default: the newest v* tag)
#
# "Source" is src/ plus build.rs and the crate's Cargo.toml dependency tables;
# the version line itself is excluded. A crate that uses `dep.workspace = true`
# also fails when the version of `dep` in the root `[workspace.dependencies]`
# changed since BASE_TAG and the crate was not bumped — otherwise a workspace
# dependency bump (e.g. `syn`) republishes nothing and crates.io keeps the old
# source under the old number. Exit 1 lists each offender.
set -euo pipefail
cd "$(dirname "$0")/.."
base="${1:-$(git tag --list 'v[0-9]*' --sort=-v:refname | head -n1)}"
[ -n "$base" ] || { echo "no base tag" >&2; exit 2; }
version_of() { # ref path -> version
  git show "$1:$2" 2>/dev/null | sed -n 's/^version *= *"\(.*\)"/\1/p' | head -n1
}

# The version of one `[workspace.dependencies]` entry in the root Cargo.toml at
# ref. The entry's `version` may be on the key line (`foo = { version = ".." }`)
# or in a `[workspace.dependencies.foo]` table. Print nothing when the
# dependency is not declared at that ref.
ws_dep_version() { # ref dep -> version
  git show "$1:Cargo.toml" 2>/dev/null | awk -v dep="$2" '
    /^\[workspace\.dependencies\]/ { block=1; next }
    /^\[workspace\.dependencies\./ {
      name=$0; sub(/^\[workspace\.dependencies\./,"",name); sub(/\]$/,"",name)
      table = (name == dep); next
    }
    /^\[/ { block=0; table=0; next }
    (block && $0 ~ ("^" dep "[[:space:]]*=")) || (table && $0 ~ /^version[[:space:]]*=/) {
      line=$0
      if (match(line, /"[^"]*"/)) { v=substr(line, RSTART+1, RLENGTH-2); print v; exit }
    }
  '
}

# The published crates a crate's Cargo.toml uses via `dep.workspace = true`.
workspace_deps() { # ref path -> dep names
  git show "$1:$2" 2>/dev/null | awk '
    /^\[/ { intest=0; if ($0 ~ /^\[dependencies\]|^\[build-dependencies\]|^\[dev-dependencies\]/) intest=1; next }
    intest && /\.workspace[[:space:]]*=[[:space:]]*true/ {
      k=$1; sub(/\.workspace$/,"",k); print k
    }
  ' | sort -u
}

# A workspace dependency declared with a `path` is one of this workspace's own
# crates. Bumping it does not require every dependent to be republished: the
# dependent keeps working against the published version. Only an external
# dependency (no `path`) must force a dependent republish.
is_path_dep() { # ref dep -> 0 if declared with a path
  git show "$1:Cargo.toml" 2>/dev/null | awk -v dep="$2" '
    /^\[workspace\.dependencies\]/ { block=1; next }
    /^\[/ { block=0; next }
    block && $0 ~ ("^" dep "[[:space:]]*=") { if ($0 ~ /path[[:space:]]*=/) { print "path"; exit } }
  ' | grep -q path
}

fail=0
for toml in crates/*/Cargo.toml; do
  dir="$(dirname "$toml")"
  old="$(version_of "$base" "$toml")"
  new="$(version_of HEAD "$toml")"
  [ -n "$old" ] || continue                        # crate is new since BASE_TAG
  changed="$(git diff --name-only "$base" HEAD -- "$dir/src" "$dir/build.rs" | wc -l)"
  deps="$(git diff "$base" HEAD -- "$toml" | { grep -E '^[+-]' || true; } | { grep -vE '^(\+\+\+|---)' || true; } | { grep -vE '^[+-]version *=' || true; } | wc -l)"
  ws_bumped=0
  for dep in $(workspace_deps HEAD "$toml"); do
    is_path_dep HEAD "$dep" && continue            # an internal crate, not external
    ov="$(ws_dep_version "$base" "$dep")"
    nv="$(ws_dep_version HEAD "$dep")"
    [ -n "$ov" ] || continue                       # not a workspace dep at base
    if [ "$ov" != "$nv" ]; then
      echo "NOT BUMPED  $dir: workspace dependency \`$dep\` moved $ov -> $nv in the root Cargo.toml, but $dir stayed at $old" >&2
      fail=1
      ws_bumped=1
    fi
  done
  if [ "$((changed + deps))" -gt 0 ] && [ "$old" = "$new" ] && [ "$ws_bumped" -eq 0 ]; then
    echo "NOT BUMPED  $dir: $old at $base and at HEAD, but $changed source file(s) and $deps manifest line(s) changed" >&2
    fail=1
  fi
done
[ "$fail" -eq 0 ] && echo "crate versions: every changed crate is bumped since $base"
exit "$fail"
