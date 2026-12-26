FROM ubuntu:26.04

ARG DEBIAN_FRONTEND=noninteractive

RUN apt update && apt-get -y install git git-lfs make cmake wget curl gcc g++ clang llvm lld libssl-dev zlib1g-dev python3 xz-utils

# ------------------------------------------------------------------------------

# Install Nim using the official installer
RUN curl https://nim-lang.org/choosenim/init.sh -sSf | CHOOSENIM_CHOOSE_VERSION=2.2.6 sh -s -- -y && \
    ln -s ~/.nimble/bin/nim /usr/local/bin/nim && \
    ln -s ~/.nimble/bin/nimble /usr/local/bin/nimble

# ------------------------------------------------------------------------------

# Force the cache to break, using CACHE_BUST = $(date +%s)
ARG CACHE_BUST

# ------------------------------------------------------------------------------

# Clone and build from master, using PGO. "deps net" installs the nimble deps and
# pulls the default net from the networks submodule (git-lfs); "dev PGO=1" then
# runs the instrument / train / rebuild cycle via scripts/uci_workload.py
RUN git clone --branch master --depth 1 https://github.com/nocturn9x/heimdall && \
    cd heimdall && \
    make deps net && \
    make dev PGO=1 PYTHON=python3

CMD [ "./heimdall/bin/heimdall" ]
