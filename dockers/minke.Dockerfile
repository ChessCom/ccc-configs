FROM ubuntu:24.04

ARG DEBIAN_FRONTEND=noninteractive

RUN apt update && apt-get -y install git make cmake wget curl gcc g++ clang llvm lld

# ------------------------------------------------------------------------------

# Force the cache to break, using CACHE_BUST = $(date +%s)
ARG CACHE_BUST

# ------------------------------------------------------------------------------

# Clone and build from main, using PGO. The Makefile downloads the default net.
# The default target auto-detects avx2/bmi2/avx512; avoid "native", which skips
# USE_SIMD and hits a broken scalar path upstream
RUN git clone --branch main --depth 1 https://github.com/enfmarinho/Minke && \
    cd Minke && \
    make -j CXX=clang++ EXE=minke PGO=on

CMD [ "./Minke/minke" ]
