#!/usr/bin/env python3
"""飞牛 accountsrv / connectsrv 桩。

app 的 /sys/info 会向两个固定 unix socket 发 HTTP 请求：
  POST /rpc/get-account-status  -> /var/run/trim.accountsrv.sock
  POST /api/v1/fn/status        -> /var/run/trim-connect.sock

下面的响应是按真实飞牛 OS（未登录飞牛账号）实测返回的：
  accountsrv: {"code":0,"msg":"success","data":{"account":"","status":2,"connectEntitlement":null}}
  connectsrv: {"result":"succ","data":{"status":"closed"}}

没有 accountsrv 时 /sys/info 会因连接失败返回 100001；补上这两个 socket 后
接口恢复成“未登录”状态，曲库和播放链路本身不依赖它们。
"""

import http.server
import json
import os
import socketserver
import threading
from urllib.parse import urlparse

ACCOUNT_SOCKET = os.environ.get("ACCOUNTSRV_SOCKET", "/var/run/trim.accountsrv.sock")
CONNECT_SOCKET = os.environ.get("CONNECTSRV_SOCKET", "/var/run/trim-connect.sock")
DEBUG = os.environ.get("DEBUG_STUB") == "1"

ACCOUNT_RESPONSE = {
    "code": 0,
    "msg": "success",
    "data": {
        "account": "",
        "status": 2,
        "connectEntitlement": None,
    },
}

CONNECT_RESPONSE = {
    "result": "succ",
    "data": {"status": "closed"},
}

ROUTES = {
    ACCOUNT_SOCKET: {
        "/rpc/get-account-status": ACCOUNT_RESPONSE,
    },
    CONNECT_SOCKET: {
        "/api/v1/fn/status": CONNECT_RESPONSE,
    },
}


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _handle(self):
        # 请求体当前用不到，但还是读掉，避免 keep-alive 连接里残留数据
        size = 0
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            pass
        if size > 0:
            self.rfile.read(size)

        path = urlparse(self.path).path
        if DEBUG:
            print("REQ", self.command, path, flush=True)

        payload = self.server.routes.get(path)
        if payload is None:
            return self._send(404, {"code": 100005, "msg": "not found"})
        self._send(200, payload)

    do_GET = _handle
    do_POST = _handle
    do_HEAD = _handle


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def __init__(self, path, routes):
        self.routes = routes
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        if os.path.exists(path):
            os.unlink(path)
        super().__init__(path, Handler)


def main():
    account = Server(ACCOUNT_SOCKET, ROUTES[ACCOUNT_SOCKET])
    connect = Server(CONNECT_SOCKET, ROUTES[CONNECT_SOCKET])

    threading.Thread(target=connect.serve_forever, daemon=True).start()
    account.serve_forever()


if __name__ == "__main__":
    main()
