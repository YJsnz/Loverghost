from __future__ import annotations

from app import cli
from app.storage.db import migrate, open_database


class _InteractiveStdin:
    def isatty(self) -> bool:
        return True


def test_backup_restore_and_quarantine_ack_are_interactive_and_local(tmp_path, monkeypatch, capsys) -> None:
    database = tmp_path / "source.db"
    connection = open_database(database)
    try:
        migrate(connection)
    finally:
        connection.close()
    backup = tmp_path / "backup.lgb"
    restored = tmp_path / "restored.db"
    prompts = iter(("本地测试备份口令-123456", "本地测试备份口令-123456"))
    monkeypatch.setattr(cli.sys, "stdin", _InteractiveStdin())
    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: next(prompts))

    assert cli.main(["backup", "--db", str(database), "--output", str(backup)]) == 0
    assert backup.is_file()
    assert "passphrase" not in capsys.readouterr().out

    monkeypatch.setattr(cli.getpass, "getpass", lambda _prompt: "本地测试备份口令-123456")
    assert cli.main(["restore", "--backup", str(backup), "--target", str(restored)]) == 0
    assert "restored_quarantined" in capsys.readouterr().out
    connection = open_database(restored)
    try:
        assert connection.execute(
            "SELECT restore_quarantined FROM runtime_controls WHERE id=1"
        ).fetchone()[0] == 1
    finally:
        connection.close()

    monkeypatch.setattr(cli, "input", lambda _prompt: "我已检查恢复数据并确认解除隔离", raising=False)
    assert cli.main(["restore-ack", "--db", str(restored)]) == 0
    assert "restart_required" in capsys.readouterr().out
    connection = open_database(restored)
    try:
        assert connection.execute(
            "SELECT restore_quarantined FROM runtime_controls WHERE id=1"
        ).fetchone()[0] == 0
        assert connection.execute(
            "SELECT COUNT(*) FROM audit_log WHERE operation='restore.quarantine_cleared'"
        ).fetchone()[0] == 1
    finally:
        connection.close()


def test_backup_cli_requires_interactive_terminal(tmp_path, monkeypatch, capsys) -> None:
    database = tmp_path / "source.db"
    connection = open_database(database)
    try:
        migrate(connection)
    finally:
        connection.close()
    monkeypatch.setattr(cli.sys, "stdin", type("Pipe", (), {"isatty": lambda self: False})())
    assert cli.main(["backup", "--db", str(database), "--output", str(tmp_path / "backup.lgb")]) == 2
    assert capsys.readouterr().err.strip() == "interactive_terminal_required"
    assert not (tmp_path / "backup.lgb").exists()
