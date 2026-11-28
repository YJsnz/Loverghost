from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import struct
import tempfile
from uuid import uuid4
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from app.storage.db import SCHEMA_VERSION, migrate, open_database
from app.storage.deletion_journal import journal_path, read_journal, replay_deletions


MAGIC = b"LGAES001"
PAYLOAD_MAGIC = b"LGPAY001"
SALT_BYTES = 16
NONCE_BYTES = 12
TAG_BYTES = 16
CHUNK_BYTES = 1024 * 1024
MAX_BACKUP_BYTES = 2 * 1024 * 1024 * 1024
MAX_JOURNAL_BYTES = 64 * 1024 * 1024
MIN_PASSPHRASE_LENGTH = 12


class BackupError(ValueError):
    pass


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    if not isinstance(passphrase, str) or len(passphrase) < MIN_PASSPHRASE_LENGTH:
        raise BackupError("备份口令至少需要 12 个字符")
    return hashlib.scrypt(
        passphrase.encode("utf-8"), salt=salt, n=2**15, r=8, p=1, dklen=32,
        maxmem=128 * 1024 * 1024,
    )


def _temporary_path(parent: Path, prefix: str, suffix: str) -> Path:
    descriptor, name = tempfile.mkstemp(prefix=prefix, suffix=suffix, dir=parent)
    os.close(descriptor)
    return Path(name)


def _copy_exclusive(source_path: Path, destination_path: Path) -> None:
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    descriptor = os.open(destination_path, flags, 0o600)
    try:
        with os.fdopen(descriptor, "wb", closefd=False) as target, source_path.open("rb") as source:
            shutil.copyfileobj(source, target, length=CHUNK_BYTES)
            target.flush()
            os.fsync(descriptor)
    except Exception:
        destination_path.unlink(missing_ok=True)
        raise
    finally:
        os.close(descriptor)


def _assert_sqlite_integrity(connection: sqlite3.Connection) -> None:
    result = connection.execute("PRAGMA quick_check").fetchone()
    if result is None or result[0] != "ok":
        raise BackupError("数据库完整性检查失败")
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise BackupError("数据库外键检查失败")


def create_encrypted_backup(
    database_path: str | Path,
    destination: str | Path,
    *,
    passphrase: str,
) -> dict[str, Any]:
    source_path = Path(database_path).expanduser().resolve()
    target_path = Path(destination).expanduser().resolve()
    if str(database_path) == ":memory:" or not source_path.is_file():
        raise BackupError("源数据库不存在或不是本地文件数据库")
    if source_path == target_path:
        raise BackupError("备份文件不能覆盖源数据库")
    if target_path.exists():
        raise BackupError("备份目标已存在")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    salt = secrets.token_bytes(SALT_BYTES)
    nonce = secrets.token_bytes(NONCE_BYTES)
    key = _derive_key(passphrase, salt)
    temporary_parent = Path(tempfile.gettempdir())
    snapshot_path = _temporary_path(temporary_parent, ".lifeagent-snapshot-", ".sqlite3")
    encrypted_path = _temporary_path(temporary_parent, ".lifeagent-encrypted-", ".tmp")
    target_created = False
    try:
        source = sqlite3.connect(str(source_path), timeout=10)
        snapshot = sqlite3.connect(str(snapshot_path), timeout=10)
        try:
            source.backup(snapshot, pages=256, sleep=0.05)
            snapshot.commit()
            snapshot.execute("PRAGMA journal_mode=DELETE")
            _assert_sqlite_integrity(snapshot)
        finally:
            snapshot.close()
            source.close()
        records = read_journal(journal_path(source_path))
        journal_bytes = b"".join(
            json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            + b"\n"
            for record in records
        )
        if len(journal_bytes) > MAX_JOURNAL_BYTES:
            raise BackupError("备份删除日志超过大小上限")
        database_size = snapshot_path.stat().st_size
        payload_header = PAYLOAD_MAGIC + struct.pack(">QQ", database_size, len(journal_bytes))
        if (
            len(MAGIC) + SALT_BYTES + NONCE_BYTES + len(payload_header)
            + database_size + len(journal_bytes) + TAG_BYTES
            > MAX_BACKUP_BYTES
        ):
            raise BackupError("加密备份超过本机大小上限")
        encryptor = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
        with snapshot_path.open("rb") as database, encrypted_path.open("wb") as encrypted:
            encrypted.write(MAGIC + salt + nonce)
            encrypted.write(encryptor.update(payload_header))
            while chunk := database.read(CHUNK_BYTES):
                encrypted.write(encryptor.update(chunk))
            for offset in range(0, len(journal_bytes), CHUNK_BYTES):
                encrypted.write(encryptor.update(journal_bytes[offset : offset + CHUNK_BYTES]))
            encrypted.write(encryptor.finalize())
            encrypted.write(encryptor.tag)
            encrypted.flush()
            os.fsync(encrypted.fileno())
        if encrypted_path.stat().st_size > MAX_BACKUP_BYTES:
            raise BackupError("加密备份超过本机大小上限")
        _copy_exclusive(encrypted_path, target_path)
        target_created = True
        schema_connection = sqlite3.connect(f"file:{snapshot_path.as_posix()}?mode=ro", uri=True)
        try:
            schema_version = int(
                schema_connection.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
                or 0
            )
        finally:
            schema_connection.close()
        return {
            "status": "created",
            "bytes": target_path.stat().st_size,
            "schema_version": schema_version,
            "deletion_records": len(records),
        }
    except Exception:
        if target_created:
            target_path.unlink(missing_ok=True)
        raise
    finally:
        snapshot_path.unlink(missing_ok=True)
        Path(f"{snapshot_path}-wal").unlink(missing_ok=True)
        Path(f"{snapshot_path}-shm").unlink(missing_ok=True)
        encrypted_path.unlink(missing_ok=True)


def _merge_records(*record_groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for records in record_groups:
        for record in records:
            previous = merged.get(record["deletion_id"])
            if previous is not None and previous != record:
                raise BackupError("删除日志中存在冲突记录")
            merged[record["deletion_id"]] = record
    return [merged[key] for key in sorted(merged)]


def _decrypt_payload(source_path: Path, payload_path: Path, passphrase: str) -> None:
    total_size = source_path.stat().st_size
    header_size = len(MAGIC) + SALT_BYTES + NONCE_BYTES
    if total_size < header_size + TAG_BYTES or total_size > MAX_BACKUP_BYTES:
        raise BackupError("备份文件长度无效")
    with source_path.open("rb") as encrypted:
        if encrypted.read(len(MAGIC)) != MAGIC:
            raise BackupError("备份文件格式不受支持")
        salt = encrypted.read(SALT_BYTES)
        nonce = encrypted.read(NONCE_BYTES)
        ciphertext_size = total_size - header_size - TAG_BYTES
        encrypted.seek(total_size - TAG_BYTES)
        tag = encrypted.read(TAG_BYTES)
        encrypted.seek(header_size)
        decryptor = Cipher(
            algorithms.AES(_derive_key(passphrase, salt)), modes.GCM(nonce)
        ).decryptor()
        try:
            with payload_path.open("wb") as plain:
                remaining = ciphertext_size
                while remaining:
                    chunk = encrypted.read(min(CHUNK_BYTES, remaining))
                    if not chunk:
                        raise BackupError("备份文件被截断")
                    remaining -= len(chunk)
                    plain.write(decryptor.update(chunk))
                plain.write(decryptor.finalize_with_tag(tag))
                plain.flush()
                os.fsync(plain.fileno())
        except InvalidTag as exc:
            payload_path.unlink(missing_ok=True)
            raise BackupError("备份口令错误或文件已被篡改") from exc


def restore_encrypted_backup(
    backup_path: str | Path,
    destination: str | Path,
    *,
    passphrase: str,
    newer_deletion_journal: str | Path | None = None,
) -> dict[str, Any]:
    source_path = Path(backup_path).expanduser().resolve()
    target_path = Path(destination).expanduser().resolve()
    if not source_path.is_file():
        raise BackupError("备份文件不存在")
    if source_path == target_path:
        raise BackupError("恢复目标必须是独立路径")
    if target_path.exists() or journal_path(target_path).exists():
        raise BackupError("恢复目标或其删除日志已存在")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_parent = Path(tempfile.gettempdir())
    payload_path = _temporary_path(temporary_parent, ".lifeagent-decrypted-", ".bin")
    database_stage_path = _temporary_path(temporary_parent, ".lifeagent-restored-", ".sqlite3")
    journal_stage_path = _temporary_path(temporary_parent, ".lifeagent-journal-", ".jsonl")
    records: list[dict[str, Any]] = []
    try:
        _decrypt_payload(source_path, payload_path, passphrase)
        with payload_path.open("rb") as payload:
            manifest = payload.read(len(PAYLOAD_MAGIC) + 16)
            if len(manifest) != len(PAYLOAD_MAGIC) + 16 or not manifest.startswith(PAYLOAD_MAGIC):
                raise BackupError("备份容器内容无效")
            database_size, embedded_journal_size = struct.unpack(">QQ", manifest[len(PAYLOAD_MAGIC) :])
            payload_size = payload_path.stat().st_size
            if (
                database_size > MAX_BACKUP_BYTES
                or embedded_journal_size > MAX_JOURNAL_BYTES
                or payload_size != len(manifest) + database_size + embedded_journal_size
            ):
                raise BackupError("备份容器长度无效")
            with database_stage_path.open("wb") as database_target:
                remaining = database_size
                while remaining:
                    chunk = payload.read(min(CHUNK_BYTES, remaining))
                    if not chunk:
                        raise BackupError("备份数据库内容被截断")
                    remaining -= len(chunk)
                    database_target.write(chunk)
                database_target.flush()
                os.fsync(database_target.fileno())
            with journal_stage_path.open("wb") as journal_target:
                remaining = embedded_journal_size
                while remaining:
                    chunk = payload.read(min(CHUNK_BYTES, remaining))
                    if not chunk:
                        raise BackupError("备份删除日志被截断")
                    remaining -= len(chunk)
                    journal_target.write(chunk)
                journal_target.flush()
                os.fsync(journal_target.fileno())
        records = _merge_records(read_journal(journal_stage_path), read_journal(newer_deletion_journal))
        connection = open_database(database_stage_path)
        try:
            _assert_sqlite_integrity(connection)
            migrate(connection, target_version=SCHEMA_VERSION)
            _assert_sqlite_integrity(connection)
            migration_version = int(
                connection.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
            )
            if migration_version != SCHEMA_VERSION:
                raise BackupError("恢复后数据库版本不匹配")
            connection.execute("BEGIN IMMEDIATE")
            try:
                replay_deletions(connection, records)
                restored_at = "strftime('%Y-%m-%dT%H:%M:%f+00:00','now')"
                connection.execute("DELETE FROM auth_sessions")
                connection.execute(
                    "UPDATE approvals SET status='revoked',decided_at=" + restored_at + " "
                    "WHERE status IN ('pending','approved')"
                )
                connection.execute(
                    "UPDATE outbox SET status=CASE status WHEN 'pending' THEN 'cancelled' "
                    "WHEN 'sending' THEN 'unknown' ELSE status END,"
                    "payload_json=CASE WHEN status IN ('pending','sending') "
                    "THEN '{\"redacted\":true}' ELSE payload_json END,"
                    "lease_token=NULL,lease_until=NULL,next_run_at=NULL,updated_at=" + restored_at + " "
                    "WHERE status IN ('pending','sending')"
                )
                connection.execute(
                    "UPDATE runtime_controls SET restore_quarantined=1,"
                    "restore_source='encrypted_backup_restore',restored_at=" + restored_at + ","
                    "quarantine_cleared_at=NULL,updated_at=" + restored_at + " WHERE id=1"
                )
                connection.execute(
                    "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
                    "VALUES (?,'system','backup.restored','database',NULL,?,'success'," + restored_at + ")",
                    (str(uuid4()), str(uuid4())),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            _assert_sqlite_integrity(connection)
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            connection.close()
        with journal_stage_path.open("w", encoding="utf-8", newline="\n") as journal:
            for record in records:
                journal.write(
                    json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                    + "\n"
                )
            journal.flush()
            os.fsync(journal.fileno())
        if target_path.exists() or journal_path(target_path).exists():
            raise BackupError("恢复目标在操作期间被创建")
        sidecar_path = journal_path(target_path)
        _copy_exclusive(journal_stage_path, sidecar_path)
        try:
            _copy_exclusive(database_stage_path, target_path)
        except Exception:
            sidecar_path.unlink(missing_ok=True)
            raise
        return {
            "status": "restored_quarantined",
            "schema_version": SCHEMA_VERSION,
            "replayed_deletions": len(records),
            "database": str(target_path),
            "deletion_journal": str(journal_path(target_path)),
        }
    finally:
        payload_path.unlink(missing_ok=True)
        database_stage_path.unlink(missing_ok=True)
        Path(f"{database_stage_path}-wal").unlink(missing_ok=True)
        Path(f"{database_stage_path}-shm").unlink(missing_ok=True)
        journal_stage_path.unlink(missing_ok=True)


def clear_restore_quarantine(database_path: str | Path, *, now: str) -> None:
    connection = open_database(database_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        changed = connection.execute(
            "UPDATE runtime_controls SET restore_quarantined=0,quarantine_cleared_at=?,updated_at=? "
            "WHERE id=1 AND restore_quarantined=1",
            (now, now),
        ).rowcount
        if changed != 1:
            raise BackupError("当前数据库没有待解除的恢复隔离")
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,'admin','restore.quarantine_cleared','runtime_controls','1',?,'success',?)",
            (str(uuid4()), str(uuid4()), now),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
