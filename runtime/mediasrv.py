#!/usr/bin/env python3
"""飞牛 mediasrv 桩（HTTP over unix:/var/run/mediasrv.socket）。

应用会 POST /api/v1/media：
  {"reqId":"...","req":"media.audioInfo","file":"/music/xxx.wav"}
用来取音频技术参数；离线环境没有 mediasrv，这里用 ffprobe 实现。

播放/转码链路：
  media.getMusicPlayLink -> 用 ffmpeg 生成 fMP4 HLS，返回 playLink
  GET <playLink>          -> app 的 HLSProxy 把浏览器请求转发到这里
  media.record / media.quit -> 心跳和退出
"""

import contextlib
import hashlib
import http.server
import json
import os
import re
import shutil
import socketserver
import stat
import subprocess
import threading
import time
from urllib.parse import unquote, urlparse

SOCKET_PATH = "/var/run/mediasrv.socket"
CACHE_DIR = os.environ.get("MEDIA_CACHE_DIR", "/data/cache/transcode")
MEDIA_DIR = os.path.join(CACHE_DIR, "media")
HLS_TIME = 2
DEBUG = os.environ.get("DEBUG_STUB") == "1"

# 同一时间只允许一个 ffmpeg 任务，避免多个播放请求同时压满 CPU；
# 缓存命中走 per-key 锁直接返回，不被正在转码的其他曲目阻塞。
_TRANSCODE_LOCK = threading.Lock()
_STATE_LOCK = threading.Lock()
# 每个 key 一把锁，带引用计数；最后一个使用者离开后移除，避免字典无上限增长
_KEY_LOCKS = {}
_QUIT_TIMERS = {}

CONTENT_TYPES = {
    ".m3u8": "application/vnd.apple.mpegurl",
    ".mp4": "video/mp4",
    ".m4s": "video/iso.segment",
}


def _safe_int(val, default=0):
    if val is None or val == "":
        return default
    try:
        return int(val)
    except (ValueError, TypeError):
        try:
            return int(float(val))
        except (ValueError, TypeError):
            return default


def _safe_float(val, default=0.0):
    if val is None or val == "":
        return default
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


class _KeyLock:
    __slots__ = ("lock", "refs")

    def __init__(self):
        self.lock = threading.Lock()
        self.refs = 0


@contextlib.contextmanager
def _key_lock(key):
    """按 key 串行化。进入时计数，退出时归零就从字典移除。"""
    with _STATE_LOCK:
        entry = _KEY_LOCKS.get(key)
        if entry is None:
            entry = _KeyLock()
            _KEY_LOCKS[key] = entry
        entry.refs += 1

    entry.lock.acquire()
    try:
        yield
    finally:
        entry.lock.release()
        with _STATE_LOCK:
            entry.refs -= 1
            if entry.refs == 0:
                _KEY_LOCKS.pop(key, None)


def _cancel_quit(key):
    with _STATE_LOCK:
        entry = _QUIT_TIMERS.pop(key, None)
    if entry is not None:
        entry[0].cancel()


def _extract_key(play_link):
    link = str(play_link or "")
    if not link.startswith("/media/"):
        return None
    key = link[len("/media/"):].split("/", 1)[0]
    if not re.fullmatch(r"[0-9a-f]{40}", key):
        return None
    return key


def empty_info():
    return {
        "index": 0,
        "codecName": "",
        "profile": "",
        "language": "",
        "sampleRate": 0,
        "bitsPerSample": 0,
        "channels": 0,
        "channelLayout": "",
        "bitrate": 0,
        "duration": 0,
        "durationUS": 0,
        "title": "",
        "beatsPerMinute": 0,
        "forced": 0,
        "isDefault": 0,
    }


def probe(path):
    """用 ffprobe 取第一条音频流的信息。"""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_streams",
             "-show_format", "-select_streams", "a:0", path],
            capture_output=True, timeout=30, check=True,
        ).stdout
        meta = json.loads(out)
        streams = meta.get("streams") or []
        if not streams:
            return empty_info()
        stream = streams[0]
        fmt = meta.get("format") or {}
        duration = _safe_float(fmt.get("duration")) or _safe_float(stream.get("duration"))
        bits = _safe_int(stream.get("bits_per_raw_sample")) or _safe_int(stream.get("bits_per_sample"))
        bitrate = _safe_int(stream.get("bit_rate")) or _safe_int(fmt.get("bit_rate"))
        tags = stream.get("tags") or {}
        disposition = stream.get("disposition") or {}
        return {
            "index": _safe_int(stream.get("index")),
            "codecName": stream.get("codec_name") or "",
            "profile": stream.get("profile") or "",
            "language": tags.get("language") or "",
            "sampleRate": _safe_int(stream.get("sample_rate")),
            "bitsPerSample": bits,
            "channels": _safe_int(stream.get("channels")),
            "channelLayout": stream.get("channel_layout") or "",
            "bitrate": bitrate,
            "duration": int(duration),
            "durationUS": int(duration * 1000000),
            "title": tags.get("title") or "",
            "beatsPerMinute": 0,
            "forced": 1 if disposition.get("forced") else 0,
            "isDefault": 1 if disposition.get("default") else 0,
        }
    except Exception as exc:
        print("probe failed:", path, exc, flush=True)
        return empty_info()


# 下载转码：app 自己算好输出路径，mediasrv 只负责把源文件转成目标格式。
# 任务按 output 路径索引，query 用 percent 表示进度（100 即完成）。
DOWNLOAD_TASKS = {}
_DOWNLOAD_LOCK = threading.Lock()


def _download_output(req):
    return os.path.abspath(req.get("output") or "")


def _download_codec_args(output):
    ext = os.path.splitext(output)[1].lower()
    if ext == ".mp3":
        return ["-c:a", "libmp3lame", "-b:a", "320k"]
    if ext in (".m4a", ".aac"):
        return ["-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart"]
    if ext == ".wav":
        return ["-c:a", "pcm_s16le"]
    if ext == ".ogg":
        return ["-c:a", "libvorbis", "-q:a", "6"]
    if ext == ".opus":
        return ["-c:a", "libopus", "-b:a", "192k"]
    return ["-c:a", "flac"]


def _download_ffmpeg_args(req):
    src = req.get("file") or ""
    out = req.get("output") or ""
    start = _safe_float(req.get("startTimestamp"), 0.0)
    end = _safe_float(req.get("endTimestamp"), -1.0)
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
    if start > 0:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", src]
    if end > start >= 0:
        args += ["-t", f"{end - start:.3f}"]
    args += ["-map", "0:a:0", "-vn", "-map_metadata", "0"]
    args += _download_codec_args(out)
    args += [out]
    return args


def _run_download_transcode(key, req):
    out = req.get("output") or ""
    try:
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with _DOWNLOAD_LOCK:
            task = DOWNLOAD_TASKS.get(key)
            if not task or task.get("canceled"):
                return
            proc = subprocess.Popen(
                _download_ffmpeg_args(req),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            task["proc"] = proc
        _, err = proc.communicate()
        with _DOWNLOAD_LOCK:
            task = DOWNLOAD_TASKS.get(key)
            if not task:
                return
            if task.get("canceled"):
                task["status"] = "canceled"
            elif proc.returncode == 0 and os.path.exists(out) and os.path.getsize(out) > 0:
                task["status"] = "ready"
                task["percent"] = 100
            else:
                task["status"] = "failed"
                task["errmsg"] = (err or b"").decode("utf-8", "replace")[-500:]
                with contextlib.suppress(OSError):
                    if os.path.exists(out):
                        os.remove(out)
    except Exception as exc:
        with _DOWNLOAD_LOCK:
            task = DOWNLOAD_TASKS.get(key)
            if task:
                task["status"] = "failed"
                task["errmsg"] = str(exc)


def start_download_transcode(req):
    key = _download_output(req)
    src = req.get("file") or ""
    out = req.get("output") or ""
    if not key or not src:
        return False
    try:
        fresh = (
            os.path.exists(out)
            and os.path.getsize(out) > 0
            and os.path.getmtime(out) >= os.path.getmtime(src)
        )
    except OSError:
        fresh = False
    with _DOWNLOAD_LOCK:
        task = DOWNLOAD_TASKS.get(key)
        if task and task.get("status") == "transcoding":
            return True
        if fresh:
            DOWNLOAD_TASKS[key] = {"status": "ready", "percent": 100, "proc": None}
            return True
        DOWNLOAD_TASKS[key] = {"status": "transcoding", "percent": 0, "proc": None}
    threading.Thread(target=_run_download_transcode, args=(key, req), daemon=True).start()
    return True


def query_download_transcode(req):
    key = _download_output(req)
    out = req.get("output") or ""
    with _DOWNLOAD_LOCK:
        task = DOWNLOAD_TASKS.get(key)
        if task:
            return task.get("status", "transcoding"), _safe_int(task.get("percent"), 0), task.get("errmsg", "")
    if out and os.path.exists(out) and os.path.getsize(out) > 0:
        return "ready", 100, ""
    return "missing", 0, ""


def cancel_download_transcode(req):
    key = _download_output(req)
    out = req.get("output") or ""
    with _DOWNLOAD_LOCK:
        task = DOWNLOAD_TASKS.pop(key, None)
        proc = task.get("proc") if task else None
        if task:
            task["canceled"] = True
    if proc and proc.poll() is None:
        with contextlib.suppress(Exception):
            proc.terminate()
    with contextlib.suppress(OSError):
        if out and os.path.exists(out):
            os.remove(out)


def _transcode_key(req, st):
    raw = "|".join(str(req.get(k, "")) for k in (
        "file", "audioIndex", "audioEncoder", "channels", "bitrate",
        "startTimestamp", "endTimestamp",
    ))
    # 把文件修改时间/大小纳入 key：原地替换歌曲后不会继续命中旧转码缓存
    raw += f"|{st.st_mtime_ns}|{st.st_size}"
    return hashlib.sha1(raw.encode()).hexdigest()


def _ffmpeg_args(req, outdir):
    encoder = str(req.get("audioEncoder") or "flac").lower()
    # fMP4 封装不支持原始 pcm_s16le，回落到同样无损的 flac
    codec = {
        "flac": "flac",
        "aac": "aac",
        "mp3": "libmp3lame",
        "opus": "libopus",
        "pcm": "flac",
    }.get(encoder, "flac")

    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]

    start = _safe_float(req.get("startTimestamp"), 0.0)
    end = _safe_float(req.get("endTimestamp"), -1.0)
    if start > 0:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", req.get("file", "")]
    if end > start >= 0:
        args += ["-t", f"{end - start:.3f}"]

    audio_index = _safe_int(req.get("audioIndex"), 0)
    args += ["-map", f"0:{audio_index}", "-vn", "-c:a", codec]

    channels = _safe_int(req.get("channels"), 0)
    if channels > 0:
        args += ["-ac", str(channels)]

    bitrate = _safe_int(req.get("bitrate"), 0)
    if codec != "flac" and bitrate > 0:
        if bitrate < 1000:
            bitrate *= 1000
        args += ["-b:a", str(bitrate)]

    args += [
        "-strict", "-2",
        "-f", "hls",
        "-hls_time", str(HLS_TIME),
        "-hls_playlist_type", "vod",
        "-hls_segment_type", "fmp4",
        "-hls_fmp4_init_filename", "init.mp4",
        "-hls_segment_filename", os.path.join(outdir, "%05d.m4s"),
        os.path.join(outdir, "preset.m3u8"),
    ]
    return args


def build_hls(req):
    """生成 HLS，返回 (playLink, hlsTime)；失败返回 (None, 0)。"""
    src = req.get("file") or ""
    try:
        st = os.stat(src)
    except OSError:
        print("transcode: file not found", src, flush=True)
        return None, 0
    if not stat.S_ISREG(st.st_mode):
        print("transcode: not a regular file", src, flush=True)
        return None, 0

    key = _transcode_key(req, st)
    outdir = os.path.join(MEDIA_DIR, key)
    playlist = os.path.join(outdir, "preset.m3u8")

    with _key_lock(key):
        _cancel_quit(key)
        if os.path.isfile(playlist):
            try:
                os.utime(outdir, None)
            except OSError:
                pass
            return f"/media/{key}/preset.m3u8", HLS_TIME

        with _TRANSCODE_LOCK:
            if not os.path.isfile(playlist):
                tmpdir = outdir + ".tmp"
                shutil.rmtree(tmpdir, ignore_errors=True)
                os.makedirs(tmpdir, exist_ok=True)
                try:
                    subprocess.run(
                        _ffmpeg_args(req, tmpdir),
                        capture_output=True, timeout=600, check=True,
                    )
                except Exception as exc:
                    stderr = getattr(exc, "stderr", b"") or b""
                    print("transcode failed:", src, exc,
                          stderr.decode(errors="replace")[-500:], flush=True)
                    shutil.rmtree(tmpdir, ignore_errors=True)
                    return None, 0
                shutil.rmtree(outdir, ignore_errors=True)
                os.replace(tmpdir, outdir)
        _cancel_quit(key)
        try:
            os.utime(outdir, None)
        except OSError:
            pass

    return f"/media/{key}/preset.m3u8", HLS_TIME


def schedule_drop_play_link(play_link, delay=30):
    """延迟删除缓存；若期间有重播或其他用户访问，则跳过删除。"""
    key = _extract_key(play_link)
    if not key:
        return
    scheduled_at = time.time()

    def _drop():
        with _key_lock(key):
            with _STATE_LOCK:
                current = _QUIT_TIMERS.get(key)
                if current is None or current[1] != scheduled_at:
                    return
                _QUIT_TIMERS.pop(key, None)
            outdir = os.path.join(MEDIA_DIR, key)
            try:
                if os.stat(outdir).st_mtime >= scheduled_at:
                    return
            except OSError:
                return
            shutil.rmtree(outdir, ignore_errors=True)

    timer = threading.Timer(delay, _drop)
    timer.daemon = True
    with _STATE_LOCK:
        old = _QUIT_TIMERS.pop(key, None)
        if old is not None:
            old[0].cancel()
        _QUIT_TIMERS[key] = (timer, scheduled_at)
    timer.start()


def cleanup_stale_tmp():
    """启动时清理上次异常退出遗留的 .tmp 目录。"""
    try:
        for entry in os.scandir(MEDIA_DIR):
            if entry.name.endswith(".tmp"):
                shutil.rmtree(entry.path, ignore_errors=True)
    except OSError:
        pass


def janitor():
    """定期清理没人再访问的 HLS 缓存，避免整轨 FLAC 把磁盘吃满。"""
    while True:
        time.sleep(600)
        cutoff = time.time() - 2 * 3600
        try:
            for entry in os.scandir(MEDIA_DIR):
                try:
                    if entry.stat().st_mtime < cutoff:
                        shutil.rmtree(entry.path, ignore_errors=True)
                except OSError:
                    pass
        except OSError:
            pass


def parse_range(header, size):
    """解析单个 HTTP Range 头，返回 (status, start, end) 或 (416, 0, -1)。"""
    if not header:
        return 200, 0, size - 1
    match = re.match(r"bytes=(\d*)-(\d*)$", header.strip())
    if not match:
        return 200, 0, size - 1
    raw_start, raw_end = match.group(1), match.group(2)
    if size <= 0 or (not raw_start and not raw_end):
        return 416, 0, -1
    if not raw_start:
        # 后缀范围：bytes=-N 表示最后 N 字节
        suffix = int(raw_end)
        if suffix <= 0:
            return 416, 0, -1
        start = max(0, size - suffix)
        end = size - 1
    else:
        start = int(raw_start)
        end = min(int(raw_end), size - 1) if raw_end else size - 1
    if start >= size or start > end:
        return 416, 0, -1
    return 206, start, end


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send(self, status, body=b"", content_type="application/json", extra=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _serve_media(self, path):
        rel = unquote(path[len("/media/"):])
        target = os.path.realpath(os.path.join(MEDIA_DIR, rel))
        if not target.startswith(os.path.realpath(MEDIA_DIR) + os.sep):
            return self._send(403, b"forbidden", "text/plain")
        if not os.path.isfile(target):
            return self._send(404, b"not found", "text/plain")

        try:
            size = os.path.getsize(target)
            ctype = CONTENT_TYPES.get(
                os.path.splitext(target)[1].lower(), "application/octet-stream"
            )
            status, start, end = parse_range(self.headers.get("Range", ""), size)
            if status == 416:
                return self._send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})

            # 访问即续期，janitor 和 media.quit 都不会误删活跃缓存
            try:
                os.utime(os.path.dirname(target), None)
            except OSError:
                pass

            if size == 0:
                body = b""
            else:
                with open(target, "rb") as fh:
                    fh.seek(start)
                    body = fh.read(end - start + 1)
        except FileNotFoundError:
            return self._send(404, b"not found", "text/plain")

        extra = {"Accept-Ranges": "bytes"}
        if status == 206:
            extra["Content-Range"] = f"bytes {start}-{end}/{size}"
        self._send(status, body, ctype, extra)

    def _handle(self):
        parsed = urlparse(self.path)
        if self.command in ("GET", "HEAD") and parsed.path.startswith("/media/"):
            return self._serve_media(parsed.path)

        size = _safe_int(self.headers.get("Content-Length"), 0)
        raw = self.rfile.read(size) if size > 0 else b""
        try:
            req = json.loads(raw) if raw else {}
            if not isinstance(req, dict):
                req = {}
        except ValueError:
            req = {}
        if DEBUG:
            print("REQ", self.command, self.path, json.dumps(req)[:500], flush=True)
        req_id = req.get("reqid") or req.get("reqId") or ""
        name = req.get("req", "")

        if name == "media.version":
            payload = {
                "reqid": req_id,
                "result": "succ",
                "errno": 0,
                "errmsg": "",
                "version": {"major": 0, "minor": 8, "patch": 43},
            }
        elif name == "media.getMusicPlayLink":
            play_link, hls_time = build_hls(req)
            if play_link:
                payload = {
                    "reqid": req_id,
                    "result": "succ",
                    "playLink": play_link,
                    "hlsTime": hls_time,
                    "selectedAudioIndex": _safe_int(req.get("audioIndex"), 0),
                    "selectedSubtitleIndex": -1,
                    "keyFrameInterval": 0,
                }
            else:
                payload = {"reqid": req_id, "result": "fail", "errno": 8192}
        elif name == "media.audioInfo":
            payload = {
                "reqid": req_id,
                "result": "succ",
                "info": [probe(req.get("file", ""))],
            }
        elif name == "media.quit":
            payload = {"reqid": req_id, "result": "succ", "errno": 0, "errmsg": ""}
            # 稍等再删，避免前端刚退出时还有收尾的 segment 请求
            schedule_drop_play_link(req.get("playLink"), delay=30)
        elif name == "media.addTranscodingMusic":
            ok = start_download_transcode(req)
            payload = {
                "reqid": req_id,
                "result": "succ" if ok else "fail",
                "errno": 0 if ok else 8192,
                "errmsg": "" if ok else "invalid transcode params",
            }
        elif name == "media.queryTranscodingMusic":
            status, percent, errmsg = query_download_transcode(req)
            if status in ("missing", "failed", "canceled"):
                payload = {
                    "reqid": req_id,
                    "result": "fail",
                    "errno": 8192,
                    "errmsg": errmsg or ("transcode task not found" if status == "missing" else status),
                    "percent": 0,
                }
            else:
                payload = {
                    "reqid": req_id,
                    "result": "succ",
                    "errno": 0,
                    "errmsg": errmsg,
                    "percent": percent,
                }
        elif name == "media.cancelTranscodingMusic":
            cancel_download_transcode(req)
            payload = {"reqid": req_id, "result": "succ", "errno": 0, "errmsg": ""}
        else:
            print("UNKNOWN_REQ", name, json.dumps(req)[:2000], flush=True)
            payload = {"reqid": req_id, "result": "succ", "errno": 0, "errmsg": ""}

        self._send(200, json.dumps(payload).encode())

    do_POST = _handle
    do_GET = _handle
    do_HEAD = _handle


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True


def main():
    os.makedirs(MEDIA_DIR, exist_ok=True)
    cleanup_stale_tmp()
    threading.Thread(target=janitor, daemon=True).start()
    os.makedirs(os.path.dirname(SOCKET_PATH), exist_ok=True)
    if os.path.exists(SOCKET_PATH):
        os.unlink(SOCKET_PATH)
    Server(SOCKET_PATH, Handler).serve_forever()


if __name__ == "__main__":
    main()
