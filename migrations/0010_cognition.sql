CREATE TABLE thought_pool (
 id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('question','reflection','exploration')),
 status TEXT NOT NULL CHECK(status IN ('open','prepared','paused','cancelled')),
 source_memory_id TEXT REFERENCES memories(id) ON DELETE CASCADE,
 source_world_id TEXT REFERENCES world_events(id) ON DELETE CASCADE,
 source_revision INTEGER NOT NULL,
 priority REAL NOT NULL CHECK(priority BETWEEN 0 AND 1),
 note TEXT NOT NULL, next_activation_at TEXT NOT NULL, expires_at TEXT NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
 CHECK((source_memory_id IS NOT NULL)+(source_world_id IS NOT NULL)=1)
);
CREATE INDEX thoughts_due ON thought_pool(status,next_activation_at);
CREATE TABLE cognitive_drives (
 id INTEGER PRIMARY KEY CHECK(id=1), curiosity REAL NOT NULL, social REAL NOT NULL,
 goal REAL NOT NULL, learning REAL NOT NULL, reflection REAL NOT NULL, energy REAL NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE TABLE thought_associations (
 thought_id TEXT NOT NULL REFERENCES thought_pool(id) ON DELETE CASCADE,
 memory_id TEXT NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
 activation REAL NOT NULL CHECK(activation BETWEEN 0 AND 1),
 PRIMARY KEY(thought_id,memory_id)
);
CREATE TABLE cognitive_decisions (
 id TEXT PRIMARY KEY, thought_id TEXT REFERENCES thought_pool(id) ON DELETE CASCADE,
 action TEXT NOT NULL CHECK(action IN ('associate','reflect','wait')),
 reason_code TEXT NOT NULL, created_at TEXT NOT NULL
);
