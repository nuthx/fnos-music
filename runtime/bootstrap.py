#!/usr/bin/env python3
"""首次启动时准备应用状态和管理员。

飞牛原版的初始化走 OAuth（/initialization/prepare 要飞牛的 code），离线环境
调不通，所以这里直接写库。
用户名和密码创建后都可以在页面里改，环境变量不参与。
表结构由 trim-music 启动时自己迁移出来，所以本脚本要在 socket 就绪后执行。
"""

import datetime
import hashlib
import os
import sqlite3
import time
import uuid

import bcrypt

DB = "/data/db/music.db"
READY_COLUMN = ("lyric", "path")

DEFAULT_ADMIN_USER = "admin"
DEFAULT_ADMIN_PASSWORD = "password"


def now():
    return datetime.datetime.now().isoformat(sep=" ", timespec="microseconds")


def bcrypt_hash(password):
    # 前端提交的是 sha256(密码) 的 hex，服务端再对它做 bcrypt（cost 12）
    material = hashlib.sha256(password.encode()).hexdigest().encode()
    return bcrypt.hashpw(material, bcrypt.gensalt(rounds=12)).decode()


def get_app_state(db, key):
    row = db.execute("select v from app_state where k = ?", (key,)).fetchone()
    return row["v"] if row else None


def set_app_state(db, key, value):
    ts = now()
    db.execute(
        """insert into app_state(k, v, created_at, updated_at) values (?, ?, ?, ?)
           on conflict(k) do update set v = excluded.v, updated_at = excluded.updated_at""",
        (key, value, ts, ts),
    )


def ensure_app_state(db):
    for key, value in (
        ("initialized", "true"),
        ("server_guid", uuid.uuid4().hex),
        ("server_name", "fnos-music"),
        ("server_lang", os.environ.get("SERVER_LANG") or "zh-CN"),
    ):
        if get_app_state(db, key) is None:
            set_app_state(db, key, value)


def ensure_admin(db):
    row = db.execute(
        "select id from user where role = 'admin' and status = 'active' limit 1"
    ).fetchone()
    if row is not None:
        print("bootstrap: admin exists, skip")
        return

    name = DEFAULT_ADMIN_USER
    ts = now()
    db.execute(
        """insert into user(guid, name, name_latin_full, password, role, created_by,
                            status, created_at, updated_at, shared_library_access_mode)
           values (?, ?, ?, ?, 'admin', 'manual', 'active', ?, ?, 'all')""",
        (uuid.uuid4().hex, name, name, bcrypt_hash(DEFAULT_ADMIN_PASSWORD), ts, ts),
    )
    print(f"bootstrap: created admin {name}")
    print("bootstrap: 初始密码是 password，登录后请立即在设置里修改")


def wait_for_schema(db, timeout=60):
    """socket 会在迁移完成前就绪，这里等到最后一条迁移落地。"""
    table, column = READY_COLUMN
    for _ in range(timeout):
        try:
            cols = {row[1] for row in db.execute(f"pragma table_info({table})")}
        except sqlite3.DatabaseError:
            cols = set()
        if column in cols:
            return
        time.sleep(1)
    raise SystemExit("bootstrap: schema not ready")


def main():
    if not os.path.exists(DB):
        raise SystemExit(f"bootstrap: {DB} not found, is trim-music started?")
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    wait_for_schema(db)
    ensure_app_state(db)
    ensure_admin(db)
    db.commit()
    db.close()


if __name__ == "__main__":
    main()
