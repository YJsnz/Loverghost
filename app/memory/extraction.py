from __future__ import annotations

import re
from datetime import datetime
from uuid import uuid5

from app.memory.store import MEMORY_NAMESPACE, propose_memory, predicate_hash


_EXPLICIT = re.compile(
    r"^(?:请)?记住[：:,，\s]*(?:我)?(?P<kind>喜欢|偏好|的目标是|的计划是)(?P<value>.+)$"
)
_SENSITIVE = re.compile(
    r"(?:\d{6,}|[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}|"
    r"密码|验证码|身份证|银行卡|住址|手机号)",
    re.IGNORECASE,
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


def propose_from_chat(
    connection,
    *,
    event_id: str,
    text: str,
    now: datetime,
) -> str | None:
    candidate = extract_explicit_candidate(text)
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
    # The exact event is the evidence. Do not store copied source text elsewhere.
    return propose_memory(
        connection,
        memory_type=memory_type,
        subject=subject,
        predicate=predicate,
        object_value=object_value,
        source_event_id=event_id,
        explicit=True,
        confidence=1.0,
        importance=0.7 if predicate == "goal" else 0.5,
        now=now,
        memory_id=candidate_id,
    ) or None
