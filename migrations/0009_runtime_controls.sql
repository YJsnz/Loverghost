CREATE TABLE runtime_controls(
    id INTEGER PRIMARY KEY CHECK(id=1),
    restore_quarantined INTEGER NOT NULL DEFAULT 0 CHECK(restore_quarantined IN (0,1)),
    restore_source TEXT,
    restored_at TEXT,
    quarantine_cleared_at TEXT,
    updated_at TEXT NOT NULL
);
INSERT INTO runtime_controls(id,restore_quarantined,updated_at)
VALUES (1,0,strftime('%Y-%m-%dT%H:%M:%f+00:00','now'));
