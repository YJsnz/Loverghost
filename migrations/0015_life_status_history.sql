CREATE TABLE life_status_history (
    id TEXT PRIMARY KEY,
    subject_type TEXT NOT NULL CHECK(subject_type IN ('world_event','intention')),
    subject_id TEXT NOT NULL,
    previous_status TEXT,
    status TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK(revision >= 1),
    record_kind TEXT NOT NULL CHECK(record_kind IN ('baseline','created','changed')),
    recorded_at TEXT NOT NULL,
    CHECK (
        (subject_type='world_event' AND status IN ('planned','ongoing','completed','cancelled','unknown'))
        OR (subject_type='intention' AND status IN ('proposed','ready','running','waiting','blocked',
            'succeeded','failed','paused','cancelled','expired'))
    ),
    CHECK (
        previous_status IS NULL
        OR (subject_type='world_event' AND previous_status IN ('planned','ongoing','completed','cancelled','unknown'))
        OR (subject_type='intention' AND previous_status IN ('proposed','ready','running','waiting','blocked',
            'succeeded','failed','paused','cancelled','expired'))
    ),
    CHECK (
        (previous_status IS NULL AND record_kind IN ('baseline','created'))
        OR (previous_status IS NOT NULL AND record_kind='changed')
    )
);

CREATE INDEX life_status_history_period
ON life_status_history(recorded_at,subject_type,subject_id);

-- Existing rows can only be truthfully described as the state first observed
-- when this migration ran; their prior history is unknown.
INSERT INTO life_status_history(
    id,subject_type,subject_id,previous_status,status,revision,record_kind,recorded_at
)
SELECT lower(hex(randomblob(16))),'world_event',id,NULL,status,revision,'baseline',
       strftime('%Y-%m-%dT%H:%M:%f000+00:00','now')
FROM world_events;

INSERT INTO life_status_history(
    id,subject_type,subject_id,previous_status,status,revision,record_kind,recorded_at
)
SELECT lower(hex(randomblob(16))),'intention',id,NULL,status,revision,'baseline',
       strftime('%Y-%m-%dT%H:%M:%f000+00:00','now')
FROM intentions;

CREATE TRIGGER life_status_world_event_insert
AFTER INSERT ON world_events
BEGIN
    INSERT INTO life_status_history(
        id,subject_type,subject_id,previous_status,status,revision,record_kind,recorded_at
    ) VALUES (
        lower(hex(randomblob(16))),'world_event',NEW.id,NULL,NEW.status,
        NEW.revision,'created',NEW.updated_at
    );
END;

CREATE TRIGGER life_status_world_event_update
AFTER UPDATE OF status ON world_events
WHEN OLD.status != NEW.status
BEGIN
    INSERT INTO life_status_history(
        id,subject_type,subject_id,previous_status,status,revision,record_kind,recorded_at
    ) VALUES (
        lower(hex(randomblob(16))),'world_event',NEW.id,OLD.status,NEW.status,
        NEW.revision,'changed',NEW.updated_at
    );
END;

CREATE TRIGGER life_status_intention_insert
AFTER INSERT ON intentions
BEGIN
    INSERT INTO life_status_history(
        id,subject_type,subject_id,previous_status,status,revision,record_kind,recorded_at
    ) VALUES (
        lower(hex(randomblob(16))),'intention',NEW.id,NULL,NEW.status,
        NEW.revision,'created',NEW.created_at
    );
END;

CREATE TRIGGER life_status_intention_update
AFTER UPDATE OF status ON intentions
WHEN OLD.status != NEW.status
BEGIN
    INSERT INTO life_status_history(
        id,subject_type,subject_id,previous_status,status,revision,record_kind,recorded_at
    ) VALUES (
        lower(hex(randomblob(16))),'intention',NEW.id,OLD.status,NEW.status,
        NEW.revision,'changed',NEW.updated_at
    );
END;
