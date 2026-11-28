ALTER TABLE world_events ADD COLUMN superseded_by TEXT REFERENCES world_events(id);
CREATE INDEX world_events_schedule ON world_events(status,start_at,end_at);

CREATE TABLE world_event_requests(
    idempotency_key_hash BLOB PRIMARY KEY CHECK(length(idempotency_key_hash)=32),
    request_hash TEXT NOT NULL,
    event_id TEXT NOT NULL REFERENCES world_events(id),
    created_at TEXT NOT NULL
);
