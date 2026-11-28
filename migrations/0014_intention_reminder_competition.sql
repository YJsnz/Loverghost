CREATE TABLE cognitive_decisions_new (
 id TEXT PRIMARY KEY,
 thought_id TEXT REFERENCES thought_pool(id) ON DELETE CASCADE,
 action TEXT NOT NULL CHECK(action IN ('associate','reflect','research','share','intention_reminder','wait')),
 reason_code TEXT NOT NULL,
 created_at TEXT NOT NULL
);

INSERT INTO cognitive_decisions_new(id,thought_id,action,reason_code,created_at)
SELECT id,thought_id,action,reason_code,created_at FROM cognitive_decisions;

DROP TABLE cognitive_decisions;
ALTER TABLE cognitive_decisions_new RENAME TO cognitive_decisions;
