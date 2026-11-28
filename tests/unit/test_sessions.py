from datetime import datetime, timedelta, timezone

from app.auth.sessions import (
    find_active_session,
    csrf_matches,
    issue_session,
    revoke_session,
)
from app.storage.db import migrate, open_database


def test_session_persists_only_hashes_and_expires(tmp_path) -> None:
    connection = open_database(tmp_path / "lifeagent.db")
    try:
        migrate(connection)
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        session_token, csrf_token = issue_session(connection, now)

        stored = connection.execute(
            "SELECT token_hash, csrf_hash FROM auth_sessions"
        ).fetchone()
        assert session_token.encode() not in stored["token_hash"]
        assert csrf_token.encode() not in stored["csrf_hash"]
        active = find_active_session(connection, session_token, now)
        assert active is not None
        assert csrf_matches(active, csrf_token, csrf_token)
        assert not csrf_matches(active, csrf_token, "wrong-csrf-token")
        assert find_active_session(
            connection,
            session_token,
            now + timedelta(seconds=12 * 60 * 60),
        ) is None
    finally:
        connection.close()


def test_session_revocation_is_durable_and_idempotent(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    connection = open_database(database)
    try:
        migrate(connection)
        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        session_token, _ = issue_session(connection, now)
        assert revoke_session(connection, session_token, now) is True
        assert revoke_session(connection, session_token, now) is False
    finally:
        connection.close()

    reopened = open_database(database)
    try:
        assert find_active_session(
            reopened,
            session_token,
            now + timedelta(seconds=1),
        ) is None
    finally:
        reopened.close()
