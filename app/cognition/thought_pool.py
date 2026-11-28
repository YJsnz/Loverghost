from __future__ import annotations

from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from app.memory.store import utc_text


class Thought(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    id: str
    kind: Literal['question','reflection','exploration']
    status: Literal['open','prepared','paused','cancelled']
    source_memory_id: str | None
    source_world_id: str | None
    source_revision: int = Field(ge=1)
    priority: float = Field(ge=0,le=1)
    note: str = Field(max_length=500)
    next_activation_at: str
    expires_at: str
    created_at: str
    updated_at: str


def synchronize_thoughts(connection, *, now: datetime) -> int:
    """Called inside the cognition transaction. Never copies private source text."""
    timestamp = utc_text(now)
    # Withdraw derived notes/associations immediately when their source ceases to be valid.
    connection.execute(
        "DELETE FROM thought_pool WHERE "
        "(source_memory_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM memories m "
        "WHERE m.id=source_memory_id AND m.status='active' AND m.revision=source_revision "
        "AND (m.expires_at IS NULL OR m.expires_at>?) AND (m.valid_to IS NULL OR m.valid_to>?))) OR "
        "(source_world_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM world_events w "
        "WHERE w.id=source_world_id AND w.status IN ('planned','ongoing','unknown') AND w.revision=source_revision))",
        (timestamp,timestamp))
    connection.execute("UPDATE thought_pool SET status='cancelled',updated_at=? "
                       "WHERE expires_at<=? AND status!='cancelled'", (timestamp,timestamp))
    connection.execute("DELETE FROM thought_associations WHERE memory_id IN "
                       "(SELECT id FROM memories WHERE status!='active' OR expires_at<=? OR valid_to<=?)",
                       (timestamp,timestamp))
    sources = []
    for row in connection.execute(
        "SELECT id,revision,type FROM memories WHERE status='active' "
        "AND type IN ('goal','profile') AND explicit=1 "
        "AND (expires_at IS NULL OR expires_at>?) AND (valid_to IS NULL OR valid_to>?) "
        "ORDER BY importance DESC,id LIMIT 32", (timestamp,timestamp)):
        sources.append(('memory',row['id'],row['revision'],'reflection',0.5))
    for row in connection.execute(
        "SELECT id,revision,time_precision FROM world_events "
        "WHERE status IN ('planned','ongoing','unknown') ORDER BY updated_at DESC,id LIMIT 32"):
        sources.append(('world',row['id'],row['revision'],
                        'question' if row['time_precision']=='unknown' else 'reflection',0.6))
    created = 0
    for source, source_id, revision, kind, priority in sources:
        identity = str(uuid5(NAMESPACE_URL,f'loverghost:thought:{source}:{source_id}:{revision}'))
        created += connection.execute(
            "INSERT OR IGNORE INTO thought_pool VALUES (?,?, 'open',?,?,?,?,?,?,?,?,?)",
            (identity,kind,source_id if source=='memory' else None,
             source_id if source=='world' else None,revision,priority,
             '核对关联资料与尚待确认的信息；不推断现实进展。',timestamp,
             utc_text(now+timedelta(days=7)),timestamp,timestamp)).rowcount
    return created


def list_thoughts(connection, *, now: datetime) -> list[dict]:
    # Read-time source verification also prevents stale/deleted facts in paused engines.
    rows = connection.execute(
        "SELECT t.* FROM thought_pool t WHERE t.expires_at>? AND ("
        "EXISTS (SELECT 1 FROM memories m WHERE m.id=t.source_memory_id AND m.status='active' "
        "AND m.revision=t.source_revision AND (m.expires_at IS NULL OR m.expires_at>?) "
        "AND (m.valid_to IS NULL OR m.valid_to>?)) OR "
        "EXISTS (SELECT 1 FROM world_events w WHERE w.id=t.source_world_id "
        "AND w.revision=t.source_revision AND w.status IN ('planned','ongoing','unknown'))) "
        "ORDER BY t.priority DESC,t.created_at,t.id LIMIT 64",
        (utc_text(now),utc_text(now),utc_text(now)))
    return [Thought.model_validate(dict(row)).model_dump() for row in rows]
