from __future__ import annotations

import json
from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

from app.memory.store import utc_text
from app.autonomy.preferences import current_profile_revision


def _care_followup_times(event, now: datetime) -> tuple[str, str] | None:
    if event['status'] not in ('planned', 'ongoing') or event['time_precision'] != 'date' or not event['start_at']:
        return None
    local_now = now.astimezone(ZoneInfo(event['timezone']))
    day = datetime.fromisoformat(event['start_at']).date()
    if not 0 <= (day - local_now.date()).days <= 2:
        return None
    due = datetime.combine(day, datetime.min.time(), ZoneInfo(event['timezone'])) + timedelta(hours=9)
    expiry = due + timedelta(hours=13)
    if expiry <= now:
        return None
    return utc_text(due), utc_text(expiry)


def refresh_motivated_intentions(connection, *, now: datetime, enabled: bool,
                                 allowed_categories: tuple[str, ...],
                                 expected_profile_revision: int | None = None) -> int:
    """Evidence-based care drive. No model calls, inferred emotions or external sends."""
    if not enabled:
        return 0
    timestamp = utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        if (expected_profile_revision is not None
                and current_profile_revision(connection) != expected_profile_revision):
            connection.rollback()
            return 0
        events = connection.execute("SELECT * FROM world_events").fetchall()
        current = {row['id']: row for row in events}
        prior = connection.execute(
            "SELECT id,scope_json,status FROM intentions WHERE origin='motivation.care' "
            "AND status IN ('proposed','ready','waiting','blocked')"
        ).fetchall()
        followup_authorized = {'world_followup', 'intention_reminder'}.issubset(allowed_categories)
        for intention in prior:
            scope = json.loads(intention['scope_json'])
            event = current.get(scope['world_event_id'])
            if event is None or event['revision'] != scope['world_revision'] or event['status'] not in ('planned','ongoing'):
                connection.execute("UPDATE intentions SET status='cancelled',next_run_at=NULL,"
                                   "revision=revision+1,updated_at=? WHERE id=?", (timestamp,intention['id']))
                connection.execute("UPDATE outbox SET status='cancelled',updated_at=? WHERE status='pending' "
                                   "AND action_id IN (SELECT id FROM actions WHERE intention_id=?)",
                                   (timestamp,intention['id']))
            elif intention['status'] == 'ready' and not followup_authorized:
                connection.execute(
                    "UPDATE intentions SET status='proposed',next_run_at=NULL,revision=revision+1,updated_at=? "
                    "WHERE id=? AND status='ready'",
                    (timestamp, intention['id']),
                )
            elif intention['status'] == 'proposed' and followup_authorized:
                schedule = _care_followup_times(event, now)
                if schedule is not None:
                    due_at, expires_at = schedule
                    connection.execute(
                        "UPDATE intentions SET status='ready',due_at=?,next_run_at=?,expires_at=?,"
                        "revision=revision+1,updated_at=? WHERE id=? AND status='proposed'",
                        (due_at, due_at, expires_at, timestamp, intention['id']),
                    )
        created = 0
        for event in events:
            schedule = _care_followup_times(event, now)
            if schedule is None:
                continue
            identity = str(uuid5(NAMESPACE_URL, f"loverghost:care:{event['id']}:{event['revision']}"))
            due_at, expires_at = schedule
            scope = {'kind':'local_reminder','drive':'care','world_event_id':event['id'],
                     'world_revision':event['revision'],'reason_code':'upcoming_explicit_event'}
            ready = followup_authorized
            cursor = connection.execute(
                "INSERT OR IGNORE INTO intentions(id,title,origin,goal,scope_json,priority,status,due_at,"
                "next_run_at,expires_at,evidence_json,created_at,updated_at) VALUES (?,?, 'motivation.care',?,?,?,?,?,?,?,?,?,?)",
                (identity,'关心近期安排','询问已登记安排是否需要准备，不推断完成或情绪',
                 json.dumps(scope,ensure_ascii=False),2,'ready' if ready else 'proposed',due_at,
                 due_at,expires_at,json.dumps([event['id']]),timestamp,timestamp))
            if cursor.rowcount:
                created += 1
                connection.execute("INSERT OR IGNORE INTO dependencies(parent_type,parent_id,child_type,child_id) "
                                   "VALUES ('world_event',?,'intention',?)", (event['id'],identity))
        connection.commit()
        return created
    except Exception:
        connection.rollback()
        raise
