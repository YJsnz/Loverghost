CREATE TABLE life_calendar_reminders (
    id TEXT PRIMARY KEY,
    planned_item_id TEXT NOT NULL REFERENCES planned_life_items(id) ON DELETE CASCADE,
    item_revision INTEGER NOT NULL CHECK(item_revision>=1),
    due_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('scheduled','queued','sent','failed','unknown','cancelled','expired')),
    outbox_id TEXT REFERENCES outbox(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(planned_item_id,item_revision),
    CHECK(expires_at>due_at)
);

CREATE INDEX life_calendar_reminders_due_idx
    ON life_calendar_reminders(status,due_at,expires_at);
