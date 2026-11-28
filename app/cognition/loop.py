from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from app.cognition.drives import advance_drives, save_drives
from app.cognition.thought_pool import list_thoughts, synchronize_thoughts
from app.autonomy.preferences import current_profile_revision
from app.memory.store import _search_tokens, utc_text


def cognitive_tick(
    connection,
    *,
    now: datetime,
    enabled: bool,
    expected_profile_revision: int | None = None,
) -> dict:
    """L0/L1 and one bounded local activity; never calls a provider or sends a message."""
    if not enabled:
        return {'action':'wait','reason_code':'cognition_disabled'}
    connection.execute('BEGIN IMMEDIATE')
    try:
        if (
            expected_profile_revision is not None
            and current_profile_revision(connection) != expected_profile_revision
        ):
            connection.rollback()
            return {'action': 'wait', 'reason_code': 'autonomy_policy_changed'}
        created = synchronize_thoughts(connection,now=now)
        thoughts = list_thoughts(connection,now=now)
        candidates = [t for t in thoughts if t['status']=='open' and t['next_activation_at']<=utc_text(now)]
        drives = advance_drives(connection,now=now,novelty=created,open_count=len(candidates))
        result = {'action':'wait','reason_code':'no_actionable_thought'}
        if candidates and drives.energy>=0.1:
            thought = max(candidates,key=lambda t:(t['priority']+drives.goal*0.2,t['id']))
            source = connection.execute('SELECT subject,predicate,object_json FROM memories WHERE id=?',
                                        (thought['source_memory_id'],)).fetchone()
            if source is None:
                source = connection.execute('SELECT title FROM world_events WHERE id=?',
                                            (thought['source_world_id'],)).fetchone()
            tokens = set(_search_tokens(' '.join(str(value) for value in source))) if source else set()
            matches = []
            for memory in connection.execute(
                "SELECT id,subject,predicate,object_json FROM memories WHERE status='active' "
                "AND (expires_at IS NULL OR expires_at>?) AND (valid_to IS NULL OR valid_to>?) "
                "AND id!=coalesce(?, '') ORDER BY importance DESC,id LIMIT 200",
                (utc_text(now),utc_text(now),thought['source_memory_id'])):
                other = set(_search_tokens(' '.join(str(memory[k]) for k in ('subject','predicate','object_json'))))
                overlap = tokens & other
                if len(overlap)>=2:
                    matches.append((len(overlap)/max(1,len(tokens|other)),memory['id']))
            for activation,memory_id in sorted(matches,reverse=True)[:4]:
                connection.execute('INSERT OR REPLACE INTO thought_associations VALUES (?,?,?)',
                                   (thought['id'],memory_id,activation))
            result = {'action':'associate' if matches else 'reflect',
                      'reason_code':'local_association_prepared' if matches else 'awaiting_new_evidence',
                      'thought_id':thought['id']}
            connection.execute("UPDATE thought_pool SET status='prepared',note=?,updated_at=? WHERE id=?",
                               ('已检查本地关联；需要新证据或人工确认后继续。',utc_text(now),thought['id']))
            drives.energy=max(0.0,drives.energy-0.05)
            drives.curiosity=max(0.0,drives.curiosity-0.03)
            drives.reflection=max(0.0,drives.reflection-0.05)
            connection.execute('INSERT INTO cognitive_decisions VALUES (?,?,?,?,?)',
                               (str(uuid4()),thought['id'],result['action'],result['reason_code'],utc_text(now)))
        # Empty ticks do not create unlimited wait logs or repeated model thoughts.
        save_drives(connection,drives,now=now)
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise
