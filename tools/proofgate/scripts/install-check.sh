#!/usr/bin/env bash
# Installs realism-gate the way a user would and checks that it works: the
# version matches, and one fixture gives the expected finding and exit code.
#
#   install-check.sh archive VERSION DIR       archive + SHA256SUMS from DIR
#   install-check.sh release VERSION           the same, downloaded from the
#                                              GitHub release vVERSION
#   install-check.sh binstall VERSION          cargo binstall from crates.io,
#                                              prebuilt archives only
#   install-check.sh binstall-mirror VERSION MIRROR
#                                              cargo binstall through this
#                                              checkout's Cargo.toml metadata,
#                                              with the repository URL pointed
#                                              at a local HTTP server serving
#                                              MIRROR (the release layout)
#
# Run from the repository root (it reads tests/fixtures). Prints the seconds
# each install took.

set -euo pipefail

mode="${1:?archive|release|binstall|binstall-mirror}"
version="${2:?version, e.g. 0.2.0}"
version="${version#v}"
root="$(pwd)"
work="$(mktemp -d)"
server=""
cleanup() {
    if [ -n "$server" ]; then kill "$server" 2>/dev/null || true; fi
    rm -rf "$work"
}
trap cleanup EXIT
if python3 -c '' 2>/dev/null; then py=python3; else py=python; fi

case "$(uname -s)-$(uname -m)" in
    Linux-x86_64) target=x86_64-unknown-linux-musl ;;
    Linux-aarch64 | Linux-arm64) target=aarch64-unknown-linux-musl ;;
    Darwin-x86_64) target=x86_64-apple-darwin ;;
    Darwin-arm64) target=aarch64-apple-darwin ;;
    MINGW* | MSYS* | CYGWIN*) target=x86_64-pc-windows-msvc ;;
    *) echo "no build for $(uname -s)-$(uname -m)" >&2; exit 2 ;;
esac
case "$target" in *windows*) ext=zip; exe=.exe ;; *) ext=tar.gz; exe= ;; esac
name="realism-gate-$version-$target"

now() { "$py" -c 'import time; print(time.time())'; }
start="$(now)"

# Every binary Cargo.toml declares, read from the file so a new one cannot be
# forgotten here. cargo-binstall installs all of them and aborts the download
# when the archive lacks one ("bin realism-gate-mcp is not found"), which is
# what broke the 0.6.0 release: the archive shipped two of three binaries.
declared_bins() {
    bash "$root/scripts/declared-bins.sh"
}

# assert_bins DIR: DIR holds a directory named $name with the archive's
# contents; every declared binary has to be there.
assert_bins() {
    local dir="$1" bin missing=""
    for bin in $(declared_bins); do
        if [ ! -f "$dir/$name/$bin$exe" ]; then missing="$missing $bin"; fi
    done
    if [ -n "$missing" ]; then
        echo "::error::$dir/$name is missing declared binaries:$missing (cargo-binstall requires all of them)" >&2
        exit 1
    fi
}

# assert_installed BINDIR: after an install, every declared binary is present.
assert_installed() {
    local dir="$1" bin missing=""
    for bin in $(declared_bins); do
        if [ ! -f "$dir/$bin$exe" ]; then missing="$missing $bin"; fi
    done
    if [ -n "$missing" ]; then
        echo "::error::the install into $dir is missing declared binaries:$missing" >&2
        exit 1
    fi
}

# unpack_zip FILE: into the current directory. The windows-latest image no
# longer has unzip in Git Bash; action.yml has the same fallbacks.
unpack_zip() {
    if command -v unzip >/dev/null 2>&1; then unzip -q "$1"
    elif command -v 7z >/dev/null 2>&1; then 7z x -y -bd "$1" >/dev/null
    else powershell.exe -NoProfile -NonInteractive -Command "Expand-Archive -Force -LiteralPath '$1' -DestinationPath '.'"
    fi
}

from_archive() {
    local dir="$1"
    (
        cd "$work"
        cp "$dir/$name.$ext" "$dir/SHA256SUMS" .
        grep " ./$name.$ext\$" SHA256SUMS | sed 's# \./# #' > check.txt
        test -s check.txt
        if command -v sha256sum >/dev/null 2>&1; then sha256sum -c check.txt; else shasum -a 256 -c check.txt; fi
        if [ "$ext" = zip ]; then unpack_zip "$name.zip"; else tar xzf "$name.tar.gz"; fi
    )
    assert_bins "$work"
    bin="$work/$name/realism-gate$exe"
}

case "$mode" in
    archive)
        dir="$(cd "${3:?directory with the archives}" && pwd)"
        from_archive "$dir"
        ;;
    release)
        mkdir -p "$work/dl"
        base="https://github.com/KhomDev/realism-gate/releases/download/v$version"
        curl -fsSL -o "$work/dl/$name.$ext" "$base/$name.$ext"
        curl -fsSL -o "$work/dl/SHA256SUMS" "$base/SHA256SUMS"
        from_archive "$work/dl"
        ;;
    binstall)
        # crate-meta-data only: a fallback to compiling from source, or to a
        # third-party binary cache, would hide a broken release.
        cargo binstall realism-gate --version "$version" --no-confirm --force \
            --strategies crate-meta-data --root "$work/root"
        assert_installed "$work/root/bin"
        bin="$work/root/bin/realism-gate$exe"
        ;;
    binstall-mirror)
        # cargo-binstall only downloads over HTTPS, so the mirror gets a
        # throwaway CA, valid for this run only, passed to binstall as an
        # extra root. Nothing is added to the system trust store.
        mirror="$(cd "${3:?mirror root}" && pwd)"
        port=18765
        tls="$work/tls"
        mkdir -p "$tls"
        (
            cd "$tls"
            export MSYS_NO_PATHCONV=1
            openssl req -x509 -newkey rsa:2048 -nodes -days 2 -subj "/CN=realism-gate test CA" \
                -keyout ca.key -out ca.pem 2>/dev/null
            openssl req -newkey rsa:2048 -nodes -subj "/CN=127.0.0.1" \
                -keyout srv.key -out srv.csr 2>/dev/null
            {
                echo "subjectAltName=IP:127.0.0.1"
                echo "basicConstraints=CA:FALSE"
                echo "extendedKeyUsage=serverAuth"
            } > ext.cnf
            openssl x509 -req -in srv.csr -CA ca.pem -CAkey ca.key -CAcreateserial -days 2 \
                -extfile ext.cnf -out srv.pem 2>/dev/null
        )
        "$py" "$root/scripts/serve-https.py" "$mirror" "$port" "$tls/srv.pem" "$tls/srv.key" &
        server=$!
        for _ in $(seq 1 50); do
            # A TCP connect, not curl: Windows curl cannot check this CA's revocation.
            "$py" -c "import socket; socket.create_connection(('127.0.0.1', $port), 1)" 2>/dev/null && break
            sleep 0.2
        done
        mkdir -p "$work/crate"
        cp -r "$root/src" "$work/crate/"
        sed "s#^repository = .*#repository = \"https://127.0.0.1:$port/KhomDev/realism-gate\"#" \
            "$root/Cargo.toml" > "$work/crate/Cargo.toml"
        grep -q "^version = \"$version\"" "$work/crate/Cargo.toml"
        cargo binstall --manifest-path "$work/crate/Cargo.toml" realism-gate --no-confirm --force \
            --strategies crate-meta-data --no-discover-github-token \
            --root-certificates "$tls/ca.pem" --root "$work/root"
        assert_installed "$work/root/bin"
        bin="$work/root/bin/realism-gate$exe"
        ;;
    *)
        echo "unknown mode: $mode" >&2
        exit 2
        ;;
esac
end="$(now)"

got="$("$bin" --version | tr -d '\r')"
if [ "$got" != "realism-gate $version" ]; then
    echo "::error::expected 'realism-gate $version', got '$got'"
    exit 1
fi

set +e
"$bin" check "$root/tests/fixtures/bad/RG06_balance_injection.t.sol" \
    --no-declaration --no-config --severity RG06=error --format json > "$work/report.json"
status=$?
set -e
if [ "$status" != 1 ]; then
    echo "::error::the RG06 fixture must exit 1, got $status"
    exit 1
fi
"$py" - "$work/report.json" <<'EOF'
import json, sys
r = json.load(open(sys.argv[1], encoding="utf-8"))
got = [(f["rule"], f["severity"]) for f in r["findings"]]
assert got == [("RG06", "error")], got
EOF
"$py" -c "print('ok  $mode  $target  ' + format($end - $start, '.1f') + ' s  ' + '$got')"
