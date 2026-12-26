FROM ubuntu:26.04

ARG DEBIAN_FRONTEND=noninteractive

RUN apt update && apt-get -y install git make cmake wget curl gcc g++ clang llvm lld

# ------------------------------------------------------------------------------

# Force the cache to break, using CACHE_BUST = $(date +%s)
ARG CACHE_BUST

# ------------------------------------------------------------------------------

# Clone and build from main. Rose needs C++26, hence ubuntu:26.04 to match upstream CI.
# Building only the "rose" target skips the tools and tests; the Makefile downloads the default net
RUN git clone --branch main --depth 1 https://github.com/87flowers/Rose && \
    cd Rose && \
    make -j rose ARCH=native

CMD [ "./Rose/rose" ]
