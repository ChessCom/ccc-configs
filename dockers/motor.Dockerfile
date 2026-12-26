FROM ubuntu:24.04

ARG DEBIAN_FRONTEND=noninteractive

RUN apt update && apt-get -y install git make cmake wget curl gcc g++ clang llvm lld

# Motor requires clang >= 19 for #embed; the Makefile prefers clang++-19 when present
RUN apt update && apt-get -y install clang-19

# ------------------------------------------------------------------------------

# Force the cache to break, using CACHE_BUST = $(date +%s)
ARG CACHE_BUST

# ------------------------------------------------------------------------------

# Clone and build from main. The Makefile downloads the net listed in net.txt
RUN git clone --branch main --depth 1 https://github.com/martinnovaak/motor && \
    cd motor && \
    make EXE=motor

CMD [ "./motor/motor" ]
