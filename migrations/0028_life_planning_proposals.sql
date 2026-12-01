CREATE TABLE life_planning_proposals (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    source_event_id TEXT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    evidence_event_ids_json TEXT NOT NULL CHECK(json_valid(evidence_event_ids_json)),
    candidate_json TEXT NOT NULL CHECK(json_valid(candidate_json)),
    status TEXT NOT NULL CHECK(status IN ('pending','confirmed','cancelled','expired','replaced')),
    expires_at TEXT NOT NULL,
    resolved_by_event_id TEXT REFERENCES events(id) ON DELETE SET NULL,
    resolution_reply TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(source_event_id)
);

CREATE UNIQUE INDEX life_planning_one_pending_per_conversation_idx
    ON life_planning_proposals(conversation_id) WHERE status='pending';
CREATE INDEX life_planning_proposals_expiry_idx
    ON life_planning_proposals(status,expires_at);

CREATE TABLE planned_life_items (
    id TEXT PRIMARY KEY,
    proposal_id TEXT NOT NULL UNIQUE REFERENCES life_planning_proposals(id) ON DELETE CASCADE,
    conversation_id TEXT NOT NULL,
    title TEXT NOT NULL,
    entry_type TEXT NOT NULL CHECK(entry_type IN ('appointment','task')),
    starts_at TEXT,
    due_at TEXT,
    timezone_name TEXT NOT NULL,
    location TEXT,
    duration_minutes INTEGER CHECK(duration_minutes IS NULL OR duration_minutes BETWEEN 1 AND 1440),
    reminder_before_minutes INTEGER CHECK(reminder_before_minutes IS NULL OR reminder_before_minutes BETWEEN 0 AND 10080),
    evidence_event_ids_json TEXT NOT NULL CHECK(json_valid(evidence_event_ids_json)),
    status TEXT NOT NULL CHECK(status IN ('confirmed','cancelled','done')),
    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK(starts_at IS NOT NULL OR due_at IS NOT NULL OR entry_type='task')
);

CREATE INDEX planned_life_items_conversation_idx
    ON planned_life_items(conversation_id,status,starts_at,due_at);
