FROM ubuntu:24.04

ARG DEBIAN_FRONTEND=noninteractive

RUN apt update && apt-get -y install git make cmake wget curl gcc g++ clang llvm lld libnuma-dev

# ------------------------------------------------------------------------------

# Force the cache to break, using CACHE_BUST = $(date +%s)
ARG CACHE_BUST

# ------------------------------------------------------------------------------

# Clone and build from main. The net is committed at code/net.nnue
RUN git clone --branch main --depth 1 https://github.com/Kirill020708/SSSimpler && \
    cd SSSimpler && \
    make EXE=sssimpler USE_LIBNUMA=on

CMD [ "./SSSimpler/sssimpler" ]
