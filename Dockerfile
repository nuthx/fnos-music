FROM --platform=linux/amd64 debian:bookworm-slim AS zmqversion

RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*

COPY runtime/zmq_version_shim.c /tmp/zmq_version_shim.c
RUN gcc -shared -fPIC -O2 -o /tmp/libzmq_version_shim.so /tmp/zmq_version_shim.c

FROM --platform=linux/amd64 debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        ffmpeg \
        libzmq5 \
        nginx \
        python3 \
        python3-bcrypt \
        python3-pil \
        python3-zmq \
    && rm -rf /var/lib/apt/lists/*

COPY --from=zmqversion /tmp/libzmq_version_shim.so /usr/local/lib/

WORKDIR /app
RUN mkdir -p /var/apps/trim.music \
    && ln -s /app /var/apps/trim.music/target \
    && ln -s /data/meta /var/apps/trim.music/meta \
    && ln -s /data /var/apps/trim.music/var

COPY src/ /app/
COPY runtime/rpcbroker.py \
     runtime/opengateway.py \
     runtime/trimsrv.py \
     runtime/mediasrv.py \
     runtime/accountsrv.py \
     runtime/bootstrap.py \
     runtime/filemonitor.py \
     /app/
COPY runtime/html/folder.html /app/html/folder.html
COPY runtime/nginx.conf /etc/nginx/nginx.conf
COPY runtime/html/signin.html /usr/share/nginx/html/signin
COPY runtime/entrypoint.sh /entrypoint.sh
COPY runtime/manifest /var/apps/trim.music/manifest

ENV INFRA_LOGGER_PATH=/data/log \
    MEDIA_CACHE_DIR=/data/cache/transcode \
    MUSIC_PATH=/vol1/1000/music \
    TRIM_API_TOKEN=fnos-music

EXPOSE 8080
VOLUME ["/data"]

ENTRYPOINT ["/entrypoint.sh"]
