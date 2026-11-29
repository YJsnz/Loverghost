CREATE TABLE cognitive_decisions_new (
    id TEXT PRIMARY KEY,
    thought_id TEXT REFERENCES thought_pool(id) ON DELETE CASCADE,
    learning_task_id TEXT REFERENCES learning_tasks(id) ON DELETE CASCADE,
    intention_id TEXT REFERENCES intentions(id) ON DELETE CASCADE,
    action TEXT NOT NULL CHECK(action IN (
        'associate','reflect','research','share','intention_reminder',
        'world_followup','learning_practice','wait'
    )),
    reason_code TEXT NOT NULL,
    created_at TEXT NOT NULL,
    CHECK(
        action!='learning_practice'
        OR (learning_task_id IS NOT NULL AND thought_id IS NULL AND intention_id IS NULL)
    ),
    CHECK(action!='world_followup' OR intention_id IS NOT NULL),
    CHECK(
        action NOT IN ('world_followup','intention_reminder')
        OR (thought_id IS NULL AND learning_task_id IS NULL)
    ),
    CHECK(
        action NOT IN ('associate','reflect','research','share','wait')
        OR (learning_task_id IS NULL AND intention_id IS NULL)
    )
);

INSERT INTO cognitive_decisions_new(
    id,thought_id,learning_task_id,action,reason_code,created_at
)
SELECT id,thought_id,learning_task_id,action,reason_code,created_at FROM cognitive_decisions;

DROP TABLE cognitive_decisions;
ALTER TABLE cognitive_decisions_new RENAME TO cognitive_decisions;
