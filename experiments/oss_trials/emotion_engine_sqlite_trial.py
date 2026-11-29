from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path


PERSISTED_FIELDS = (
    "emotion",
    "affective_pulse",
    "personality_baseline",
    "last_interaction_iso",
    "session",
    "session_ledger",
    "processed_event_ids",
    "total_turns",
    "volatility_profile",
)


def persist(connection: sqlite3.Connection, state: dict, revision: int) -> None:
    compact = {key: state[key] for key in PERSISTED_FIELDS}
    connection.execute(
        "INSERT INTO trial_state(state_id, revision, state_json) VALUES (1, ?, ?) "
        "ON CONFLICT(state_id) DO UPDATE SET revision=excluded.revision, "
        "state_json=excluded.state_json",
        (revision, json.dumps(compact, separators=(",", ":"))),
    )


def restore(engine, connection) -> dict:
    row = connection.execute(
        "SELECT state_json FROM trial_state WHERE state_id=1"
    ).fetchone()
    state = engine.default_state("loverghost", "owner", state_id="trial-state")
    state.update(json.loads(row[0]))
    return engine.ensure_state_shape(state)


def run(engine_root: Path, database: Path) -> dict:
    scripts = engine_root.resolve() / "scripts"
    if not (scripts / "emotion_engine_utils.py").is_file():
        raise SystemExit("Emotion Engine scripts/emotion_engine_utils.py not found")
    sys.path.insert(0, str(scripts))
    import emotion_engine_utils as engine

    connection = sqlite3.connect(database)
    connection.execute(
        "CREATE TABLE trial_state (state_id INTEGER PRIMARY KEY, revision INTEGER NOT NULL, "
        "state_json TEXT NOT NULL)"
    )
    state = engine.default_state("loverghost", "owner", state_id="trial-state")
    state, started = engine.session_start(
        state,
        "synthetic-session",
        "synthetic-session-start",
        character_id="loverghost",
        relationship_id="owner",
        occurred_at=datetime.now(timezone.utc).isoformat(),
    )
    assert started["status"] == "started"
    state, recorded = engine.record_turn(
        state,
        0.35,
        0.55,
        0.62,
        appraisal="collaboration",
        situation="synthetic test event",
        session_id="synthetic-session",
        event_id="synthetic-turn-1",
        host_approved=True,
        character_id="loverghost",
        relationship_id="owner",
    )
    assert recorded["status"] == "recorded"
    connection.execute("BEGIN IMMEDIATE")
    persist(connection, state, 1)
    connection.commit()
    connection.close()

    # Simulate process restart: reload only compact affect state, not transcript/log/trust.
    connection = sqlite3.connect(database)
    state = restore(engine, connection)
    before = dict(state["emotion"])
    state, duplicate = engine.record_turn(
        state,
        0.35,
        0.55,
        0.62,
        appraisal="collaboration",
        session_id="synthetic-session",
        event_id="synthetic-turn-1",
        host_approved=True,
        character_id="loverghost",
        relationship_id="owner",
    )
    assert duplicate["status"] == "duplicate_event"
    assert state["emotion"] == before

    state["last_interaction_iso"] = (
        datetime.now(timezone.utc) - timedelta(hours=12)
    ).isoformat()
    state = engine.compute_mood_time_decay(state)
    after = dict(state["emotion"])
    assert all(-1.0 <= value <= 1.0 for value in after.values())
    assert abs(after["pleasure"] - state["personality_baseline"]["pleasure"]) < abs(
        before["pleasure"] - state["personality_baseline"]["pleasure"]
    )
    connection.execute("BEGIN IMMEDIATE")
    persist(connection, state, 2)
    connection.commit()
    restored = restore(engine, connection)
    assert restored["emotion"] == after
    assert "trust" not in json.loads(
        connection.execute("SELECT state_json FROM trial_state WHERE state_id=1").fetchone()[0]
    )
    connection.close()
    return {
        "result": "PASS",
        "database": str(database),
        "restart_state_equal": restored["emotion"] == after,
        "duplicate_event": duplicate["status"],
        "decay_toward_baseline": True,
        "private_transcript_persisted": False,
        "trust_state_persisted": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine-root", type=Path, required=True)
    parser.add_argument("--database", type=Path)
    args = parser.parse_args()
    if args.database:
        database = args.database
    else:
        handle, name = tempfile.mkstemp(prefix="loverghost-emotion-trial-", suffix=".sqlite")
        os.close(handle)
        Path(name).unlink(missing_ok=True)
        database = Path(name)
    database.parent.mkdir(parents=True, exist_ok=True)
    print(json.dumps(run(args.engine_root, database), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
