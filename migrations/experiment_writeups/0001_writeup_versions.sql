CREATE TABLE writeup_bodies (
    source_id TEXT NOT NULL,
    sha256 TEXT NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    content TEXT NOT NULL,
    PRIMARY KEY (source_id, sha256)
);

CREATE TABLE writeup_versions (
    source_id TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version >= 2),
    sha256 TEXT NOT NULL,
    author TEXT NOT NULL CHECK (char_length(author) BETWEEN 1 AND 100),
    note TEXT NOT NULL CHECK (char_length(note) <= 300),
    saved_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (source_id, version),
    FOREIGN KEY (source_id, sha256) REFERENCES writeup_bodies (source_id, sha256)
);
