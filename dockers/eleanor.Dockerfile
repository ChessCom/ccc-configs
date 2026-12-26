FROM ubuntu:24.04

ARG DEBIAN_FRONTEND=noninteractive

RUN apt update && apt-get -y install git make cmake wget curl gcc g++ clang llvm lld

# ------------------------------------------------------------------------------

# Force the cache to break, using CACHE_BUST = $(date +%s)
ARG CACHE_BUST

# ------------------------------------------------------------------------------

# Clone and build from main. The net is committed as nnue.bin
RUN git clone --branch main --depth 1 https://github.com/rektdie/Eleanor && \
    cd Eleanor && \
    make EXE=eleanor

CMD [ "./Eleanor/eleanor" ]
