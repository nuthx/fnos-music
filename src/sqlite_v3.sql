CREATE TABLE IF NOT EXISTS lyric_content
(
    guid       TEXT PRIMARY KEY NOT NULL,
    content    BLOB             NOT NULL,
    created_at DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS idx_lyric_content_created_at
    ON lyric_content (created_at);
