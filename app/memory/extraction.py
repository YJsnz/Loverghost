from __future__ import annotations

import re
from datetime import datetime
from uuid import uuid5

from app.memory.store import (
    MEMORY_NAMESPACE,
    _json_object,
    predicate_hash,
    propose_memory,
    utc_text,
)


_EXPLICIT = re.compile(
    r"^(?:请)?记住[：:,，\s]*(?:我)?(?P<kind>喜欢|偏好|的目标是|的计划是)(?P<value>.+)$"
)
_SENSITIVE = re.compile(
    r"(?:\d{6,}|[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}|"
    r"密码|验证码|身份证|银行卡|住址|手机号)",
    re.IGNORECASE,
)
_UNCERTAIN = re.compile(r"(?:可能|也许|大概|假如|如果|听说|有人说|不确定)")
_NATURAL_DISCLOSURES = (
    (
        re.compile(r"^我(?:最近|目前|现在)?(?:最)?喜欢(?P<value>[^。.!！?？]{2,240})[。.!！?？]?$"),
        "profile",
        "preference",
        lambda value: value,
    ),
    (
        re.compile(
            r"^我(?:平时|通常|一直)?(?:的)?习惯(?:是|就是)?"
            r"(?P<value>[^。.!！?？]{2,240})[。.!！?？]?$"
        ),
        "profile",
        "routine",
        lambda value: value,
    ),
    (
        re.compile(
            r"^我(?:最近|目前|现在)?(?:正)?在(?P<verb>准备|学习|研究|忙着|推进|负责|做)"
            r"(?P<value>[^。.!！?？]{2,240})[。.!！?？]?$"
        ),
        "episodic",
        "current_activity",
        lambda value: value,
    ),
)


def extract_explicit_candidate(text: str) -> tuple[str, str, dict[str, str]] | None:
    """Extract only a narrow, explicitly requested memory shape; never infer facts."""
    match = _EXPLICIT.fullmatch(text.strip())
    if match is None:
        return None
    value = match.group("value").strip().rstrip("。.!！")
    if not 2 <= len(value) <= 240 or _SENSITIVE.search(value):
        return None
    kind = match.group("kind")
    if kind in {"喜欢", "偏好"}:
        return "profile", "preference", {"value": value}
    if kind == "的目标是":
        return "semantic", "goal", {"value": value}
    return "prospective", "plan", {"value": value}


def extract_conversational_candidate(
    text: str,
) -> tuple[str, str, dict[str, str]] | None:
    """Find only direct, first-person disclosures; callers must keep them proposed."""
    normalized = text.strip()
    if not normalized or _UNCERTAIN.search(normalized) or _SENSITIVE.search(normalized):
        return None
    for pattern, memory_type, predicate, normalize in _NATURAL_DISCLOSURES:
        match = pattern.fullmatch(normalized)
        if match is None:
            continue
        value = normalize(match.groupdict().get("value", "")).strip().rstrip("。.!！?？")
        if "verb" in match.groupdict():
            value = f"{match.group('verb')}{value}"
        if not 2 <= len(value) <= 240 or _SENSITIVE.search(value):
            return None
        return memory_type, predicate, {"value": value}
    return None


def propose_from_chat(
    connection,
    *,
    event_id: str,
    text: str,
    now: datetime,
) -> str | None:
    candidate = extract_explicit_candidate(text)
    explicit = candidate is not None
    if candidate is None:
        candidate = extract_conversational_candidate(text)
        if candidate is None:
            return None
    memory_type, predicate, object_value = candidate
    source = connection.execute("SELECT 1 FROM events WHERE id=?", (event_id,)).fetchone()
    if source is None:
        return None
    subject = "user"
    suppressed = connection.execute(
        "SELECT 1 FROM memory_suppressions WHERE source_event_id=? AND predicate_hash=?",
        (event_id, predicate_hash(subject, predicate)),
    ).fetchone()
    if suppressed is not None:
        return None
    candidate_id = str(uuid5(MEMORY_NAMESPACE, f"{event_id}:{predicate}:{object_value['value']}"))
    object_json = _json_object(object_value)
    timestamp = utc_text(now)
    existing = connection.execute(
        "SELECT id FROM memories WHERE type=? AND subject=? AND predicate=? AND object_json=? "
        "AND status IN ('active','proposed') AND (expires_at IS NULL OR expires_at>?) "
        "AND (valid_from IS NULL OR valid_from<=?) AND (valid_to IS NULL OR valid_to>?) "
        "ORDER BY CASE status WHEN 'active' THEN 0 ELSE 1 END,updated_at DESC,id LIMIT 1",
        (memory_type, subject, predicate, object_json, timestamp, timestamp, timestamp),
    ).fetchone()
    if existing is not None:
        linked = connection.execute(
            "INSERT OR IGNORE INTO dependencies(parent_type,parent_id,child_type,child_id) "
            "VALUES ('event',?,'memory',?)",
            (event_id, existing["id"]),
        )
        if linked.rowcount:
            connection.execute(
                "UPDATE memories SET updated_at=?,revision=revision+1 WHERE id=?",
                (timestamp, existing["id"]),
            )
            connection.execute(
                "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    str(uuid5(MEMORY_NAMESPACE, f"evidence:{event_id}:{existing['id']}")),
                    "system",
                    "memory.evidence_added",
                    "memory",
                    existing["id"],
                    event_id,
                    "success",
                    timestamp,
                ),
            )
        return existing["id"]
    # The exact event is the evidence. Do not store copied source text elsewhere.
    return propose_memory(
        connection,
        memory_type=memory_type,
        subject=subject,
        predicate=predicate,
        object_value=object_value,
        source_event_id=event_id,
        explicit=explicit,
        confidence=1.0 if explicit else 0.72,
        importance=0.7 if predicate == "goal" else 0.5,
        now=now,
        memory_id=candidate_id,
    ) or None
