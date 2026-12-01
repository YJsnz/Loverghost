from __future__ import annotations

import json
from datetime import timedelta
from uuid import uuid5, UUID
from app.memory.store import utc_text
from app.autonomy.intentions import _time_segment
from app.autonomy.preferences import current_profile_revision
from app.cognition.research import validate_research_share_text


def prepare_research_shares(
    connection,
    *,
    now,
    enabled,
    allowed_categories,
    timezone_name,
    channel=None,
    research_id: str | None = None,
    expected_profile_revision: int | None = None,
):
    if not enabled:
        return 0
    connection.execute('BEGIN IMMEDIATE')
    try:
        if (expected_profile_revision is not None
                and current_profile_revision(connection) != expected_profile_revision):
            connection.rollback()
            return 0
        if research_id is None:
            rows=connection.execute("SELECT r.*,s.tool_run_id,i.status AS intention_status FROM cognitive_research r JOIN public_sources s ON s.id=r.source_id "
                "JOIN thought_pool t ON t.id=r.thought_id JOIN tool_runs u ON u.id=s.tool_run_id "
                "JOIN intentions i ON i.id=r.intention_id WHERE r.status='completed' AND i.status='ready' "
                "AND t.status IN ('open','prepared') AND t.expires_at>? AND u.status='succeeded' "
                "ORDER BY r.created_at,r.id LIMIT 8",(utc_text(now),)).fetchall()
        else:
            rows=connection.execute("SELECT r.*,s.tool_run_id,i.status AS intention_status FROM cognitive_research r JOIN public_sources s ON s.id=r.source_id "
                "JOIN thought_pool t ON t.id=r.thought_id JOIN tool_runs u ON u.id=s.tool_run_id "
                "LEFT JOIN intentions i ON i.id=r.intention_id WHERE r.id=? AND r.status='completed' "
                "AND r.intention_id IS NULL AND t.status IN ('open','prepared') AND t.expires_at>? "
                "AND u.status='succeeded'",(research_id,utc_text(now))).fetchall()
        created=0
        for row in rows:
            result=json.loads(row['result_json'])
            if result['next_action']!='share':
                continue
            if 'share_text' in result:
                try:
                    share_text=validate_research_share_text(
                        result['share_text'], summary=result.get('summary','')
                    )
                except (TypeError, ValueError):
                    continue
            else:
                # Keep already-completed pre-upgrade research readable without rewriting history.
                share_text='我读了获准的资料，有一点进展：'+result['summary']
                if result['open_questions']:
                    share_text+=' 还没解决的问题：'+result['open_questions'][0]
            intention_id=str(uuid5(UUID(row['id']),'share-intention'))
            action_id=str(uuid5(UUID(row['id']),'share-action'))
            expiry=utc_text(now+timedelta(days=1))
            context=_time_segment(now,timezone_name)
            auto_authorized=(
                research_id is not None
                and 'cognitive_share' in allowed_categories
                and channel is not None
            )
            user_approved=row['intention_id'] is not None and row['intention_status']=='ready'
            authorized=auto_authorized or (user_approved and channel is not None and 'cognitive_share' in allowed_categories)
            scope=json.dumps({'kind':'research_share','research_id':row['id']})
            connection.execute("INSERT OR IGNORE INTO intentions(id,title,origin,goal,scope_json,priority,status,evidence_json,created_at,updated_at) "
                "VALUES (?, '分享有来源的研究进展','cognition','分享资料结论并明确未解决问题',?,2,?,?,?,?)",
                (intention_id,scope,'waiting' if authorized else 'proposed',json.dumps([row['tool_run_id']]),utc_text(now),utc_text(now)))
            if authorized:
                connection.execute("UPDATE intentions SET status='waiting',updated_at=? WHERE id=? AND status IN ('ready','proposed')",(utc_text(now),intention_id))
            connection.execute('UPDATE cognitive_research SET intention_id=? WHERE id=?',(intention_id,row['id']))
            if authorized and channel:
                decision={'category':'cognitive_share','time_segment':context,'goal_executed':False,'message_sent':False,
                          'outcome':'queued_for_policy_review'}
                connection.execute("INSERT OR IGNORE INTO actions(id,intention_id,kind,score,reason_code,evidence_json,decision_json,status,expires_at,created_at) "
                    "VALUES (?,?,'notify',0.5,'research_evidence_available',?,?,'pending',?,?)",
                    (action_id,intention_id,json.dumps([row['tool_run_id']]),json.dumps(decision),expiry,utc_text(now)))
                text=('[Mock 演练] ' if result.get('model_provider')=='mock' else '')+share_text
                payload=json.dumps({'category':'cognitive_share','text':text},ensure_ascii=False)
                connection.execute("INSERT OR IGNORE INTO outbox(id,action_id,channel,target_ref,payload_json,status,expires_at,created_at,updated_at) "
                    "VALUES (?,?,?,?,?,'pending',?,?,?)",(str(uuid5(UUID(row['id']),'outbox')),action_id,channel,
                    'owner' if channel=='personal_wechat' else 'primary',payload,expiry,utc_text(now),utc_text(now)))
            created+=1
        connection.commit()
        return created
    except Exception:
        connection.rollback()
        raise
