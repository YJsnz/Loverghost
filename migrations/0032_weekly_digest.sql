CREATE TABLE weekly_digest_runs(
    id TEXT PRIMARY KEY,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('running','ready','blocked','failed','unknown','invalidated')),
    report_json TEXT CHECK(report_json IS NULL OR json_valid(report_json)),
    error_code TEXT,
    outbox_id TEXT REFERENCES outbox(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(period_start,period_end)
);
CREATE INDEX weekly_digest_runs_recent ON weekly_digest_runs(period_end DESC, updated_at DESC);
CREATE TABLE weekly_digest_run_sources(
    run_id TEXT NOT NULL REFERENCES weekly_digest_runs(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES public_sources(id) ON DELETE CASCADE,
    PRIMARY KEY(run_id,source_id)
);
