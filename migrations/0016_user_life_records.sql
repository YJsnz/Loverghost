CREATE TABLE life_records (
    id TEXT PRIMARY KEY,
    entry_date TEXT NOT NULL CHECK(length(entry_date)=10),
    timezone TEXT NOT NULL CHECK(length(timezone) BETWEEN 1 AND 80),
    title TEXT NOT NULL DEFAULT '' CHECK(length(title)<=120),
    content TEXT NOT NULL CHECK(length(trim(content)) BETWEEN 1 AND 2000),
    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>=1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX life_records_by_date ON life_records(entry_date DESC,created_at DESC,id);

-- Store only a request digest and source ID so repeated writes are idempotent
-- without copying private diary text into a second table.
CREATE TABLE life_record_requests (
    idempotency_key_hash BLOB PRIMARY KEY CHECK(length(idempotency_key_hash)=32),
    request_hash TEXT NOT NULL CHECK(length(request_hash)=64),
    operation TEXT NOT NULL CHECK(operation IN ('create','update','delete','redacted')),
    record_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX life_record_requests_record ON life_record_requests(record_id,created_at);
