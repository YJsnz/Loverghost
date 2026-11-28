from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from app.auth.passwords import hash_password


class AdminAlreadyExists(RuntimeError):
    pass


def initialize_admin(connection: sqlite3.Connection, password: str) -> None:
    salt, digest = hash_password(password)
    now = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    try:
        connection.execute("BEGIN IMMEDIATE")
        if connection.execute(
            "SELECT 1 FROM admin_accounts WHERE id = 'admin'"
        ).fetchone():
            raise AdminAlreadyExists("administrator is already initialized")
        connection.execute(
            "INSERT INTO admin_accounts(id, password_salt, password_hash, created_at, updated_at) "
            "VALUES ('admin', ?, ?, ?, ?)",
            (salt, digest, now, now),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
