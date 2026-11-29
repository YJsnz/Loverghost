from __future__ import annotations

import json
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
    source_research_id: str | None = None
    evidence_ids: list[str] = Field(default_factory=list, max_length=3)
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
            "INSERT OR IGNORE INTO thought_pool(id,kind,status,source_memory_id,source_world_id,"
            "source_revision,priority,note,next_activation_at,expires_at,created_at,updated_at) "
            "VALUES (?,?, 'open',?,?,?,?,?,?,?,?,?)",
            (identity,kind,source_id if source=='memory' else None,
             source_id if source=='world' else None,revision,priority,
             '核对关联资料与尚待确认的信息；不推断现实进展。',timestamp,
             utc_text(now+timedelta(days=7)),timestamp,timestamp)).rowcount
    return created


def materialize_research_questions(connection, *, research_id: str, now: datetime) -> int:
    """Persist validated, evidence-linked questions from a completed public-source read."""
    row = connection.execute(
        "SELECT r.id,r.result_json,s.tool_run_id,p.source_memory_id,p.source_world_id,"
        "p.source_revision,p.priority,p.expires_at,p.status AS parent_status "
        "FROM cognitive_research r JOIN public_sources s ON s.id=r.source_id "
        "JOIN tool_runs u ON u.id=s.tool_run_id "
        "JOIN thought_pool p ON p.id=r.thought_id "
        "WHERE r.id=? AND r.status='completed' AND u.status='succeeded'",
        (research_id,),
    ).fetchone()
    if row is None or row['parent_status'] not in {'open', 'prepared'}:
        return 0

    # Recheck lineage instead of trusting that completion was always written by
    # the current ResearchWorker version.
    if row['source_memory_id'] is not None:
        source = connection.execute(
            "SELECT 1 FROM memories WHERE id=? AND status='active' AND revision=? "
            "AND (expires_at IS NULL OR expires_at>?) AND (valid_to IS NULL OR valid_to>?)",
            (row['source_memory_id'], row['source_revision'], utc_text(now), utc_text(now)),
        ).fetchone()
    else:
        source = connection.execute(
            "SELECT 1 FROM world_events WHERE id=? AND revision=? "
            "AND status IN ('planned','ongoing','unknown')",
            (row['source_world_id'], row['source_revision']),
        ).fetchone()
    if source is None:
        return 0

    try:
        conclusion = json.loads(row['result_json'])
    except (TypeError, ValueError):
        return 0
    if not isinstance(conclusion, dict):
        return 0
    summary = conclusion.get('summary')
    evidence_ids = conclusion.get('evidence_ids')
    questions = conclusion.get('open_questions')
    if (
        not isinstance(summary, str)
        or not summary.strip()
        or len(summary) > 800
        or conclusion.get('next_action') not in {'wait', 'research', 'share'}
        or not isinstance(evidence_ids, list)
        or evidence_ids != [row['tool_run_id']]
        or not isinstance(questions, list)
        or len(questions) > 3
    ):
        return 0
    if any(not isinstance(question, str) or not question.strip() or len(question) > 240
           for question in questions):
        return 0

    parent_expiry = datetime.fromisoformat(row['expires_at'])
    expires_at = min(parent_expiry, now + timedelta(days=7))
    if expires_at <= now:
        return 0

    created = 0
    for index, question in enumerate(questions):
        question = question.strip()
        identity = str(uuid5(NAMESPACE_URL, f'loverghost:research-question:{research_id}:{index}:{question}'))
        created += connection.execute(
            "INSERT OR IGNORE INTO thought_pool(id,kind,status,source_memory_id,source_world_id,"
            "source_revision,priority,note,next_activation_at,expires_at,created_at,updated_at,"
            "source_research_id,evidence_ids_json) VALUES (?,'question','open',?,?,?,?,?,?,?,?,?,?,?)",
            (identity,row['source_memory_id'],row['source_world_id'],row['source_revision'],
             min(0.75,max(0.1,row['priority']*0.75)),question,
             utc_text(now+timedelta(minutes=15)),utc_text(expires_at),utc_text(now),utc_text(now),
             research_id,json.dumps(evidence_ids,ensure_ascii=False,separators=(',',':'))),
        ).rowcount
    return created


def list_thoughts(connection, *, now: datetime) -> list[dict]:
    # Read-time source verification also prevents stale/deleted facts in paused engines.
    columns = {row['name'] for row in connection.execute('PRAGMA table_info(thought_pool)')}
    research_filter = ""
    parameters = [utc_text(now),utc_text(now),utc_text(now)]
    if {'source_research_id','evidence_ids_json'} <= columns:
        research_filter = (
            "AND (t.source_research_id IS NULL OR EXISTS ("
            "SELECT 1 FROM cognitive_research r JOIN public_sources s ON s.id=r.source_id "
            "JOIN tool_runs u ON u.id=s.tool_run_id JOIN thought_pool p ON p.id=r.thought_id "
            "WHERE r.id=t.source_research_id AND r.status='completed' AND u.status='succeeded' "
            "AND p.status IN ('open','prepared') AND p.expires_at>? "
            "AND json_valid(r.result_json) AND json_array_length(r.result_json,'$.evidence_ids')=1 "
            "AND json_extract(r.result_json,'$.evidence_ids[0]')=s.tool_run_id "
            "AND t.evidence_ids_json=json_array(s.tool_run_id))) "
        )
        parameters.append(utc_text(now))
    rows = connection.execute(
        "SELECT t.* FROM thought_pool t WHERE t.expires_at>? AND ("
        "EXISTS (SELECT 1 FROM memories m WHERE m.id=t.source_memory_id AND m.status='active' "
        "AND m.revision=t.source_revision AND (m.expires_at IS NULL OR m.expires_at>?) "
        "AND (m.valid_to IS NULL OR m.valid_to>?)) OR "
        "EXISTS (SELECT 1 FROM world_events w WHERE w.id=t.source_world_id "
        "AND w.revision=t.source_revision AND w.status IN ('planned','ongoing','unknown'))) "
        + research_filter +
        "ORDER BY t.priority DESC,t.created_at,t.id LIMIT 64",
        parameters)
    thoughts = []
    for row in rows:
        value = dict(row)
        try:
            value['evidence_ids'] = json.loads(value.pop('evidence_ids_json', '[]'))
            value.setdefault('source_research_id', None)
            thoughts.append(Thought.model_validate(value).model_dump())
        except (TypeError, ValueError):
            continue
    return thoughts
