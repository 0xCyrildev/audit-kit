# The image `realism-gate trace` runs a PoC in. The run itself has no network,
# so every compiler a project needs has to be installed here:
#
#   realism-gate trace --print-dockerfile | docker build -t realism-gate-trace:1.5.1 -
#
# For other compiler versions add: --build-arg SOLC="0.7.6 0.8.17"
FROM ghcr.io/foundry-rs/foundry:v1.5.1@sha256:3a70bfa9bd2c732a767bb60d12c8770b40e8f9b6cca28efc4b12b1be81c7f28e
ARG SOLC="0.8.19 0.8.20 0.8.24 0.8.26 0.8.28 0.8.30"
USER root
ENV XDG_DATA_HOME=/opt/data
RUN set -eu; \
    mkdir -p /opt/data /tmp/p/src; \
    for v in $SOLC; do \
      printf 'pragma solidity %s;\ncontract A {}\n' "$v" > /tmp/p/src/A.sol; \
      HOME=/tmp/p forge build --root /tmp/p --use "$v" --force; \
    done; \
    chmod -R a+rX /opt/data; \
    rm -rf /tmp/p
USER foundry
