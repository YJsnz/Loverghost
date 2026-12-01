CREATE TABLE skill_practice_attempts(
    id TEXT PRIMARY KEY,
    skill_id TEXT NOT NULL,
    skill_version INTEGER NOT NULL,
    idempotency_key_hash BLOB NOT NULL UNIQUE CHECK(length(idempotency_key_hash)=32),
    request_hash TEXT NOT NULL CHECK(length(request_hash)=64),
    input_chars INTEGER NOT NULL CHECK(input_chars BETWEEN 0 AND 12000),
    output_chars INTEGER NOT NULL CHECK(output_chars BETWEEN 0 AND 3000),
    passed INTEGER NOT NULL CHECK(passed IN (0,1)),
    created_at TEXT NOT NULL,
    FOREIGN KEY(skill_id,skill_version) REFERENCES skills(id,version) ON DELETE CASCADE
);
CREATE INDEX skill_practice_recent ON skill_practice_attempts(skill_id,skill_version,created_at DESC,id);
