CREATE TABLE autonomy_worker_health(
    worker_name TEXT PRIMARY KEY CHECK(worker_name='autonomy'),
    state TEXT NOT NULL CHECK(state IN ('running','stopped','degraded')),
    started_at TEXT NOT NULL,
    tick_in_progress INTEGER NOT NULL DEFAULT 0 CHECK(tick_in_progress IN (0,1)),
    last_tick_started_at TEXT,
    last_tick_succeeded_at TEXT,
    last_error_code TEXT CHECK(last_error_code IS NULL OR last_error_code IN (
        'storage_error','timeout','local_io_error','invalid_data','upstream_error','unexpected_error'
    )),
    last_error_at TEXT,
    consecutive_failures INTEGER NOT NULL DEFAULT 0 CHECK(consecutive_failures>=0),
    start_count INTEGER NOT NULL DEFAULT 1 CHECK(start_count>=1),
    total_ticks INTEGER NOT NULL DEFAULT 0 CHECK(total_ticks>=0),
    updated_at TEXT NOT NULL
);
