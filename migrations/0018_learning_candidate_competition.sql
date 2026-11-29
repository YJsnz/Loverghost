CREATE TABLE cognitive_decisions_new (
    id TEXT PRIMARY KEY,
    thought_id TEXT REFERENCES thought_pool(id) ON DELETE CASCADE,
    learning_task_id TEXT REFERENCES learning_tasks(id) ON DELETE CASCADE,
    action TEXT NOT NULL CHECK(action IN ('associate','reflect','research','share','intention_reminder','learning_practice','wait')),
    reason_code TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK(
        (action='learning_practice' AND learning_task_id IS NOT NULL AND thought_id IS NULL)
        OR (action!='learning_practice' AND learning_task_id IS NULL)
    )
);

INSERT INTO cognitive_decisions_new(id,thought_id,action,reason_code,created_at)
SELECT id,thought_id,action,reason_code,created_at FROM cognitive_decisions;

DROP TABLE cognitive_decisions;
ALTER TABLE cognitive_decisions_new RENAME TO cognitive_decisions;
