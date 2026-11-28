CREATE TABLE intention_requests(
    idempotency_key_hash BLOB PRIMARY KEY CHECK(length(idempotency_key_hash)=32),
    request_hash TEXT NOT NULL,
    result_json TEXT NOT NULL CHECK(json_valid(result_json)),
    created_at TEXT NOT NULL
);

CREATE TABLE feedback_requests(
    idempotency_key_hash BLOB PRIMARY KEY CHECK(length(idempotency_key_hash)=32),
    request_hash TEXT NOT NULL,
    feedback_id TEXT NOT NULL REFERENCES feedback(id),
    created_at TEXT NOT NULL
);

CREATE TABLE autonomy_category_blocks(
    category TEXT PRIMARY KEY,
    source_feedback_id TEXT NOT NULL REFERENCES feedback(id),
    blocked_at TEXT NOT NULL
);

CREATE TABLE autonomy_feedback_stats(
    category TEXT NOT NULL,
    time_segment TEXT NOT NULL CHECK(time_segment IN ('night','morning','afternoon','evening')),
    alpha REAL NOT NULL DEFAULT 1 CHECK(alpha>=1),
    beta REAL NOT NULL DEFAULT 1 CHECK(beta>=1),
    sample_count INTEGER NOT NULL DEFAULT 0 CHECK(sample_count>=0),
    updated_at TEXT NOT NULL,
    PRIMARY KEY(category,time_segment)
);
