#!/bin/sh
set -e

mkdir -p /data/db /data/log /data/meta /data/cache/transcode /var/run /run/trim_app_cgi \
    /run/trim_message
cd /data

# MUSIC_PATH 指向容器内的音乐目录，目录不存在就直接报错
MUSIC_PATH="${MUSIC_PATH:-}"
if [ ! -d "$MUSIC_PATH" ]; then
    echo "entrypoint: MUSIC_PATH 目录不存在: $MUSIC_PATH" >&2
    exit 1
fi
export MUSIC_PATH

STUB_SOCKETS="/run/trim_app_cgi/rpcbroker /run/trim_srv.socket \
/run/trim_app_cgi/usersrv /run/trim_app_cgi/filestor /run/trim_app_cgi/sysinfo \
/run/trim_app_cgi/imagesrv /run/trim_app_cgi/network /run/trim_app_cgi/extdev \
/var/run/trim_open_gateway_apiscope.socket /var/run/mediasrv.socket \
/var/run/trim.accountsrv.sock /var/run/trim-connect.sock \
/run/trim_message/trim.service.file.monitor.cmd \
/run/trim_message/trim.service.file.monitor.msg"

# 清理上次容器异常退出或重启残留的旧 socket，避免就绪检测误判
rm -f $STUB_SOCKETS /var/run/trim_music.socket

RPCBROKER_PID=""
OPENGATEWAY_PID=""
TRIMSRV_PID=""
MEDIASRV_PID=""
ACCOUNTSRV_PID=""
FILEMONITOR_PID=""
TRIM_PID=""
NGINX_PID=""

is_alive() {
    [ -n "$1" ] || return 1
    [ -r "/proc/$1/stat" ] || return 1
    case "$(cat "/proc/$1/stat" 2>/dev/null)" in
        *") Z "*) return 1 ;;
    esac
    return 0
}

shutdown() {
    trap - TERM INT
    for pid in "$NGINX_PID" "$TRIM_PID" "$FILEMONITOR_PID" "$MEDIASRV_PID" "$ACCOUNTSRV_PID" "$TRIMSRV_PID" "$OPENGATEWAY_PID" "$RPCBROKER_PID"; do
        [ -n "$pid" ] && kill -TERM "$pid" 2>/dev/null || true
    done
    # 等待主程序先落盘退出，保护 SQLite WAL 和 bleve 索引
    if [ -n "$TRIM_PID" ]; then
        w=0
        while is_alive "$TRIM_PID" && [ $w -lt 50 ]; do
            sleep 0.1
            w=$((w + 1))
        done
    fi
    wait 2>/dev/null || true
}

trap 'shutdown; exit 0' TERM INT

python3 /app/rpcbroker.py &
RPCBROKER_PID=$!
python3 /app/opengateway.py &
OPENGATEWAY_PID=$!
python3 /app/trimsrv.py &
TRIMSRV_PID=$!
python3 /app/mediasrv.py &
MEDIASRV_PID=$!
python3 /app/accountsrv.py &
ACCOUNTSRV_PID=$!
python3 /app/filemonitor.py &
FILEMONITOR_PID=$!

# trim-music 启动时会立刻向各服务桩发请求，等所有 socket 全部 bind 完再启动
i=0
ready=0
while [ $i -lt 100 ]; do
    ready=1
    for sock in $STUB_SOCKETS; do
        [ -S "$sock" ] || ready=0
    done
    [ "$ready" -eq 1 ] && break
    sleep 0.1
    i=$((i + 1))
done
if [ "$ready" -ne 1 ]; then
    echo "entrypoint: stub sockets not ready after 10s" >&2
    shutdown
    exit 1
fi
sleep 0.2

LD_PRELOAD=/usr/local/lib/libzmq_version_shim.so /app/trim-music &
TRIM_PID=$!

i=0
while [ ! -S /var/run/trim_music.socket ] && [ $i -lt 60 ]; do
    if ! is_alive "$TRIM_PID"; then
        echo "entrypoint: trim-music exited during startup" >&2
        shutdown
        exit 1
    fi
    sleep 1
    i=$((i + 1))
done
if [ ! -S /var/run/trim_music.socket ]; then
    echo "entrypoint: trim_music.socket not ready after 60s" >&2
    shutdown
    exit 1
fi

python3 /app/bootstrap.py

python3 - <<'PY'
import json
import os

paths = [os.environ.get("MUSIC_PATH", "")]
template = open("/app/html/folder.html", encoding="utf-8").read()
# 输出路径由前端写死的 URL /app-auth/pick-shared-file 决定，不要跟着模板文件名改
target = "/usr/share/nginx/html/app-auth/pick-shared-file"
os.makedirs(os.path.dirname(target), exist_ok=True)
safe_json = json.dumps(paths).replace("</", "<\\/")
with open(target, "w", encoding="utf-8") as fp:
    fp.write(template.replace("__MUSIC_PATHS__", safe_json))
PY

nginx -g 'daemon off;' &
NGINX_PID=$!

# 监管关键子进程：任一崩溃则整体退出，交由 Docker restart 策略拉起
while true; do
    for item in \
        "trim-music:$TRIM_PID" \
        "nginx:$NGINX_PID" \
        "rpcbroker:$RPCBROKER_PID" \
        "opengateway:$OPENGATEWAY_PID" \
        "trimsrv:$TRIMSRV_PID" \
        "mediasrv:$MEDIASRV_PID" \
        "accountsrv:$ACCOUNTSRV_PID" \
        "filemonitor:$FILEMONITOR_PID"; do
        name=${item%%:*}
        pid=${item#*:}
        if ! is_alive "$pid"; then
            echo "entrypoint: $name (pid $pid) exited unexpectedly" >&2
            shutdown
            exit 1
        fi
    done
    sleep 2 &
    wait $! || true
done
