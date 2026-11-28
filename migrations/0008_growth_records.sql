ALTER TABLE learning_tasks ADD COLUMN goal_value REAL NOT NULL DEFAULT 0 CHECK(goal_value BETWEEN 0 AND 1);
ALTER TABLE learning_tasks ADD COLUMN knowledge_gap REAL NOT NULL DEFAULT 0 CHECK(knowledge_gap BETWEEN 0 AND 1);
ALTER TABLE learning_tasks ADD COLUMN loss_previous REAL NOT NULL DEFAULT 0 CHECK(loss_previous BETWEEN 0 AND 1);
ALTER TABLE learning_tasks ADD COLUMN loss_recent REAL NOT NULL DEFAULT 0 CHECK(loss_recent BETWEEN 0 AND 1);
ALTER TABLE learning_tasks ADD COLUMN estimated_cost_micro INTEGER NOT NULL DEFAULT 0 CHECK(estimated_cost_micro>=0);
ALTER TABLE learning_tasks ADD COLUMN paused_reason TEXT;
ALTER TABLE learning_tasks ADD COLUMN selected_score REAL;
ALTER TABLE learning_tasks ADD COLUMN started_at TEXT;

CREATE TABLE public_sources(
    id TEXT PRIMARY KEY,
    source_url TEXT NOT NULL,
    title TEXT NOT NULL,
    excerpt TEXT NOT NULL,
    content_sha256 TEXT NOT NULL CHECK(length(content_sha256)=64),
    tool_run_id TEXT NOT NULL UNIQUE REFERENCES tool_runs(id),
    fetched_at TEXT NOT NULL
);
CREATE INDEX public_sources_fetched ON public_sources(fetched_at DESC,id);

CREATE TABLE growth_requests(
    idempotency_key_hash BLOB PRIMARY KEY CHECK(length(idempotency_key_hash)=32),
    request_hash TEXT NOT NULL,
    tool_run_id TEXT NOT NULL REFERENCES tool_runs(id),
    source_id TEXT REFERENCES public_sources(id) ON DELETE SET NULL,
    status TEXT NOT NULL CHECK(status IN ('pending','done','failed','unknown')),
    error_code TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE learning_task_attempts(
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES learning_tasks(id) ON DELETE CASCADE,
    attempt_no INTEGER NOT NULL CHECK(attempt_no BETWEEN 1 AND 3),
    tool_run_id TEXT NOT NULL REFERENCES tool_runs(id),
    outcome TEXT NOT NULL CHECK(outcome IN ('succeeded','failed')),
    created_at TEXT NOT NULL,
    UNIQUE(task_id,attempt_no),
    UNIQUE(task_id,tool_run_id)
);
CREATE INDEX learning_attempts_task ON learning_task_attempts(task_id,attempt_no);

CREATE TABLE growth_mutation_requests(
    idempotency_key_hash BLOB PRIMARY KEY CHECK(length(idempotency_key_hash)=32),
    operation TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    result_json TEXT NOT NULL CHECK(json_valid(result_json)),
    created_at TEXT NOT NULL
);
