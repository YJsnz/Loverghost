from __future__ import annotations

import math
import sqlite3
from datetime import datetime
from typing import Any

from app.memory.store import _is_memory_recall_query, _search_tokens, utc_text


_MAX_CANDIDATES = 5000
_MAX_QUERY_TOKENS = 12


def retrieve_conversation_archive(
    connection: sqlite3.Connection,
    *,
    conversation_id: str,
    event_id: str,
    query: str,
    now: datetime,
    max_hits: int = 4,
    max_characters: int = 2400,
) -> list[dict[str, Any]]:
    """Search completed, undeleted turns across the full saved conversation archive."""
    if not conversation_id or not event_id or not isinstance(query, str):
        raise ValueError("invalid conversation archive query")
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("conversation archive search requires an aware timestamp")
    if not 1 <= max_hits <= 10 or max_characters < 1:
        raise ValueError("invalid conversation archive limits")

    recall_query = _is_memory_recall_query(query)
    tokens = (
        []
        if recall_query
        else list(dict.fromkeys(token for token in _search_tokens(query) if len(token) > 1))
    )
    if not tokens and not recall_query:
        return []
    if not recall_query and len(query.strip()) < 5:
        return []

    parameters: list[object] = [conversation_id, event_id, utc_text(now)]
    clauses = [
        "m.conversation_id=?",
        "m.role='user'",
        "m.deleted_at IS NULL",
        "e.status='done'",
        "m.event_id<>?",
        "e.received_at<?",
    ]
    if tokens:
        tokens = sorted(tokens, key=len, reverse=True)[:_MAX_QUERY_TOKENS]
        clauses.append(
            "(" + " OR ".join("m.content LIKE ? ESCAPE '\\'" for _ in tokens) + ")"
        )
        for token in tokens:
            escaped = token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            parameters.append(f"%{escaped}%")
    candidates = list(
        connection.execute(
            "SELECT m.id,m.event_id,m.content,m.created_at "
            "FROM messages m JOIN events e ON e.id=m.event_id WHERE "
            + " AND ".join(clauses)
            + " ORDER BY m.created_at DESC,m.id DESC LIMIT ?",
            [*parameters, _MAX_CANDIDATES],
        )
    )
    query_tokens = set(tokens)

    def rank(row: sqlite3.Row) -> tuple[float, str]:
        content_tokens = set(_search_tokens(row["content"]))
        relevance = len(query_tokens & content_tokens) / max(1, len(query_tokens))
        created = datetime.fromisoformat(row["created_at"])
        if created.tzinfo is None:
            created = created.replace(tzinfo=now.tzinfo)
        age_days = max(0.0, (now - created).total_seconds() / 86_400)
        recency = math.exp(-age_days / 365)
        return (0.8 * relevance + 0.2 * recency, row["created_at"])

    ranked = sorted(candidates, key=rank, reverse=True)
    selected: list[dict[str, Any]] = []
    used_characters = 0
    excerpt_limit = max(1, min(1200, max(1, (max_characters - 128) // 2)))
    for row in ranked:
        assistant = connection.execute(
            "SELECT content FROM messages WHERE event_id=? AND conversation_id=? "
            "AND role='assistant' AND deleted_at IS NULL ORDER BY created_at DESC,id DESC LIMIT 1",
            (row["event_id"], conversation_id),
        ).fetchone()
        item = {
            "source_event_id": row["event_id"],
            "created_at": row["created_at"],
            "user_excerpt": row["content"][:excerpt_limit],
            "assistant_excerpt": (
                assistant["content"][:excerpt_limit] if assistant is not None else ""
            ),
            "truncated": len(row["content"]) > excerpt_limit
            or (assistant is not None and len(assistant["content"]) > excerpt_limit),
        }
        size = sum(len(str(value)) for value in item.values())
        if used_characters + size > max_characters:
            continue
        selected.append(item)
        used_characters += size
        if len(selected) >= max_hits:
            break
    return selected
