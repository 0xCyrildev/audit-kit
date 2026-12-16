# Generic PoC sandbox for any stack.
#
#   docker build \
#     --build-arg BASE_IMAGE=rust:1-slim \
#     --build-arg PREBUILD_CMD="cargo build --tests --offline || true" \
#     -t audit-rust .
#
# BASE_IMAGE carries the toolchain (sui, aptos, rust, golang, python, node...).
# base/ is the target precompiled at build time: the sandbox run has a 120 s
# timeout and no network, the image build has neither limit.
FROM ${BASE_IMAGE}

ARG BASE_DIR=/opt/audit/base
ARG PREBUILD_CMD=""

COPY base ${BASE_DIR}
RUN chmod -R a+rX ${BASE_DIR} \
 && cd ${BASE_DIR} \
 && if [ -n "${PREBUILD_CMD}" ]; then sh -c "${PREBUILD_CMD}"; fi \
 && chmod -R a+rX ${BASE_DIR}
