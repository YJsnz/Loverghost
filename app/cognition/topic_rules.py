from __future__ import annotations

import json
from datetime import datetime

from app.memory.store import utc_text


_INTEREST_PREDICATES = (
    "兴趣", "爱好", "喜欢", "关注", "想学", "学习", "想了解", "研究",
    "interest", "hobby", "like", "enjoy", "learning", "study", "focus",
)
_SENSITIVE_TOPIC_MARKERS = (
    "密码", "验证码", "身份证", "银行卡", "手机号", "住址", "病历", "诊断",
    "抑郁", "自杀", "债务", "诉讼", "离婚", "丧事", "怀孕", "癌症", "治疗",
    "password", "verification code", "bank card", "diagnosis", "debt",
)
_PREFERRED_KEYS = (
    "topic", "interest", "value", "name", "goal", "learning", "focus",
    "description", "summary", "text",
)


def _string_values(value: object):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        preferred = [key for key in _PREFERRED_KEYS if key in value]
        remaining = sorted(key for key in value if key not in preferred)
        for key in [*preferred, *remaining]:
            yield from _string_values(value[key])
    elif isinstance(value, list):
        for child in value:
            yield from _string_values(child)


def explicit_profile_topic(memory, *, now: datetime) -> str | None:
    """Return one small, owner-facing topic from a confirmed non-sensitive profile memory."""
    if (
        memory is None
        or memory["type"] != "profile"
        or memory["status"] != "active"
        or memory["explicit"] != 1
        or memory["sensitivity"] != "normal"
        or (memory["valid_from"] is not None and memory["valid_from"] > utc_text(now))
        or (memory["expires_at"] is not None and memory["expires_at"] <= utc_text(now))
        or (memory["valid_to"] is not None and memory["valid_to"] <= utc_text(now))
    ):
        return None
    predicate = str(memory["predicate"]).casefold()
    if not any(marker in predicate for marker in _INTEREST_PREDICATES):
        return None
    try:
        value = json.loads(memory["object_json"])
    except (TypeError, ValueError):
        return None
    if not isinstance(value, dict):
        return None
    for raw in _string_values(value):
        topic = " ".join(raw.split()).strip(" \t\r\n\"'「」『』")
        normalized = topic.casefold()
        if (
            not 2 <= len(topic) <= 48
            or any(ord(character) < 32 for character in topic)
            or "http://" in normalized
            or "https://" in normalized
            or any(marker in normalized for marker in _SENSITIVE_TOPIC_MARKERS)
            or "?" in topic
            or "？" in topic
        ):
            continue
        return topic
    return None
