#!/usr/bin/env python3
"""飞牛 trimrpc 服务桩（usersrv / filestor / sysinfo / imagesrv / network / extdev）。

协议是 CPRT 帧：30 字节头 + appid + uuid + JSON body。
真实响应格式：
  {"data":{"data":<payload>,"reqid":"...","result":"succ","rev":"0.1","req":"<req>"}}

目前实现 usersrv.getUserId、filestor.getAppAuthorizedDir、imagesrv.image.resize，
其它未实现的请求返回空对象，遇到新的依赖再补。
"""

import json
import os
import socket
import sqlite3
import struct
import threading
import time

from PIL import Image, ImageOps

MAGIC = b"CPRT"
HEADER_FIXED = 30
DEBUG = os.environ.get("DEBUG_STUB") == "1"

SOCKETS = [
    "/run/trim_app_cgi/usersrv",
    "/run/trim_app_cgi/filestor",
    "/run/trim_app_cgi/sysinfo",
    "/run/trim_app_cgi/imagesrv",
    "/run/trim_app_cgi/network",
    "/run/trim_app_cgi/extdev",
    "/run/trim_srv.socket",
]

MUSIC_PATH = os.environ.get("MUSIC_PATH", "")
DB = "/data/db/music.db"

PAYLOADS = {
    "com.trim.usersrv.getUserId": {"uid": int(os.environ.get("APP_UID", "1000"))},
}


def validate_music_path():
    if not os.path.isdir(MUSIC_PATH):
        raise SystemExit(f"trimsrv: MUSIC_PATH 目录不存在: {MUSIC_PATH}")


def authorized_dirs():
    """授权目录列表。uname 以数据库里的管理员名为准（用户可能在页面里改过）。"""
    uname = "admin"
    try:
        db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=1)
        try:
            row = db.execute(
                """select name from user
                   where role = 'admin' and status = 'active' order by id limit 1"""
            ).fetchone()
        finally:
            db.close()
        if row:
            uname = row[0]
    except sqlite3.Error:
        pass

    # 按真实飞牛响应的字段来，前端靠 path 前缀（/volN）把目录归类成"存储空间"，
    # 归类不上的路径不会出现在文件选择器里
    if not MUSIC_PATH:
        return []
    return [
        {
            "path": MUSIC_PATH,
            "storageType": 2,
            "type": 1,
            "comment": "/",
            "proto": "http",
            "address": "127.0.0.1",
            "port": 6060,
            "username": "",
            "uname": uname,
            "cloudStorageType": 0,
        }
    ]


def read_exact(conn, size):
    buf = b""
    while len(buf) < size:
        chunk = conn.recv(size - len(buf))
        if not chunk:
            raise ConnectionError("eof")
        buf += chunk
    return buf


IMAGE_ENCODERS = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
}


def _normalize_image(im):
    """按 EXIF 校正方向，并在缩放前统一到适合 LANCZOS 的色彩模式。"""
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "PA") or (
        im.mode == "P" and "transparency" in im.info
    ):
        return im.convert("RGBA")
    if im.mode.startswith("I;16"):
        return im.point(lambda x: x >> 8).convert("L").convert("RGB")
    if im.mode != "RGB":
        return im.convert("RGB")
    return im


def resize_image(req):
    """实现 com.trim.imagesrv.image.resize。

    音乐 app 请求形如：
      {"file": "<封面原图>", "fileType": ".png", "jpgQuality": 75,
       "output": [{"encoder": ".jpg", "output": "<临时缩略图>",
                   "shorterLength": 400}]}
    缩略图写进 output 指定的临时文件，app 随后自己改名成 <coverID>_w<size>.jpg。
    """
    src = req.get("file") or ""
    outputs = req.get("output") or []
    quality = int(req.get("jpgQuality") or 75)
    quality = max(1, min(100, quality))
    result = {}

    with Image.open(src) as raw_im:
        raw_im.load()
        im = _normalize_image(raw_im)
        width, height = im.size
        for item in outputs:
            dst = item.get("output") or ""
            if not dst:
                continue
            shorter = int(item.get("shorterLength") or 0)
            longer = int(item.get("longerLength") or 0)
            if shorter > 0 and min(width, height) > 0:
                scale = shorter / min(width, height)
            elif longer > 0 and max(width, height) > 0:
                scale = longer / max(width, height)
            else:
                continue
            size = (max(1, round(width * scale)), max(1, round(height * scale)))
            thumb = im.resize(size, Image.LANCZOS)

            encoder = str(item.get("encoder") or ".jpg").lower()
            fmt = IMAGE_ENCODERS.get(encoder, "JPEG")
            if fmt == "JPEG" and thumb.mode == "RGBA":
                canvas = Image.new("RGB", thumb.size, (255, 255, 255))
                canvas.paste(thumb, mask=thumb.getchannel("A"))
                thumb = canvas
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if fmt == "JPEG":
                thumb.save(dst, fmt, quality=quality, optimize=True)
            else:
                thumb.save(dst, fmt)
            result = {
                "width": size[0],
                "height": size[1],
                "size": os.path.getsize(dst),
            }

    return result


def handle(conn):
    conn.settimeout(30)
    header = read_exact(conn, HEADER_FIXED)
    if header[0:4] != MAGIC:
        raise ValueError("bad magic")
    appid_len, uuid_len, body_len = struct.unpack("<HHH", header[14:20])
    rest = read_exact(conn, appid_len + uuid_len + body_len)
    appid = rest[:appid_len]
    uuid = rest[appid_len:appid_len + uuid_len]
    req = json.loads(rest[appid_len + uuid_len:]).get("data", {})
    name = req.get("req", "")
    if DEBUG:
        print("REQ", name, json.dumps(req)[:200], flush=True)

    status = "succ"
    if name == "com.trim.imagesrv.image.resize":
        try:
            data = resize_image(req)
        except Exception as exc:
            print("image.resize failed:", exc, flush=True)
            data = {}
            status = "fail"
    elif name == "com.trim.filestor.getAppAuthorizedDir":
        data = authorized_dirs()
    else:
        data = PAYLOADS.get(name, {})

    payload = json.dumps({
        "data": {
            "data": data,
            "reqid": req.get("reqid", ""),
            "result": status,
            "rev": "0.1",
            "req": name,
        }
    }).encode()

    out = bytearray(header)
    out[18:20] = struct.pack("<H", len(payload))
    conn.sendall(bytes(out) + appid + uuid + payload)


def _handle_conn(conn, path):
    try:
        handle(conn)
    except Exception as exc:
        print(f"{path}: {exc}", flush=True)
    finally:
        conn.close()


def serve(path):
    if os.path.exists(path):
        os.unlink(path)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(path)
    server.listen(32)
    while True:
        conn, _ = server.accept()
        threading.Thread(target=_handle_conn, args=(conn, path), daemon=True).start()


def main():
    validate_music_path()
    for path in SOCKETS:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        threading.Thread(target=serve, args=(path,), daemon=True).start()
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
