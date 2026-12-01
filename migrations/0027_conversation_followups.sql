CREATE TABLE conversation_followups (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    source_message_id TEXT NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    stage INTEGER NOT NULL CHECK(stage IN (1,2)),
    due_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN (
        'scheduled','queued','sending','sent','failed','unknown','cancelled','expired'
    )),
    outbox_id TEXT UNIQUE REFERENCES outbox(id) ON DELETE SET NULL,
    cancel_reason TEXT,
    sent_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(source_message_id,stage),
    CHECK(expires_at>due_at)
);

CREATE INDEX conversation_followups_due_idx
    ON conversation_followups(status,due_at,expires_at);
CREATE INDEX conversation_followups_conversation_idx
    ON conversation_followups(conversation_id,status,updated_at);
