from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path
from typing import Any


JOURNAL_VERSION = 2
MAX_JOURNAL_BYTES = 64 * 1024 * 1024
MAX_RECORD_BYTES = 16 * 1024 * 1024
_ID_FIELDS = (
    "memory_ids",
    "source_event_ids",
    "message_ids",
    "world_event_ids",
    "source_ids",
    "tool_run_ids",
    "life_record_ids",
)
_LEGACY_ID_FIELDS = _ID_FIELDS[:-1]


def journal_path(database_path: str | Path) -> Path:
    if str(database_path) == ":memory:":
        raise ValueError("an in-memory database cannot have a deletion journal")
    return Path(f"{database_path}.deletions.jsonl")


def journal_path_for_connection(connection: sqlite3.Connection) -> Path | None:
    row = connection.execute("PRAGMA database_list").fetchone()
    if row is None or not row[2]:
        return None
    return journal_path(row[2])


def make_record(
    *,
    deletion_id: str,
    created_at: str,
    memory_ids: list[str] | tuple[str, ...] = (),
    source_event_ids: list[str] | tuple[str, ...] = (),
    message_ids: list[str] | tuple[str, ...] = (),
    world_event_ids: list[str] | tuple[str, ...] = (),
    source_ids: list[str] | tuple[str, ...] = (),
    tool_run_ids: list[str] | tuple[str, ...] = (),
    life_record_ids: list[str] | tuple[str, ...] = (),
) -> dict[str, Any]:
    record = {
        "version": JOURNAL_VERSION,
        "deletion_id": deletion_id,
        "created_at": created_at,
        "memory_ids": sorted(set(memory_ids)),
        "source_event_ids": sorted(set(source_event_ids)),
        "message_ids": sorted(set(message_ids)),
        "world_event_ids": sorted(set(world_event_ids)),
        "source_ids": sorted(set(source_ids)),
        "tool_run_ids": sorted(set(tool_run_ids)),
        "life_record_ids": sorted(set(life_record_ids)),
    }
    return validate_record(record)


def validate_record(record: Any) -> dict[str, Any]:
    if not isinstance(record, dict):
        raise ValueError("invalid deletion journal record fields")
    version = record.get("version")
    if type(version) is not int:
        raise ValueError("unsupported deletion journal version")
    fields = _LEGACY_ID_FIELDS if version == 1 else _ID_FIELDS
    expected = {"version", "deletion_id", "created_at", *fields}
    if set(record) != expected:
        raise ValueError("invalid deletion journal record fields")
    if version not in {1, JOURNAL_VERSION}:
        raise ValueError("unsupported deletion journal version")
    for key in ("deletion_id", "created_at"):
        if not isinstance(record[key], str) or not record[key] or len(record[key]) > 200:
            raise ValueError("invalid deletion journal metadata")
    normalized = {
        "version": JOURNAL_VERSION,
        "deletion_id": record["deletion_id"],
        "created_at": record["created_at"],
    }
    for field in _ID_FIELDS:
        value = record.get(field, [])
        if (
            not isinstance(value, list)
            or len(value) > 100_000
            or any(not isinstance(item, str) or not item or len(item) > 200 for item in value)
        ):
            raise ValueError("invalid deletion journal identifiers")
        if len(set(value)) != len(value):
            raise ValueError("duplicate deletion journal identifiers")
        normalized[field] = sorted(value)
    return normalized


def append_record(path: str | Path, record: dict[str, Any]) -> None:
    validated = validate_record(record)
    encoded = json.dumps(validated, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n"
    journal = Path(path)
    if len(encoded) > MAX_RECORD_BYTES:
        raise ValueError("deletion journal record exceeds the size limit")
    if journal.exists() and journal.stat().st_size + len(encoded) > MAX_JOURNAL_BYTES:
        raise ValueError("deletion journal exceeds the size limit")
    journal.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    descriptor = os.open(journal, flags, 0o600)
    try:
        with os.fdopen(descriptor, "ab", closefd=False) as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(descriptor)
    finally:
        os.close(descriptor)


def read_journal(path: str | Path | None) -> list[dict[str, Any]]:
    if path is None or not Path(path).exists():
        return []
    if Path(path).stat().st_size > MAX_JOURNAL_BYTES:
        raise ValueError("deletion journal exceeds the size limit")
    records: dict[str, dict[str, Any]] = {}
    with Path(path).open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            if len(line.encode("utf-8")) > MAX_RECORD_BYTES:
                raise ValueError(f"invalid deletion journal at line {line_number}")
            try:
                record = validate_record(json.loads(line))
            except (json.JSONDecodeError, ValueError) as exc:
                raise ValueError(f"invalid deletion journal at line {line_number}") from exc
            previous = records.get(record["deletion_id"])
            if previous is not None and previous != record:
                raise ValueError("conflicting deletion journal records")
            records[record["deletion_id"]] = record
    return [records[key] for key in sorted(records)]


def replay_deletions(connection: sqlite3.Connection, records: list[dict[str, Any]]) -> None:
    for raw_record in records:
        record = validate_record(raw_record)
        memory_ids = record["memory_ids"]
        if memory_ids:
            marks = ",".join("?" for _ in memory_ids)
            connection.execute(f"DELETE FROM memory_fts WHERE memory_id IN ({marks})", memory_ids)
            connection.execute(
                f"DELETE FROM dependencies WHERE (parent_type='memory' AND parent_id IN ({marks})) "
                f"OR (child_type='memory' AND child_id IN ({marks}))",
                [*memory_ids, *memory_ids],
            )
            connection.execute(f"DELETE FROM memories WHERE id IN ({marks})", memory_ids)
        message_ids = record["message_ids"]
        if message_ids:
            marks = ",".join("?" for _ in message_ids)
            connection.execute(f"DELETE FROM messages WHERE id IN ({marks})", message_ids)
        event_ids = record["source_event_ids"]
        if event_ids:
            marks = ",".join("?" for _ in event_ids)
            connection.execute(
                f"DELETE FROM messages WHERE event_id IN ({marks})", event_ids
            )
            connection.execute(
                "UPDATE outbox SET status=CASE status WHEN 'pending' THEN 'cancelled' "
                "WHEN 'sending' THEN 'unknown' ELSE status END,payload_json=?,"
                "lease_token=NULL,lease_until=NULL,next_run_at=NULL,updated_at=? "
                "WHERE action_id IN (SELECT id FROM actions WHERE event_id IN (" + marks + "))",
                ['{"redacted":true}', record["created_at"], *event_ids],
            )
            connection.execute(
                f"UPDATE events SET payload_json='{{\"redacted\":true}}',status='dead',"
                f"error_code='deleted',next_run_at=NULL,lease_token=NULL,lease_until=NULL "
                f"WHERE id IN ({marks})",
                event_ids,
            )
        world_ids = record["world_event_ids"]
        if world_ids:
            marks = ",".join("?" for _ in world_ids)
            connection.execute(
                f"UPDATE world_events SET title='已删除安排',status='cancelled',start_at=NULL,"
                f"end_at=NULL,time_precision='date',timezone='UTC',evidence_json='[]',"
                f"confidence=0,superseded_by=NULL,revision=revision+1,updated_at=? "
                f"WHERE id IN ({marks})",
                [record["created_at"], *world_ids],
            )
            connection.execute(
                f"DELETE FROM life_status_history WHERE subject_type='world_event' AND subject_id IN ({marks})",
                world_ids,
            )
            connection.execute(
                f"DELETE FROM dependencies WHERE child_type='world_event' AND child_id IN ({marks})",
                world_ids,
            )
        source_ids = record["source_ids"]
        if source_ids:
            marks = ",".join("?" for _ in source_ids)
            connection.execute(f"DELETE FROM public_sources WHERE id IN ({marks})", source_ids)
        tool_run_ids = record["tool_run_ids"]
        if tool_run_ids:
            marks = ",".join("?" for _ in tool_run_ids)
            connection.execute(
                f"UPDATE tool_runs SET status='redacted',result_ref=NULL,evidence_json='[]',"
                f"error_code='source_deleted' WHERE id IN ({marks})",
                tool_run_ids,
            )
        life_record_ids = record["life_record_ids"]
        if life_record_ids:
            marks = ",".join("?" for _ in life_record_ids)
            connection.execute(
                f"DELETE FROM life_records WHERE id IN ({marks})", life_record_ids
            )
            connection.execute(
                f"UPDATE life_record_requests SET request_hash=?,operation='redacted' "
                f"WHERE record_id IN ({marks})",
                ["0" * 64, *life_record_ids],
            )
        refs = {field: record[field] for field in _ID_FIELDS}
        canonical_record = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        connection.execute(
            "INSERT OR IGNORE INTO deletion_log(id,scope_hash,object_refs_json,created_at) "
            "VALUES (?,?,?,?)",
            (
                record["deletion_id"],
                hashlib.sha256(canonical_record.encode("utf-8")).hexdigest(),
                json.dumps(refs, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                record["created_at"],
            ),
        )
