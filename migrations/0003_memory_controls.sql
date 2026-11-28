CREATE TABLE memory_suppressions(
    source_event_id TEXT NOT NULL,
    predicate_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(source_event_id, predicate_hash)
);

CREATE TABLE deletion_previews(
    token_hash BLOB PRIMARY KEY CHECK(length(token_hash)=32),
    scope_hash TEXT NOT NULL,
    scope_json TEXT NOT NULL CHECK(json_valid(scope_json)),
    expires_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'available'
        CHECK(status IN ('available','consumed','expired')),
    created_at TEXT NOT NULL,
    consumed_at TEXT
);
CREATE INDEX deletion_previews_expiry ON deletion_previews(status,expires_at);
