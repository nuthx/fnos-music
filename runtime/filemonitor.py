#!/usr/bin/env python3
"""飞牛 file-monitor 服务桩。

官方音乐 App 通过 ZMQ 注册目录监听，服务端用 inotify 递归监听目录，
再把原始事件编码成 FlatBuffers Event 发布。协议结论见 reference/notes.md。
"""

import os
import select
import struct
import sys
from ctypes import CDLL, c_char_p, c_int, c_uint32, get_errno

import zmq

CMD_ENDPOINT = "ipc:///run/trim_message/trim.service.file.monitor.cmd"
MSG_ENDPOINT = "ipc:///run/trim_message/trim.service.file.monitor.msg"

COMMAND_WATCH = 101
COMMAND_ADD = 2
COMMAND_REMOVE = 5

IN_MOVED_FROM = 0x00000040
IN_MOVED_TO = 0x00000080
IN_CREATE = 0x00000100
IN_DELETE_SELF = 0x00000400
IN_UNMOUNT = 0x00002000
IN_Q_OVERFLOW = 0x00004000
IN_IGNORED = 0x00008000
IN_ISDIR = 0x40000000

DEFAULT_WATCH_MASK = 0x000007C8

libc = CDLL(None, use_errno=True)
libc.inotify_init1.argtypes = [c_int]
libc.inotify_init1.restype = c_int
libc.inotify_add_watch.argtypes = [c_int, c_char_p, c_uint32]
libc.inotify_add_watch.restype = c_int
libc.inotify_rm_watch.argtypes = [c_int, c_int]
libc.inotify_rm_watch.restype = c_int


class FlatBufferReader:
    def __init__(self, data):
        self.data = data
        self.root = struct.unpack_from("<I", data, 0)[0] if len(data) >= 4 else 0

    def field(self, index):
        data = self.data
        root = self.root
        if root + 4 > len(data):
            return 0
        vtable = root - struct.unpack_from("<i", data, root)[0]
        if vtable < 0 or vtable + 4 > len(data):
            return 0
        vtable_size = struct.unpack_from("<H", data, vtable)[0]
        entry = vtable + 4 + index * 2
        if entry + 2 > vtable + vtable_size or entry + 2 > len(data):
            return 0
        return struct.unpack_from("<H", data, entry)[0]

    def scalar(self, index, fmt):
        offset = self.field(index)
        if offset == 0:
            return 0
        position = self.root + offset
        size = struct.calcsize(fmt)
        if position + size > len(self.data):
            return 0
        return struct.unpack_from(fmt, self.data, position)[0]

    def string(self, index):
        offset = self.field(index)
        if offset == 0:
            return ""
        position = self.root + offset
        if position + 4 > len(self.data):
            return ""
        start = position + struct.unpack_from("<I", self.data, position)[0]
        if start + 4 > len(self.data):
            return ""
        length = struct.unpack_from("<I", self.data, start)[0]
        end = start + 4 + length
        if end > len(self.data):
            return ""
        return self.data[start + 4:end].decode("utf-8", "surrogateescape")


def parse_command(message):
    if len(message) < 8:
        return None
    command_type, _level = struct.unpack_from("<II", message, 0)
    if command_type != COMMAND_WATCH:
        return None
    reader = FlatBufferReader(message[8:])
    operation = reader.scalar(0, "<h")
    watch_mask = reader.scalar(2, "<I")
    path = reader.string(5)
    if not path:
        return None
    return operation, watch_mask, os.path.normpath(path)


def align(buffer, size):
    while len(buffer) % size:
        buffer.append(0)


def append_string_vector(buffer, values):
    align(buffer, 4)
    vector = len(buffer)
    buffer.extend(struct.pack("<I", len(values)))
    offsets = len(buffer)
    buffer.extend(b"\x00\x00\x00\x00" * len(values))

    positions = []
    for value in values:
        align(buffer, 4)
        position = len(buffer)
        raw = value.encode("utf-8", "surrogateescape")
        buffer.extend(struct.pack("<I", len(raw)))
        buffer.extend(raw)
        buffer.append(0)
        positions.append(position)

    for index, position in enumerate(positions):
        element = offsets + index * 4
        struct.pack_into("<I", buffer, element, position - element)
    return vector


def append_record_vector(buffer, records):
    align(buffer, 4)
    vector = len(buffer)
    buffer.extend(struct.pack("<I", len(records)))
    for folder_index, file_index, watch_mask, pid in records:
        buffer.extend(struct.pack("<HHII", folder_index, file_index, watch_mask, pid))
    return vector


def encode_event(folders, files, records):
    buffer = bytearray(b"\x00\x00\x00\x00")
    align(buffer, 4)

    vtable = len(buffer)
    # vtable：2 字节头 + 9 个字段偏移；表对象大小 16 字节。
    buffer.extend(struct.pack("<11H", 22, 16, 0, 0, 0, 0, 4, 0, 8, 0, 12))

    align(buffer, 4)
    table = len(buffer)
    buffer.extend(b"\x00" * 16)
    struct.pack_into("<i", buffer, table, table - vtable)

    folders_position = append_string_vector(buffer, folders)
    files_position = append_string_vector(buffer, files)
    records_position = append_record_vector(buffer, records)

    struct.pack_into("<I", buffer, table + 4, folders_position - (table + 4))
    struct.pack_into("<I", buffer, table + 8, files_position - (table + 8))
    struct.pack_into("<I", buffer, table + 12, records_position - (table + 12))
    struct.pack_into("<I", buffer, 0, table)
    return bytes(buffer)


class FileMonitor:
    def __init__(self, fd, publisher):
        self.fd = fd
        self.publisher = publisher
        self.wd_to_path = {}
        self.path_to_wd = {}
        self.root_masks = {}

    def add_watch(self, path, watch_mask):
        if not os.path.isdir(path):
            return False
        # IN_ISDIR 是事件标志，不是 inotify_add_watch 的合法 mask。
        wd = libc.inotify_add_watch(
            self.fd, os.fsencode(path), watch_mask & ~IN_ISDIR
        )
        if wd < 0:
            error = get_errno()
            print(
                f"filemonitor: add watch failed: {path}: {os.strerror(error)}",
                file=sys.stderr,
            )
            return False

        previous = self.wd_to_path.get(wd)
        if previous is not None and previous != path:
            self.path_to_wd.pop(previous, None)
        previous_wd = self.path_to_wd.get(path)
        if previous_wd is not None and previous_wd != wd:
            self.wd_to_path.pop(previous_wd, None)
        self.wd_to_path[wd] = path
        self.path_to_wd[path] = wd
        return True

    def add_tree(self, path, watch_mask):
        for current, _dirs, _files in os.walk(
            path, topdown=True, followlinks=False
        ):
            self.add_watch(current, watch_mask)

    def remove_watch(self, path):
        wd = self.path_to_wd.pop(path, None)
        if wd is None:
            return
        libc.inotify_rm_watch(self.fd, wd)
        self.wd_to_path.pop(wd, None)

    def remove_tree(self, path):
        prefix = path.rstrip(os.sep) + os.sep
        for current in sorted(self.path_to_wd, key=len, reverse=True):
            if current == path or current.startswith(prefix):
                self.remove_watch(current)

    def mask_for(self, path):
        for root, watch_mask in self.root_masks.items():
            if path == root or path.startswith(root.rstrip(os.sep) + os.sep):
                return watch_mask
        return DEFAULT_WATCH_MASK

    def handle_command(self, message, reply):
        command = parse_command(message)
        if command is None:
            reply.send(b"ok")
            return

        operation, watch_mask, path = command
        if operation == COMMAND_ADD:
            self.add_watch(path, watch_mask)
            self.root_masks[path] = watch_mask
            reply.send(b"ok")
            self.add_tree(path, watch_mask)
        elif operation == COMMAND_REMOVE:
            self.root_masks.pop(path, None)
            reply.send(b"ok")
            self.remove_tree(path)
        else:
            reply.send(b"ok")

    def read_events(self):
        while True:
            try:
                data = os.read(self.fd, 65536)
            except BlockingIOError:
                return
            if not data:
                return
            self.handle_events(data)

    def handle_events(self, data):
        records = []
        offset = 0
        while offset + 16 <= len(data):
            wd, watch_mask, _cookie, name_length = struct.unpack_from(
                "<iIII", data, offset
            )
            offset += 16
            raw_name = data[offset:offset + name_length].split(b"\x00", 1)[0]
            offset += name_length

            if watch_mask & IN_Q_OVERFLOW:
                print("filemonitor: inotify queue overflow", file=sys.stderr)
                continue
            # 自己 rm_watch 也会收到 IN_IGNORED，映射已先清理，忽略即可。
            if watch_mask & IN_IGNORED:
                continue

            parent = self.wd_to_path.get(wd)
            if parent is None:
                continue
            name = os.fsdecode(raw_name)
            path = os.path.join(parent, name) if name else parent

            if watch_mask & IN_ISDIR:
                if watch_mask & IN_CREATE:
                    self.add_tree(path, self.mask_for(parent))
                elif watch_mask & IN_MOVED_FROM:
                    self.remove_tree(path)
                elif watch_mask & IN_MOVED_TO:
                    self.add_tree(path, self.mask_for(parent))

            if watch_mask & (IN_DELETE_SELF | IN_UNMOUNT):
                self.remove_tree(path)

            records.append((os.path.dirname(path), os.path.basename(path), watch_mask))

        if records:
            self.publish(records)

    def publish(self, records):
        folders = []
        folder_indexes = {}
        files = []
        file_indexes = {}
        packed = []

        for folder, name, watch_mask in records:
            if folder not in folder_indexes:
                folder_indexes[folder] = len(folders)
                folders.append(folder)
            if name not in file_indexes:
                file_indexes[name] = len(files)
                files.append(name)
            packed.append(
                (folder_indexes[folder], file_indexes[name], watch_mask, 0)
            )

        self.publisher.send(encode_event(folders, files, packed))


def main():
    os.makedirs("/run/trim_message", exist_ok=True)

    context = zmq.Context()
    reply = context.socket(zmq.REP)
    publisher = context.socket(zmq.PUB)
    reply.setsockopt(zmq.LINGER, 0)
    publisher.setsockopt(zmq.LINGER, 0)
    reply.bind(CMD_ENDPOINT)
    publisher.bind(MSG_ENDPOINT)

    fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    if fd < 0:
        error = get_errno()
        raise OSError(error, os.strerror(error))

    monitor = FileMonitor(fd, publisher)
    poller = zmq.Poller()
    poller.register(reply, zmq.POLLIN)
    print(f"filemonitor: zmq {zmq.zmq_version()}, ready", flush=True)

    try:
        while True:
            events = dict(poller.poll(100))
            if reply in events:
                monitor.handle_command(reply.recv(), reply)
            readable, _, _ = select.select([fd], [], [], 0)
            if readable:
                monitor.read_events()
    finally:
        reply.close(0)
        publisher.close(0)
        context.term()
        os.close(fd)


if __name__ == "__main__":
    main()
