from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.cognition.research import approve_research
from app.cognition.topics import profile_topic_for_thought
from app.memory.store import utc_text


def queue_interest_discovery(
    connection,
    *,
    thoughts: list[dict],
    now: datetime,
    timezone_name: str,
    max_tasks_daily: int,
) -> str | None:
    """Queue at most one bounded public-source exploration from a confirmed interest."""
    if max_tasks_daily <= 0:
        return None
    local_now = now.astimezone(ZoneInfo(timezone_name))
    local_start = datetime.combine(local_now.date(), time.min, local_now.tzinfo)
    start = utc_text(local_start.astimezone(timezone.utc))
    # Construct the next local midnight to handle timezone offset changes.
    end = utc_text((local_start + timedelta(days=1)).astimezone(timezone.utc))
    today_count = connection.execute(
        "SELECT count(*) FROM cognitive_research WHERE source_mode='discover' AND depth=0 "
        "AND created_at>=? AND created_at<?",
        (start, end),
    ).fetchone()[0]
    if today_count >= min(1, max_tasks_daily):
        return None
    active_count = connection.execute(
        "SELECT count(*) FROM cognitive_research WHERE status IN ('queued','reading','thinking')"
    ).fetchone()[0]
    if active_count:
        return None

    for thought in thoughts:
        if thought["status"] not in {"open", "prepared"}:
            continue
        if connection.execute(
            "SELECT 1 FROM cognitive_research WHERE thought_id=? LIMIT 1",
            (thought["id"],),
        ).fetchone():
            continue
        topic = profile_topic_for_thought(connection, thought=thought, now=now)
        if topic is None:
            continue
        question = (
            f"围绕“{topic['topic']}”查找可信的公开资料，整理一个值得继续讨论的新发现。"
        )
        return approve_research(
            connection,
            thought_id=thought["id"],
            question=question,
            urls=[],
            source_mode="discover",
            idempotency_key=f"self-study:{thought['id']}",
            now=now,
        )
    return None
