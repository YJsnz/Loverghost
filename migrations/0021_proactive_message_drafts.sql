CREATE TABLE proactive_message_drafts (
    outbox_id TEXT PRIMARY KEY REFERENCES outbox(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK(status IN ('queued','generating','generated','failed','unknown','cancelled')),
    model_call_id TEXT,
    error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX proactive_message_drafts_status_idx
    ON proactive_message_drafts(status, updated_at);
