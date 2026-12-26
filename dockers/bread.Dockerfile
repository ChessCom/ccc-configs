FROM ubuntu:24.04

ARG DEBIAN_FRONTEND=noninteractive

RUN apt update && apt-get -y install git make cmake wget curl gcc g++ clang llvm lld

# ------------------------------------------------------------------------------

# Force the cache to break, using CACHE_BUST = $(date +%s)
ARG CACHE_BUST

# ------------------------------------------------------------------------------

# Clone and build from main. The net is committed under neural_networks/
RUN git clone --branch main --depth 1 https://github.com/Nonlinear2/Bread-Engine && \
    cd Bread-Engine && \
    make -j native EXE=bread

CMD [ "./Bread-Engine/bread" ]
