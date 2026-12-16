# Solidity PoC sandbox
#   docker build -t audit-foundry:0.8.20 .
# Expects next to this Dockerfile: forge (binary), solc-<version> (binary) and
# base/ (the target project precompiled at build time).
FROM node:24-slim

ARG SOLC_VERSION=0.8.20
ARG BASE_DIR=/opt/audit/base

COPY forge /usr/local/bin/forge
COPY solc-${SOLC_VERSION} /usr/local/bin/solc-${SOLC_VERSION}
RUN chmod 755 /usr/local/bin/forge /usr/local/bin/solc-${SOLC_VERSION} \
 && ln -sf /usr/local/bin/solc-${SOLC_VERSION} /usr/local/bin/solc \
 && /usr/local/bin/forge --version

COPY base ${BASE_DIR}
# Precompile once at build time: the sandbox run has a 120 s timeout.
RUN chmod -R a+rX ${BASE_DIR} \
 && cd ${BASE_DIR} \
 && /usr/local/bin/forge build --offline --use /usr/local/bin/solc-${SOLC_VERSION} \
 && chmod -R a+rX ${BASE_DIR}
