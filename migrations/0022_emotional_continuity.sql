CREATE TABLE affective_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    pleasure REAL NOT NULL CHECK (pleasure BETWEEN -1 AND 1),
    arousal REAL NOT NULL CHECK (arousal BETWEEN 0 AND 1),
    dominance REAL NOT NULL CHECK (dominance BETWEEN 0 AND 1),
    pulse_pleasure REAL NOT NULL CHECK (pulse_pleasure BETWEEN -0.45 AND 0.45),
    pulse_arousal REAL NOT NULL CHECK (pulse_arousal BETWEEN -0.45 AND 0.45),
    pulse_dominance REAL NOT NULL CHECK (pulse_dominance BETWEEN -0.45 AND 0.45),
    last_tone TEXT NOT NULL CHECK (last_tone IN ('neutral','warm','calm','serious','playful','boundary')),
    last_event_id TEXT REFERENCES events(id) ON DELETE SET NULL,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    updated_at TEXT NOT NULL
);

CREATE TABLE affective_events (
    event_id TEXT PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL
);
