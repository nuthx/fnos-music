-- 音乐库排除文件夹
CREATE TABLE IF NOT EXISTS "shared_library_excluded_folder"
(
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    shared_library_id INTEGER  NOT NULL, -- 关联到 shared_library 表的 id
    path              TEXT     NOT NULL, -- 规范化后的文件夹绝对路径
    created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uk_shared_library_excluded_folder_library_path UNIQUE (shared_library_id, path)
);
CREATE INDEX IF NOT EXISTS idx_shared_library_excluded_folder_library_path
    ON shared_library_excluded_folder (shared_library_id, path);
