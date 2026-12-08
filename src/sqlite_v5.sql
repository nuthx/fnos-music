ALTER TABLE "lyric"
    ADD COLUMN path TEXT;

CREATE INDEX IF NOT EXISTS idx_lyric_path ON lyric (path);
