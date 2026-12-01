from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.chat.store import enqueue_message
from app.emotion.continuity import ToneUpdate, get_affective_state, record_tone_update
from app.emotion.continuity import record_source_tone_update
from app.storage.db import migrate, open_database


NOW = datetime(2026, 11, 29, 10, tzinfo=timezone.utc)


def _event(connection):
    return enqueue_message(
        connection,
        conversation_id="synthetic",
        text="合成对话，不含私人内容",
        idempotency_key="affect-trial",
        now=NOW,
    )


def test_tone_state_is_bounded_persistent_and_idempotent(tmp_path):
    database = tmp_path / "affect.db"
    connection = open_database(database)
    migrate(connection)
    event = _event(connection)

    connection.execute("BEGIN IMMEDIATE")
    assert record_tone_update(
        connection,
        event_id=event.event_id,
        update=ToneUpdate(tone="warm"),
        now=NOW,
    )
    connection.commit()
    first = get_affective_state(connection, now=NOW)
    assert first.last_tone == "warm"
    assert first.revision == 2
    connection.close()

    connection = open_database(database)
    restored = get_affective_state(connection, now=NOW)
    assert restored == first
    connection.execute("BEGIN IMMEDIATE")
    assert not record_tone_update(
        connection,
        event_id=event.event_id,
        update=ToneUpdate(tone="boundary"),
        now=NOW + timedelta(minutes=1),
    )
    connection.commit()
    assert get_affective_state(connection, now=NOW + timedelta(minutes=1)).revision == 2
    assert get_affective_state(connection, now=NOW + timedelta(minutes=1)).last_tone == "warm"
    connection.close()


def test_tone_and_pulse_decay_to_baseline_at_different_rates(tmp_path):
    connection = open_database(tmp_path / "decay.db")
    migrate(connection)
    event = _event(connection)
    connection.execute("BEGIN IMMEDIATE")
    record_tone_update(
        connection,
        event_id=event.event_id,
        update=ToneUpdate(tone="playful"),
        now=NOW,
    )
    connection.commit()

    before = get_affective_state(connection, now=NOW)
    after = get_affective_state(connection, now=NOW + timedelta(hours=12))
    assert abs(after.pleasure) < abs(before.pleasure)
    assert abs(after.pulse_arousal) < abs(before.pulse_arousal)
    assert -1 <= after.pleasure <= 1
    assert 0 <= after.arousal <= 1
    assert 0 <= after.dominance <= 1
    connection.close()


def test_explicit_non_chat_sources_update_style_once(tmp_path):
    connection = open_database(tmp_path / "affective-sources.db")
    migrate(connection)
    connection.execute("BEGIN IMMEDIATE")
    assert record_source_tone_update(
        connection, source_key="feedback:synthetic-feedback",
        update=ToneUpdate(tone="boundary"), now=NOW,
    )
    connection.commit()
    state = get_affective_state(connection, now=NOW)
    assert state.last_tone == "boundary"
    assert state.last_source_key == "feedback:synthetic-feedback"
    assert state.last_event_id is None
    connection.execute("BEGIN IMMEDIATE")
    assert not record_source_tone_update(
        connection, source_key="feedback:synthetic-feedback",
        update=ToneUpdate(tone="warm"), now=NOW + timedelta(minutes=1),
    )
    connection.commit()
    assert get_affective_state(connection, now=NOW) == state
    connection.close()


def test_v23_affective_state_migration_backfills_chat_source(tmp_path):
    connection = open_database(tmp_path / "affective-v23.db")
    migrate(connection, target_version=23)
    event = _event(connection)
    connection.execute(
        "INSERT INTO affective_state(id,pleasure,arousal,dominance,pulse_pleasure,pulse_arousal,"
        "pulse_dominance,last_tone,last_event_id,revision,updated_at) "
        "VALUES (1,0.2,0.3,0.5,0.1,0.0,0.0,'warm',?,2,?)",
        (event.event_id, NOW.isoformat()),
    )
    migrate(connection, target_version=24)
    assert get_affective_state(connection, now=NOW).last_source_key == f"chat:{event.event_id}"
    connection.close()


def test_tone_schema_rejects_untrusted_extra_fields():
    with pytest.raises(ValidationError):
        ToneUpdate.model_validate({"tone": "warm", "hidden_reasoning": "not accepted"})

    with pytest.raises(ValidationError):
        ToneUpdate.model_validate({"tone": "angry"})
