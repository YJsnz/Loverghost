from __future__ import annotations

import json


def learn_explicit_feedback(connection):
    """Context/category posterior; no silence samples and no random exploration of users."""
    connection.execute('BEGIN IMMEDIATE')
    try:
        rows=connection.execute("SELECT f.id,f.kind,a.decision_json,a.kind AS action_kind FROM feedback f "
            "JOIN actions a ON a.id=f.action_id LEFT JOIN cognitive_feedback_cursor c ON c.feedback_id=f.id "
            "WHERE c.feedback_id IS NULL ORDER BY f.created_at,f.id LIMIT 100").fetchall()
        for row in rows:
            decision=json.loads(row['decision_json'])
            context=decision.get('time_segment','unknown')
            action=decision.get('category',row['action_kind'])
            positive=1.0 if row['kind']=='helpful' else 0.0
            negative={'helpful':0.0,'irrelevant':0.5,'disturbing':1.0,'stop':1.0}[row['kind']]
            connection.execute("INSERT INTO cognitive_policy VALUES (?,?,?,?,1) ON CONFLICT(context,action) DO UPDATE SET "
                "positive=positive+excluded.positive-1,negative=negative+excluded.negative-1,samples=samples+1",
                (context,action,1+positive,1+negative))
            connection.execute('INSERT INTO cognitive_feedback_cursor VALUES (?)',(row['id'],))
        connection.commit()
        return len(rows)
    except Exception:
        connection.rollback()
        raise


def choose_behavior(connection, *, candidates: dict[str,float], context: str, busy: bool=False) -> str:
    """Permission gates precede competition. Adaptation is bounded and deterministic."""
    scores={'wait':0.5}
    for action,base in candidates.items():
        if busy and action=='cognitive_share':
            continue
        row=connection.execute('SELECT * FROM cognitive_policy WHERE context=? AND action=?',(context,action)).fetchone()
        adjustment=0.0
        if row and row['samples']>=10:
            adjustment=max(-0.1,min(0.1,(row['positive']/(row['positive']+row['negative'])-0.5)*0.2))
        scores[action]=max(0.0,min(1.0,base+adjustment))
    return max(scores,key=lambda action:(scores[action],action=='wait',action))


def offline_policy_report(samples: list[dict]) -> dict:
    """Only explicit labeled evaluation scenarios; no invented improvement claims."""
    if not samples:
        return {'samples':0,'status':'insufficient_data'}
    baseline=sum(row['baseline']==row['preferred'] for row in samples)
    policy=sum(row['selected']==row['preferred'] for row in samples)
    return {'samples':len(samples),'baseline_matches':baseline,'policy_matches':policy,
            'status':'offline_only','production_improvement_verified':False}
