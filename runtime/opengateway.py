#!/usr/bin/env python3
"""飞牛 open gateway（/var/run/trim_open_gateway_apiscope.socket）桩。

应用会 POST /api/v1/trimapp，body 形如：
  {"reqId":"<uuid>","req":"trim.file.getSharedAccessibleFolders","appName":"trim.music","data":{}}

真网关要 fnOS 注入的 TRIM_API_TOKEN 做 Bearer 鉴权，这里不校验 token，
直接按真实响应格式返回 MUSIC_PATH 中的目录列表，让 shared-library/scan 正常授权落库。
"""

import http.server
import json
import os
import socketserver

SOCKET_PATH = "/var/run/trim_open_gateway_apiscope.socket"
MUSIC_PATH = os.environ.get("MUSIC_PATH", "")
# 真网关返回 {"code":0,"msg":"","data":{"paths":["/vol02/1000-1-xxxxxxxx"]}}
RESPONSE = {
    "code": 0,
    "msg": "",
    "data": {"paths": [MUSIC_PATH] if MUSIC_PATH else []},
}


def validate_music_path():
    if not os.path.isdir(MUSIC_PATH):
        raise SystemExit(f"opengateway: MUSIC_PATH 目录不存在: {MUSIC_PATH}")


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _handle(self):
        size = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(size) if size > 0 else b""
        try:
            data = json.loads(raw) if raw else {}
            req_id = data.get("reqId", "") if isinstance(data, dict) else ""
        except ValueError:
            req_id = ""
        body = json.dumps(dict(RESPONSE, reqId=req_id)).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_POST = _handle
    do_GET = _handle


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True


def main():
    validate_music_path()
    os.makedirs(os.path.dirname(SOCKET_PATH), exist_ok=True)
    if os.path.exists(SOCKET_PATH):
        os.unlink(SOCKET_PATH)
    Server(SOCKET_PATH, Handler).serve_forever()


if __name__ == "__main__":
    main()
