from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter, defaultdict
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    ValidationError,
    field_validator,
    model_validator,
)

from app.memory.schemas import MemoryStatus, MemoryType, _validate_json_object
from app.memory.store import _insert_memory, _json_object, _search_text, _search_tokens, predicate_hash, utc_text


MAX_SEED_BYTES = 5 * 1024 * 1024
_SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
_CONFLICT_TYPES = {"profile", "semantic", "self", "relationship"}


class SeedImportError(ValueError):
    """A safe-to-display memory seed validation or import error."""


class _StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


def _normalize_timestamp(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        if len(value) == 10:
            parsed_date = date.fromisoformat(value)
            parsed = datetime.combine(parsed_date, time.min, tzinfo=timezone.utc)
        else:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                raise ValueError("timezone required")
            parsed = parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise ValueError("timestamp must be an ISO date or timezone-aware datetime") from exc
    return parsed.isoformat(timespec="microseconds")


class SeedRecord(_StrictModel):
    id: str = Field(min_length=1, max_length=128)
    type: MemoryType
    subject: str = Field(min_length=1, max_length=120)
    predicate: str = Field(min_length=1, max_length=120)
    object_json: dict[str, Any]
    source_event_id: str | None
    explicit: StrictInt
    confidence: float = Field(ge=0, le=1)
    importance: float = Field(ge=0, le=1)
    valid_from: str | None
    valid_to: str | None
    expires_at: str | None
    status: MemoryStatus
    supersedes: str | None
    sensitivity: Literal["normal", "personal", "sensitive"]
    created_at: str | None
    updated_at: str | None
    revision: int = Field(ge=1)

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: str) -> str:
        if _SAFE_ID.fullmatch(value) is None:
            raise ValueError("invalid stable record ID")
        return value

    @field_validator("object_json")
    @classmethod
    def validate_object(cls, value: dict[str, Any]) -> dict[str, Any]:
        return _validate_json_object(value)

    @field_validator("explicit")
    @classmethod
    def keep_implicit_provenance(cls, value: int) -> int:
        if value != 0:
            raise ValueError("historical seed records must remain implicit")
        return value

    @field_validator("valid_from", "valid_to", "expires_at", "created_at", "updated_at")
    @classmethod
    def validate_timestamp(cls, value: str | None) -> str | None:
        return _normalize_timestamp(value)

    @model_validator(mode="after")
    def validate_seed_provenance(self) -> SeedRecord:
        if self.source_event_id is not None or self.supersedes is not None:
            raise ValueError("seed records cannot claim historical event or correction links")
        if self.valid_from and self.valid_to and self.valid_from >= self.valid_to:
            raise ValueError("valid_to must be later than valid_from")
        return self


class MemorySeed(_StrictModel):
    schema_version: Literal[1]
    seed_id: str = Field(min_length=1, max_length=128)
    snapshot_date: str
    subject: Literal["user"]
    import_policy: str = Field(min_length=1, max_length=4000)
    source: str = Field(min_length=1, max_length=4000)
    records: list[SeedRecord] = Field(min_length=1, max_length=10_000)

    @field_validator("seed_id")
    @classmethod
    def validate_seed_id(cls, value: str) -> str:
        if _SAFE_ID.fullmatch(value) is None:
            raise ValueError("invalid seed ID")
        return value

    @field_validator("snapshot_date")
    @classmethod
    def validate_snapshot_date(cls, value: str) -> str:
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("snapshot_date must be an ISO date") from exc
        return value

    @model_validator(mode="after")
    def validate_unique_records(self) -> MemorySeed:
        ids = [record.id for record in self.records]
        if len(ids) != len(set(ids)):
            raise ValueError("record IDs must be unique")
        if any(record.subject != self.subject for record in self.records):
            raise ValueError("record subject must match seed subject")
        return self


def load_memory_seed(path: str | Path) -> MemorySeed:
    seed_path = Path(path)
    try:
        if seed_path.stat().st_size > MAX_SEED_BYTES:
            raise SeedImportError("seed_file_too_large")
        value = json.loads(seed_path.read_text(encoding="utf-8"))
        return MemorySeed.model_validate(value)
    except SeedImportError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError, ValidationError, TypeError, ValueError) as exc:
        # Do not expose validation input or private memory text in CLI errors.
        raise SeedImportError("seed_file_invalid") from exc


def _deleted_memory_ids(connection: sqlite3.Connection) -> set[str]:
    deleted: set[str] = set()
    for row in connection.execute("SELECT object_refs_json FROM deletion_log"):
        try:
            refs = json.loads(row["object_refs_json"])
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise SeedImportError("deletion_history_invalid") from exc
        if not isinstance(refs, dict):
            raise SeedImportError("deletion_history_invalid")
        ids = refs.get("memories", [])
        if not isinstance(ids, list) or any(not isinstance(item, str) for item in ids):
            raise SeedImportError("deletion_history_invalid")
        deleted.update(ids)
    return deleted


def _internal_conflicts(records: list[SeedRecord]) -> list[list[str]]:
    groups: dict[tuple[str, str], list[SeedRecord]] = defaultdict(list)
    for record in records:
        if record.status != "deleted" and record.type in _CONFLICT_TYPES:
            groups[(record.subject, record.predicate)].append(record)
    conflicts: list[list[str]] = []
    for group in groups.values():
        distinct_objects = {_json_object(record.object_json) for record in group}
        if len(distinct_objects) > 1:
            conflicts.append(sorted(record.id for record in group))
    return sorted(conflicts)


def _plan_import(
    connection: sqlite3.Connection,
    seed: MemorySeed,
    *,
    now: datetime,
) -> tuple[dict[str, Any], list[tuple[SeedRecord, str]]]:
    if now.tzinfo is None or now.utcoffset() is None:
        raise SeedImportError("import_time_must_be_timezone_aware")
    now_utc = now.astimezone(timezone.utc)
    timestamp = utc_text(now_utc)
    deleted_ids = _deleted_memory_ids(connection)
    existing_rows = list(
        connection.execute("SELECT id,subject,predicate,object_json,status FROM memories")
    )
    existing_by_id = {row["id"]: row for row in existing_rows}
    active_by_predicate: dict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
    for row in existing_rows:
        if row["status"] in {"active", "proposed"}:
            active_by_predicate[(row["subject"], row["predicate"])].append(row)
    suppressed_hashes = {
        row[0] for row in connection.execute("SELECT DISTINCT predicate_hash FROM memory_suppressions")
    }

    conflicts = _internal_conflicts(seed.records)
    conflicting_ids = {record_id for group in conflicts for record_id in group}
    planned: list[tuple[SeedRecord, str]] = []
    skipped = Counter()
    existing_conflicts: list[list[str]] = []
    demoted_ids: set[str] = set()
    for record in seed.records:
        if record.status == "deleted":
            skipped["seed_deleted"] += 1
            continue
        if record.id in deleted_ids:
            skipped["deleted"] += 1
            continue
        if record.id in existing_by_id:
            skipped["existing"] += 1
            continue
        if predicate_hash(record.subject, record.predicate) in suppressed_hashes:
            skipped["suppressed"] += 1
            continue

        status = record.status
        if status == "active" and record.id in conflicting_ids:
            status = "proposed"
            demoted_ids.add(record.id)

        collisions = [
            row
            for row in active_by_predicate.get((record.subject, record.predicate), [])
            if _json_object(json.loads(row["object_json"])) != _json_object(record.object_json)
        ]
        if collisions:
            if status == "active":
                demoted_ids.add(record.id)
            status = "proposed"
            existing_conflicts.append(sorted([record.id, *(row["id"] for row in collisions)]))
        planned.append((record, status))

    categories = Counter(
        record.object_json.get("category", "uncategorized")
        if isinstance(record.object_json.get("category", "uncategorized"), str)
        else "uncategorized"
        for record in seed.records
    )
    type_counts = Counter(record.type for record in seed.records)
    status_counts = Counter(record.status for record in seed.records)
    expired_ids = sorted(
        record.id
        for record in seed.records
        if record.expires_at is not None and record.expires_at <= timestamp
    )
    report: dict[str, Any] = {
        "seed_id": seed.seed_id,
        "snapshot_date": seed.snapshot_date,
        "as_of": timestamp,
        "mode": "dry_run",
        "records": {
            "total": len(seed.records),
            "planned": len(planned),
            "existing_protected": skipped["existing"],
            "deletion_tombstones": skipped["deleted"],
            "seed_marked_deleted": skipped["seed_deleted"],
            "suppressed": skipped["suppressed"],
            "active_downgraded_to_proposed": len(demoted_ids),
            "expired": len(expired_ids),
        },
        "by_type": dict(sorted(type_counts.items())),
        "by_status": dict(sorted(status_counts.items())),
        "by_category": dict(sorted(categories.items())),
        "expired_record_ids": expired_ids,
        "conflict_groups": [
            {"record_ids": group, "resolution": "keep_proposed"}
            for group in conflicts
        ],
        "existing_conflict_groups": [
            {"record_ids": group, "resolution": "import_as_proposed"}
            for group in sorted(existing_conflicts)
        ],
    }
    return report, planned


def preview_memory_seed_import(
    connection: sqlite3.Connection,
    seed: MemorySeed,
    *,
    now: datetime,
) -> dict[str, Any]:
    report, _ = _plan_import(connection, seed, now=now)
    return report


def import_memory_seed(
    connection: sqlite3.Connection,
    seed: MemorySeed,
    *,
    now: datetime,
) -> dict[str, Any]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        report, planned = _plan_import(connection, seed, now=now)
        for record, status in planned:
            _insert_memory(
                connection,
                memory_id=record.id,
                memory_type=record.type,
                subject=record.subject,
                predicate=record.predicate,
                object_value=record.object_json,
                source_event_id=None,
                explicit=False,
                confidence=record.confidence,
                importance=record.importance,
                status=status,
                now=now,
                valid_from=record.valid_from,
                valid_to=record.valid_to,
                expires_at=record.expires_at,
            )
            connection.execute(
                "UPDATE memories SET sensitivity=? WHERE id=?",
                (record.sensitivity, record.id),
            )
        if planned:
            timestamp = utc_text(now)
            connection.execute(
                "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    str(uuid4()),
                    "admin",
                    "memory.seed_import",
                    "memory_seed",
                    seed.seed_id,
                    seed.seed_id,
                    "success",
                    timestamp,
                ),
            )
        connection.commit()
        report["mode"] = "applied"
        report["records"]["imported"] = len(planned)
        report["records"]["imported_active"] = sum(status == "active" for _, status in planned)
        report["records"]["imported_proposed"] = sum(status == "proposed" for _, status in planned)
        return report
    except Exception:
        connection.rollback()
        raise
