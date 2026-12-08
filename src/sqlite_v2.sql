ALTER TABLE "user"
    ADD COLUMN shared_library_access_mode TEXT NOT NULL DEFAULT 'none'; -- none、all、partial
ALTER TABLE "user"
    ADD COLUMN last_accessed_at DATETIME;

-- 兼容第一版的老数据，默认都是全部可访问
UPDATE "user"
SET shared_library_access_mode = 'all'
WHERE status != 'deleted';

-- 用户歌单
DROP TABLE IF EXISTS "playlist";
CREATE TABLE "playlist"
(
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    guid       TEXT     NOT NULL UNIQUE, -- 不可被遍历的全局唯一id
    name       TEXT     NOT NULL,
    cover_guid TEXT,
    user_id    INTEGER  NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_playlist_user_id_created_at ON playlist (user_id, created_at DESC);


DROP TABLE IF EXISTS "playlist_track";
CREATE TABLE "playlist_track"
(
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER  NOT NULL,                           -- 冗余字段
    playlist_id INTEGER  NOT NULL,
    track_id    INTEGER  NOT NULL,
    added_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, -- 加入/再次加入的时间，排序依据
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_playlist_track_playlist_id_track_id UNIQUE (playlist_id, track_id)
);
CREATE INDEX idx_playlist_track_playlist_added ON playlist_track (playlist_id, added_at DESC);
CREATE INDEX IF NOT EXISTS idx_playlist_track_track_id ON playlist_track (track_id);


DROP TABLE IF EXISTS "user_track_lyric_offset";
CREATE TABLE "user_track_lyric_offset"
(
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER  NOT NULL,
    track_id   INTEGER  NOT NULL,
    lyric_id   INTEGER  NOT NULL,
    offset_ms  INTEGER  NOT NULL DEFAULT 0, -- 毫秒；正=提前，负=延后
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_user_track_lyric_offset UNIQUE (user_id, track_id, lyric_id)
);
CREATE INDEX idx_user_track_lyric_offset_user_id_track_id ON user_track_lyric_offset (user_id, track_id);
CREATE INDEX idx_user_track_lyric_offset_track_id ON user_track_lyric_offset (track_id);
CREATE INDEX idx_user_track_lyric_offset_lyric_id ON user_track_lyric_offset (lyric_id);


CREATE TABLE IF NOT EXISTS "user_sorting_preference"
(
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER  NOT NULL,
    sort_id    TEXT     NOT NULL,
    sorting    TEXT     NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_user_sorting_preference UNIQUE (user_id, sort_id)
);
CREATE INDEX IF NOT EXISTS idx_user_sorting_preference_user_id ON user_sorting_preference (user_id);


ALTER TABLE "audio_file"
    ADD COLUMN is_physical_file_deleted INTEGER NOT NULL DEFAULT 0; -- 物理音频文件是否已删除：0=否，1=是
ALTER TABLE "track"
    ADD COLUMN is_audio_file_deleted INTEGER NOT NULL DEFAULT 0; -- 关联的物理音频文件是否已删除：0=否，1=是
ALTER TABLE "track"
    ADD COLUMN is_admin_deleted INTEGER NOT NULL DEFAULT 0; -- 是否被管理员从库中移除：0=否，1=是


