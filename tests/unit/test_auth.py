from __future__ import annotations

import sqlite3
from types import SimpleNamespace

import pytest

from app.auth.admin import AdminAlreadyExists, initialize_admin
from app.auth.passwords import hash_password, verify_password
from app.cli import main
from app.storage.db import migrate, open_database


def test_password_digest_is_salted_and_verified() -> None:
    password = "合成测试密码-安全长度abc"
    salt, digest = hash_password(password)
    second_salt, second_digest = hash_password(password)

    assert len(salt) == 16
    assert len(digest) == 32
    assert salt != second_salt
    assert digest != second_digest
    assert verify_password(password, salt, digest) is True
    assert verify_password("其他合成密码-安全长度", salt, digest) is False
    assert verify_password(password, b"short", digest) is False


@pytest.mark.parametrize("password", ["短密码", "x" * 1025])
def test_password_policy_rejects_weak_or_oversized_values(password: str) -> None:
    with pytest.raises(ValueError):
        hash_password(password)


def test_initialize_admin_persists_only_salted_digest(tmp_path) -> None:
    connection = open_database(tmp_path / "lifeagent.db")
    try:
        migrate(connection)
        password = "合成测试密码-安全长度abc"
        initialize_admin(connection, password)
        row = connection.execute(
            "SELECT password_salt, password_hash FROM admin_accounts WHERE id='admin'"
        ).fetchone()

        assert row is not None
        assert verify_password(password, row["password_salt"], row["password_hash"])
        assert password.encode("utf-8") not in row["password_salt"]
        assert password.encode("utf-8") not in row["password_hash"]
        with pytest.raises(AdminAlreadyExists):
            initialize_admin(connection, "另一条合成密码-不可覆盖")
        assert connection.execute(
            "SELECT COUNT(*) FROM admin_accounts"
        ).fetchone()[0] == 1
    finally:
        connection.close()


def test_init_admin_cli_uses_hidden_confirmed_input(tmp_path, monkeypatch, capsys) -> None:
    database = tmp_path / "lifeagent.db"
    connection = open_database(database)
    migrate(connection)
    connection.close()
    prompts = iter(["合成测试密码-安全长度abc", "合成测试密码-安全长度abc"])
    monkeypatch.setattr("app.cli.sys.stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("app.cli.getpass.getpass", lambda _prompt: next(prompts))

    assert main(["init-admin", "--db", str(database)]) == 0
    assert capsys.readouterr().out.strip() == "administrator_initialized"

    connection = sqlite3.connect(database)
    try:
        assert connection.execute(
            "SELECT COUNT(*) FROM admin_accounts"
        ).fetchone()[0] == 1
    finally:
        connection.close()


def test_init_admin_cli_refuses_noninteractive_password_input(tmp_path, monkeypatch) -> None:
    database = tmp_path / "lifeagent.db"
    monkeypatch.setattr("app.cli.sys.stdin", SimpleNamespace(isatty=lambda: False))

    assert main(["init-admin", "--db", str(database)]) == 2
    assert not database.exists()
