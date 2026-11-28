CREATE TABLE cognitive_research (
 id TEXT PRIMARY KEY,
 idempotency_key_hash BLOB UNIQUE, request_hash TEXT NOT NULL,
 thought_id TEXT NOT NULL REFERENCES thought_pool(id) ON DELETE CASCADE,
 question TEXT NOT NULL,
 urls_json TEXT NOT NULL CHECK(json_valid(urls_json)),
 depth INTEGER NOT NULL DEFAULT 0 CHECK(depth BETWEEN 0 AND 2),
 status TEXT NOT NULL CHECK(status IN ('queued','reading','thinking','completed','blocked','unknown','cancelled')),
 source_id TEXT REFERENCES public_sources(id) ON DELETE CASCADE,
 result_json TEXT CHECK(result_json IS NULL OR json_valid(result_json)),
 error_code TEXT, intention_id TEXT REFERENCES intentions(id), model_call_id TEXT,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX research_queue ON cognitive_research(status,created_at);
CREATE TRIGGER research_withdraw BEFORE DELETE ON cognitive_research BEGIN
 UPDATE messages SET content='[来源已删除]',deleted_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id IN
 (SELECT o.message_id FROM outbox o JOIN actions a ON a.id=o.action_id WHERE a.intention_id=OLD.intention_id);
 UPDATE outbox SET payload_json='{"redacted":true}',status=CASE WHEN status='pending' THEN 'cancelled' WHEN status='sending' THEN 'unknown' ELSE status END
 WHERE action_id IN (SELECT id FROM actions WHERE intention_id=OLD.intention_id);
 UPDATE intentions SET status='cancelled',next_run_at=NULL,revision=revision+1 WHERE id=OLD.intention_id;
END;
CREATE TABLE cognitive_feedback_cursor (feedback_id TEXT PRIMARY KEY REFERENCES feedback(id) ON DELETE CASCADE);
CREATE TABLE cognitive_policy (
 context TEXT NOT NULL, action TEXT NOT NULL, positive REAL NOT NULL DEFAULT 1,
 negative REAL NOT NULL DEFAULT 1, samples INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(context,action)
);
