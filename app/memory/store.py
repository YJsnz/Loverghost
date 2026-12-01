from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import unicodedata
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4, uuid5

from app.growth.idempotency import GrowthConflict, replay_request, save_request


MEMORY_NAMESPACE = UUID("4d31ae12-9bdf-4c48-bd5c-fc90406eacb9")
_WORD = re.compile(r"[\w]+", re.UNICODE)
_CJK = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]+")
_MEMORY_RECALL_QUERY = re.compile(
    r"(?:你.{0,3}(?:记得|记住)(?:我|什么|哪些)|我给你的记忆|关于我的记忆|"
    r"你.{0,4}(?:获取|读取|查看).{0,6}记忆|你对我的了解|"
    r"(?:所有|全部|完整).{0,4}记忆|(?:列出|总结|回顾).{0,4}记忆|记忆.{0,4}(?:哪些|全部|所有)|"
    r"do you remember me|what do you remember about me|what do you know about me)",
    re.IGNORECASE,
)


class MemoryNotFound(LookupError):
    pass


class MemoryConflict(ValueError):
    pass


def utc_text(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("memory timestamps must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _json_object(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _search_tokens(value: str) -> list[str]:
    normalized = unicodedata.normalize("NFKC", value).lower()
    tokens: list[str] = []
    for word in _WORD.findall(normalized):
        if _CJK.fullmatch(word):
            if len(word) == 1:
                tokens.append(word)
            else:
                tokens.extend(word[index : index + 2] for index in range(len(word) - 1))
        else:
            tokens.append(word)
    return list(dict.fromkeys(tokens))


def _search_text(subject: str, predicate: str, object_json: str) -> str:
    return f"{subject} {predicate} {object_json}"


def _is_memory_recall_query(query: str) -> bool:
    normalized = unicodedata.normalize("NFKC", query).casefold()
    return _MEMORY_RECALL_QUERY.search(normalized) is not None


def predicate_hash(subject: str, predicate: str) -> str:
    payload = f"{subject.casefold()}\0{predicate.casefold()}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _insert_memory(
    connection: sqlite3.Connection,
    *,
    memory_id: str,
    memory_type: str,
    subject: str,
    predicate: str,
    object_value: dict[str, Any],
    source_event_id: str | None,
    explicit: bool,
    confidence: float,
    importance: float,
    status: str,
    now: datetime,
    supersedes: str | None = None,
    valid_from: str | None = None,
    valid_to: str | None = None,
    expires_at: str | None = None,
) -> str:
    timestamp = utc_text(now)
    object_json = _json_object(object_value)
    connection.execute(
        "INSERT INTO memories(id,type,subject,predicate,object_json,source_event_id,explicit,"
        "confidence,importance,valid_from,valid_to,expires_at,status,supersedes,created_at,"
        "updated_at,revision) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
        (
            memory_id,
            memory_type,
            subject,
            predicate,
            object_json,
            source_event_id,
            int(explicit),
            confidence,
            importance,
            valid_from,
            valid_to,
            expires_at,
            status,
            supersedes,
            timestamp,
            timestamp,
        ),
    )
    tokens = " ".join(_search_tokens(_search_text(subject, predicate, object_json)))
    connection.execute(
        "INSERT INTO memory_fts(memory_id,tokens) VALUES (?,?)", (memory_id, tokens)
    )
    if source_event_id:
        connection.execute(
            "INSERT OR IGNORE INTO dependencies(parent_type,parent_id,child_type,child_id) "
            "VALUES ('event',?,'memory',?)",
            (source_event_id, memory_id),
        )
    return memory_id


def propose_memory(
    connection: sqlite3.Connection,
    *,
    memory_type: str,
    subject: str,
    predicate: str,
    object_value: dict[str, Any],
    source_event_id: str | None,
    explicit: bool,
    confidence: float,
    importance: float,
    now: datetime,
    memory_id: str | None = None,
) -> str | None:
    """Persist a candidate; proposals are never active without administrator review."""
    if source_event_id is not None:
        source = connection.execute("SELECT 1 FROM events WHERE id=?", (source_event_id,)).fetchone()
        if source is None:
            raise ValueError("memory source event does not exist")
        suppressed = connection.execute(
            "SELECT 1 FROM memory_suppressions WHERE source_event_id=? AND predicate_hash=?",
            (source_event_id, predicate_hash(subject, predicate)),
        ).fetchone()
        if suppressed is not None:
            return None
    object_json = _json_object(object_value)
    if explicit:
        timestamp = utc_text(now)
        existing = connection.execute(
            "SELECT id,source_event_id FROM memories WHERE type=? AND subject=? AND predicate=? "
            "AND object_json=? AND explicit=1 AND status IN ('active','proposed') "
            "AND (expires_at IS NULL OR expires_at>?) "
            "AND (valid_from IS NULL OR valid_from<=?) "
            "AND (valid_to IS NULL OR valid_to>?) "
            "ORDER BY CASE status WHEN 'active' THEN 0 ELSE 1 END,created_at,id LIMIT 1",
            (memory_type, subject, predicate, object_json, timestamp, timestamp, timestamp),
        ).fetchone()
        if existing is not None:
            if source_event_id is not None:
                cursor = connection.execute(
                    "INSERT OR IGNORE INTO dependencies(parent_type,parent_id,child_type,child_id) "
                    "VALUES ('event',?,'memory',?)",
                    (source_event_id, existing["id"]),
                )
                if cursor.rowcount:
                    connection.execute(
                        "INSERT INTO audit_log(id,actor,operation,object_type,object_id,"
                        "correlation_id,result,created_at) VALUES (?,?,?,?,?,?,?,?)",
                        (
                            str(uuid4()),
                            "system",
                            "memory.evidence_added",
                            "memory",
                            existing["id"],
                            str(uuid4()),
                            "success",
                            timestamp,
                        ),
                    )
            return existing["id"]
    value = memory_id or str(uuid4())
    _insert_memory(
        connection,
        memory_id=value,
        memory_type=memory_type,
        subject=subject,
        predicate=predicate,
        object_value=object_value,
        source_event_id=source_event_id,
        explicit=explicit,
        confidence=confidence,
        importance=importance,
        status="proposed",
        now=now,
    )
    timestamp = utc_text(now)
    connection.execute(
        "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,"
        "created_at) VALUES (?,?,?,?,?,?,?,?)",
        (
            str(uuid4()),
            "system" if source_event_id else "admin",
            "memory.proposed",
            "memory",
            value,
            str(uuid4()),
            "success",
            timestamp,
        ),
    )
    return value


def _memory_evidence(connection: sqlite3.Connection, row: sqlite3.Row) -> tuple[list[str], int]:
    memory_ids: set[str] = set()
    pending = [row["id"]]
    source_ids: set[str] = set()
    while pending:
        memory_id = pending.pop()
        if memory_id in memory_ids:
            continue
        memory_ids.add(memory_id)
        source = connection.execute(
            "SELECT source_event_id FROM memories WHERE id=?", (memory_id,)
        ).fetchone()
        if source is None:
            continue
        if source["source_event_id"]:
            source_ids.add(source["source_event_id"])
        source_ids.update(
            item[0]
            for item in connection.execute(
                "SELECT parent_id FROM dependencies WHERE parent_type='event' "
                "AND child_type='memory' AND child_id=?",
                (memory_id,),
            )
        )
        pending.extend(
            item[0]
            for item in connection.execute(
                "SELECT child_id FROM dependencies WHERE parent_type='memory' "
                "AND parent_id=? AND child_type='memory'",
                (memory_id,),
            )
        )
    primary = row["source_event_id"]
    ordered = ([primary] if primary in source_ids else []) + sorted(
        source_ids - ({primary} if primary else set())
    )
    return ordered[:50], len(source_ids)


def list_consolidation_candidates(
    connection: sqlite3.Connection, *, limit: int = 50
) -> list[dict[str, Any]]:
    """List same-field explicit memories for human review; never infer equivalence."""
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    rows = list(connection.execute(
        "SELECT * FROM memories WHERE explicit=1 AND status IN ('active','proposed') "
        "ORDER BY type,subject,predicate,created_at,id LIMIT 500"
    ))
    groups: dict[tuple[Any, ...], list[sqlite3.Row]] = {}
    for row in rows:
        identity = (
            row["type"],
            unicodedata.normalize("NFKC", row["subject"]).casefold().strip(),
            unicodedata.normalize("NFKC", row["predicate"]).casefold().strip(),
            row["valid_from"],
            row["valid_to"],
            row["expires_at"],
        )
        groups.setdefault(identity, []).append(row)

    candidates: list[dict[str, Any]] = []
    for group in groups.values():
        for index, first in enumerate(group):
            for second in group[index + 1 :]:
                if first["object_json"] == second["object_json"]:
                    continue
                primary, duplicate = sorted(
                    (first, second),
                    key=lambda item: (
                        item["status"] != "active",
                        item["created_at"],
                        item["id"],
                    ),
                )
                candidates.append({
                    "primary": _row_to_memory(connection, primary),
                    "candidate": _row_to_memory(connection, duplicate),
                    "review_reason": "同一主体和字段存在不同表述；请判断是同义事实、多值偏好还是事实冲突。系统未判定二者等价。",
                })
    candidates.sort(key=lambda item: (
        item["primary"]["subject"],
        item["primary"]["predicate"],
        item["primary"]["created_at"],
        item["candidate"]["created_at"],
    ))
    return candidates[:limit]


def merge_equivalent_memories(
    connection: sqlite3.Connection,
    *,
    primary_id: str,
    primary_revision: int,
    duplicate_id: str,
    duplicate_revision: int,
    confirm_same_meaning: bool,
    idempotency_key: str,
    now: datetime,
) -> dict[str, Any]:
    if primary_id == duplicate_id or confirm_same_meaning is not True:
        raise MemoryConflict("explicit confirmation of two distinct memories is required")
    payload = {
        "primary_id": primary_id,
        "primary_revision": primary_revision,
        "duplicate_id": duplicate_id,
        "duplicate_revision": duplicate_revision,
        "confirm_same_meaning": confirm_same_meaning,
    }
    timestamp = utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        try:
            replay = replay_request(
                connection,
                operation="memory.merge",
                idempotency_key=idempotency_key,
                payload=payload,
            )
        except GrowthConflict as error:
            raise MemoryConflict("idempotency key was reused for another memory merge") from error
        if replay is not None:
            connection.commit()
            return replay

        primary = connection.execute(
            "SELECT * FROM memories WHERE id=?", (primary_id,)
        ).fetchone()
        duplicate = connection.execute(
            "SELECT * FROM memories WHERE id=?", (duplicate_id,)
        ).fetchone()
        if primary is None or duplicate is None:
            raise MemoryNotFound(primary_id if primary is None else duplicate_id)
        if (
            primary["revision"] != primary_revision
            or duplicate["revision"] != duplicate_revision
            or primary["status"] not in {"active", "proposed"}
            or duplicate["status"] not in {"active", "proposed"}
        ):
            raise MemoryConflict("memory changed since candidate review")
        identity_fields = (
            "type", "valid_from", "valid_to", "expires_at"
        )
        same_identity = all(primary[field] == duplicate[field] for field in identity_fields)
        same_identity = same_identity and (
            unicodedata.normalize("NFKC", primary["subject"]).casefold().strip()
            == unicodedata.normalize("NFKC", duplicate["subject"]).casefold().strip()
        ) and (
            unicodedata.normalize("NFKC", primary["predicate"]).casefold().strip()
            == unicodedata.normalize("NFKC", duplicate["predicate"]).casefold().strip()
        )
        if (
            not same_identity
            or not primary["explicit"]
            or not duplicate["explicit"]
            or primary["object_json"] == duplicate["object_json"]
        ):
            raise MemoryConflict("only distinct explicit memories with the same field and validity can be consolidated")
        descendants = connection.execute(
            "WITH RECURSIVE descendants(id) AS ("
            "SELECT child_id FROM dependencies WHERE parent_type='memory' AND parent_id=? AND child_type='memory' "
            "UNION SELECT dependency.child_id FROM dependencies AS dependency "
            "JOIN descendants ON dependency.parent_id=descendants.id "
            "WHERE dependency.parent_type='memory' AND dependency.child_type='memory') "
            "SELECT 1 FROM descendants WHERE id=? LIMIT 1",
            (duplicate_id, primary_id),
        ).fetchone()
        if descendants is not None:
            raise MemoryConflict("memory merge would create a dependency cycle")

        connection.execute(
            "UPDATE memories SET importance=max(importance,?),revision=revision+1,updated_at=? "
            "WHERE id=? AND revision=?",
            (duplicate["importance"], timestamp, primary_id, primary_revision),
        )
        connection.execute(
            "UPDATE memories SET status='superseded',supersedes=?,revision=revision+1,updated_at=? "
            "WHERE id=? AND revision=?",
            (primary_id, timestamp, duplicate_id, duplicate_revision),
        )
        connection.execute(
            "INSERT OR IGNORE INTO dependencies(parent_type,parent_id,child_type,child_id) "
            "VALUES ('memory',?,'memory',?)",
            (primary_id, duplicate_id),
        )
        for memory_id in (primary_id, duplicate_id):
            connection.execute(
                "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (str(uuid4()), "admin", "memory.merge", "memory", memory_id,
                 str(uuid4()), "success", timestamp),
            )
        result = get_memory(connection, primary_id)
        assert result is not None
        save_request(
            connection,
            operation="memory.merge",
            idempotency_key=idempotency_key,
            payload=payload,
            result=result,
            now_text=timestamp,
        )
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


def _row_to_memory(connection: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    evidence_ids, evidence_count = _memory_evidence(connection, row)
    return {
        "id": row["id"],
        "type": row["type"],
        "subject": row["subject"],
        "predicate": row["predicate"],
        "object": json.loads(row["object_json"]),
        "source_event_id": row["source_event_id"],
        "evidence_event_ids": evidence_ids,
        "evidence_count": evidence_count,
        "explicit": bool(row["explicit"]),
        "confidence": row["confidence"],
        "importance": row["importance"],
        "valid_from": row["valid_from"],
        "valid_to": row["valid_to"],
        "expires_at": row["expires_at"],
        "status": row["status"],
        "supersedes": row["supersedes"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "revision": row["revision"],
    }


def get_memory(connection: sqlite3.Connection, memory_id: str) -> dict[str, Any] | None:
    row = connection.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
    return None if row is None else _row_to_memory(connection, row)


def list_memories(
    connection: sqlite3.Connection,
    *,
    now: datetime,
    query: str = "",
    status: str | None = None,
    memory_types: tuple[str, ...] | None = None,
    limit: int = 30,
    all_matches: bool = False,
) -> list[dict[str, Any]]:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    if type(all_matches) is not bool:
        raise ValueError("all_matches must be a boolean")
    parameters: list[Any] = [utc_text(now)]
    clauses = [
        "m.status!='deleted'",
        "(m.expires_at IS NULL OR m.expires_at>?)",
        "(m.valid_from IS NULL OR m.valid_from<=?)",
        "(m.valid_to IS NULL OR m.valid_to>?)",
    ]
    parameters.extend([utc_text(now), utc_text(now)])
    if status:
        clauses.append("m.status=?")
        parameters.append(status)
    else:
        clauses.append("m.status NOT IN ('rejected','superseded')")
    if memory_types is not None:
        if not memory_types or any(not isinstance(memory_type, str) for memory_type in memory_types):
            raise ValueError("memory_types must contain at least one string")
        clauses.append("m.type IN (" + ",".join("?" for _ in memory_types) + ")")
        parameters.extend(memory_types)
    tokens = _search_tokens(query)
    if tokens:
        clauses.append(
            "EXISTS (SELECT 1 FROM memory_fts f WHERE f.memory_id=m.id AND ("
            + " OR ".join("f.tokens LIKE ? ESCAPE '\\'" for _ in tokens)
            + "))"
        )
        for token in tokens:
            escaped = token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            parameters.append(f"%{escaped}%")
    sql = (
        "SELECT m.* FROM memories m WHERE "
        + " AND ".join(clauses)
        + " ORDER BY m.importance DESC,m.updated_at DESC,m.id"
    )
    if not (tokens and all_matches):
        sql += " LIMIT ?"
        parameters.append(1000 if tokens else limit)
    rows = list(connection.execute(sql, parameters))
    records = [_row_to_memory(connection, row) for row in rows]
    if tokens:
        token_set = set(tokens)
        now_dt = now.astimezone(timezone.utc)

        def score(memory: dict[str, Any]) -> tuple[float, str]:
            indexed = set(
                _search_tokens(
                    _search_text(
                        memory["subject"], memory["predicate"], _json_object(memory["object"])
                    )
                )
            )
            relevance = len(token_set & indexed) / max(1, len(token_set))
            updated = datetime.fromisoformat(memory["updated_at"]).astimezone(timezone.utc)
            age_days = max(0.0, (now_dt - updated).total_seconds() / 86_400)
            recency = math.exp(-age_days / 180)
            source_quality = 1.0 if memory["explicit"] else memory["confidence"]
            goal_match = 1.0 if memory["predicate"] == "goal" else 0.5
            total = (
                0.40 * relevance
                + 0.20 * memory["importance"]
                + 0.15 * recency
                + 0.15 * source_quality
                + 0.10 * goal_match
            )
            return total, memory["id"]

        records.sort(key=score, reverse=True)
    return records[:limit]


def retrieve_active_context(
    connection: sqlite3.Connection,
    *,
    query: str,
    now: datetime,
    max_hits: int = 8,
    max_characters: int = 6000,
    include_all_types: bool = False,
) -> list[dict[str, Any]]:
    if max_hits < 1 or max_hits > 100 or max_characters < 1:
        raise ValueError("invalid memory retrieval limits")
    if type(include_all_types) is not bool:
        raise ValueError("include_all_types must be a boolean")
    if _is_memory_recall_query(query):
        candidates = list_memories(
            connection,
            now=now,
            query="",
            status=None if include_all_types else "active",
            memory_types=None,
            limit=max_hits,
            all_matches=include_all_types,
        )
    else:
        candidates = list_memories(
            connection,
            now=now,
            query=query,
            status=None if include_all_types else "active",
            limit=max_hits,
            all_matches=include_all_types,
        )
    selected: list[dict[str, Any]] = []
    used = 0
    for item in candidates:
        context_item = {
            "evidence_id": item["id"],
            "subject": item["subject"],
            "predicate": item["predicate"],
            "object": item["object"],
            "source_event_id": item["source_event_id"],
            "type": item["type"],
            "status": item["status"],
            "explicit": item["explicit"],
            "confidence": item["confidence"],
            "recorded_at": item["created_at"],
            "last_updated_at": item["updated_at"],
            "valid_from": item["valid_from"],
            "valid_to": item["valid_to"],
            "expires_at": item["expires_at"],
        }
        encoded = _json_object(context_item)
        if used + len(encoded) > max_characters:
            continue
        selected.append(context_item)
        used += len(encoded)
    return selected


def review_memory(
    connection: sqlite3.Connection,
    *,
    memory_id: str,
    revision: int,
    status: str,
    now: datetime,
) -> dict[str, Any]:
    if status not in {"active", "rejected"}:
        raise ValueError("invalid review status")
    connection.execute("BEGIN IMMEDIATE")
    try:
        row = connection.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
        if row is None:
            raise MemoryNotFound(memory_id)
        if row["revision"] != revision or row["status"] != "proposed":
            raise MemoryConflict("memory changed since it was loaded")
        timestamp = utc_text(now)
        connection.execute(
            "UPDATE memories SET status=?,revision=revision+1,updated_at=? "
            "WHERE id=? AND revision=? AND status='proposed'",
            (status, timestamp, memory_id, revision),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,"
            "created_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid4()),
                "admin",
                f"memory.{status}",
                "memory",
                memory_id,
                str(uuid4()),
                "success",
                timestamp,
            ),
        )
        connection.commit()
        return _row_to_memory(
            connection,
            connection.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
        )
    except Exception:
        connection.rollback()
        raise


def correct_memory(
    connection: sqlite3.Connection,
    *,
    memory_id: str,
    revision: int,
    object_value: dict[str, Any],
    now: datetime,
) -> dict[str, Any]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        row = connection.execute("SELECT * FROM memories WHERE id=?", (memory_id,)).fetchone()
        if row is None:
            raise MemoryNotFound(memory_id)
        if row["revision"] != revision or row["status"] != "active":
            raise MemoryConflict("memory changed since it was loaded")
        timestamp = utc_text(now)
        connection.execute(
            "UPDATE memories SET status='superseded',revision=revision+1,updated_at=? "
            "WHERE id=? AND revision=?",
            (timestamp, memory_id, revision),
        )
        new_id = str(uuid4())
        _insert_memory(
            connection,
            memory_id=new_id,
            memory_type=row["type"],
            subject=row["subject"],
            predicate=row["predicate"],
            object_value=object_value,
            source_event_id=None,
            explicit=True,
            confidence=1.0,
            importance=row["importance"],
            status="active",
            now=now,
            supersedes=memory_id,
        )
        connection.execute(
            "INSERT INTO dependencies(parent_type,parent_id,child_type,child_id) "
            "VALUES ('memory',?,'memory',?)",
            (memory_id, new_id),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,"
            "created_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid4()),
                "admin",
                "memory.correct",
                "memory",
                memory_id,
                str(uuid4()),
                "success",
                timestamp,
            ),
        )
        connection.commit()
        return _row_to_memory(
            connection,
            connection.execute("SELECT * FROM memories WHERE id=?", (new_id,)).fetchone()
        )
    except Exception:
        connection.rollback()
        raise
