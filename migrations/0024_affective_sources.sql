ALTER TABLE affective_state ADD COLUMN last_source_key TEXT;

CREATE TABLE affective_sources (
    source_key TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);

UPDATE affective_state
SET last_source_key = 'chat:' || last_event_id
WHERE last_event_id IS NOT NULL;
