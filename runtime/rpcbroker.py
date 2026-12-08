#!/usr/bin/env python3
"""最小 rpcbroker 桩。

飞牛音乐启动时会对 /run/trim_app_cgi/rpcbroker 发 com.trim.rpcbroker.apply，
拿不到授权就 panic。这里按真实响应格式回一个 "succ" + 服务清单，
让进程能离线起来；下游服务由 trimsrv.py 承接。
"""

import json
import os
import socket
import struct
import threading

SOCKET_PATH = "/run/trim_app_cgi/rpcbroker"
MAGIC = b"CPRT"
HEADER_FIXED = 30

SERVICES = [
    ("com.trim.main", "TRIM Service", "/run/trim_srv.socket", 1),
    ("com.trim.sysinfo", "System Info Provider Service", "/run/trim_app_cgi/sysinfo", 0),
    ("com.trim.filestor", "File Storage Service", "/run/trim_app_cgi/filestor", 0),
    ("com.trim.extdev", "extdev service", "/run/trim_app_cgi/extdev", 0),
    ("com.trim.usersrv", "User Service", "/run/trim_app_cgi/usersrv", 0),
    ("com.trim.imagesrv", "imagesrv", "/run/trim_app_cgi/imagesrv", 0),
    ("com.trim.network", "network manager Service", "/run/trim_app_cgi/network", 0),
]


def read_exact(conn, size):
    buf = b""
    while len(buf) < size:
        chunk = conn.recv(size - len(buf))
        if not chunk:
            raise ConnectionError("eof")
        buf += chunk
    return buf


def reply(conn):
    conn.settimeout(10)
    header = read_exact(conn, HEADER_FIXED)
    if header[0:4] != MAGIC:
        raise ValueError("bad magic")
    appid_len, uuid_len, body_len = struct.unpack("<HHH", header[14:20])
    rest = read_exact(conn, appid_len + uuid_len + body_len)
    appid = rest[:appid_len]
    uuid = rest[appid_len:appid_len + uuid_len]
    body = json.loads(rest[appid_len + uuid_len:])

    req = body.get("data", {})
    payload = json.dumps({
        "data": {
            "data": [
                {"id": sid, "name": name, "ip": "", "uds": uds, "type": kind, "token": "reserved"}
                for sid, name, uds, kind in SERVICES
            ],
            "reqid": req.get("reqid", ""),
            "result": "succ",
            "rev": "0.1",
            "req": req.get("req", ""),
        }
    }).encode()

    out = bytearray(header)
    out[18:20] = struct.pack("<H", len(payload))
    conn.sendall(bytes(out) + appid + uuid + payload)


def _handle_conn(conn):
    try:
        reply(conn)
    except Exception as exc:
        print("rpcbroker stub error:", exc, flush=True)
    finally:
        conn.close()


def main():
    os.makedirs(os.path.dirname(SOCKET_PATH), exist_ok=True)
    if os.path.exists(SOCKET_PATH):
        os.unlink(SOCKET_PATH)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(SOCKET_PATH)
    server.listen(16)
    while True:
        conn, _ = server.accept()
        threading.Thread(target=_handle_conn, args=(conn,), daemon=True).start()


if __name__ == "__main__":
    main()
