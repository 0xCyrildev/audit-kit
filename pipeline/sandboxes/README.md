# Per-stack PoC sandboxes

Streatham's `DockerProvider` runs every variant in one fresh container with fixed
isolation, so the image only has to provide the toolchain and a precompiled base:

```
--network none --cap-drop ALL --security-opt no-new-privileges --read-only
--tmpfs /tmp:rw,noexec,nosuid,size=64m --user 65534:65534 -e HOME=/tmp
-v <workspace>:/work:rw -w /work
```

The workspace is mounted read-write but host files are usually mode 644, so copy
anything you need to modify into `/tmp` inside the container (`cp -a /opt/audit/base /tmp/proj`).
`/tmp` is 64 MB and `noexec`: compile artifacts are fine there, executables must
come from the image.

## Solidity / EVM (`solidity/Dockerfile`)

- Base: `node:24-slim` (or any slim image), `forge` binary and a pinned `solc`.
- Precompile the target's contracts into `/opt/audit/base` at build time with the
  target's real settings (`via_ir = true` when it needs it, optimizer runs from the repo).
  A cold compile of the full source can exceed the 120 s sandbox timeout; the image build
  has no such limit, the sandbox run does.
- Tests use `vm.getCode("Contract.sol:Contract")` + a minimal proxy so they never import
  forge-std or the target's test helpers.

## Move (Sui/Aptos)

- Base: `sui` or `aptos` CLI image, precompile the package at build time.
- PoC: `sui move test` inside `/tmp/proj`; keep the package manifest and sources in the
  workspace file set.

## Rust / Solana

- Base: `rust` image with `cargo-build-sbf` for Solana, plain `cargo` otherwise.
- Pre-warm the cargo registry and `target/` at build time; the sandbox has no network.
- PoC: `cargo test` (or `anchor test` against a local validator started inside the run).

## Web2 / Go / generic

- Base: `python3`, `node` or `golang`, dependencies preinstalled at build time.
- PoC: `pytest`, `node --test` or `go test ./...`; the observable is a marker printed
  only by the exploit variant.

## Building

```bash
cd sandboxes/solidity
docker build -t audit-foundry:<solc> .
```

Point the engagement at the image in `engagement.json`:
`scope.assets[].sandbox.image` or `sandbox.default_image`.
