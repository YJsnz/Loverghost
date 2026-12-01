from __future__ import annotations

import json
from datetime import datetime
from uuid import NAMESPACE_URL, uuid4, uuid5

from app.autonomy.intentions import _time_segment
from app.cognition.policy import choose_behavior
from app.cognition.drives import advance_drives, save_drives
from app.cognition.thought_pool import list_thoughts, synchronize_thoughts
from app.autonomy.preferences import current_profile_revision
from app.growth.learning import select_learning_task
from app.memory.store import _search_tokens, utc_text
from app.cognition.topics import profile_topic_for_thought
from app.cognition.discovery import queue_interest_discovery


def cognitive_tick(
    connection,
    *,
    now: datetime,
    enabled: bool,
    expected_profile_revision: int | None = None,
    research_allowed: bool = False,
    research_discovery_allowed: bool = False,
    research_max_tasks_daily: int = 0,
    learning_allowed: bool = False,
    learning_max_tasks_daily: int = 0,
    learning_budget_micro: int = 0,
    world_followup_allowed: bool = False,
    topic_share_allowed: bool = False,
    timezone_name: str = "Asia/Shanghai",
) -> dict:
    """Choose one authorized local cognitive, learning, research, share, or reminder action."""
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
        actionable_thoughts = [
            thought for thought in thoughts
            if thought['status'] == 'open' and thought['next_activation_at'] <= utc_text(now)
        ]
        drives = advance_drives(
            connection, now=now, novelty=created, open_count=len(actionable_thoughts)
        )
        if research_allowed and research_discovery_allowed and drives.energy >= 0.1:
            queue_interest_discovery(
                connection,
                thoughts=thoughts,
                now=now,
                timezone_name=timezone_name,
                max_tasks_daily=research_max_tasks_daily,
            )

        thought = (
            max(actionable_thoughts, key=lambda item: (item['priority'] + drives.goal * 0.2, item['id']))
            if actionable_thoughts
            else None
        )
        matches = []
        if thought is not None and drives.energy >= 0.1:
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

        research_job = None
        if research_allowed and drives.energy >= 0.1:
            resumable_thought_ids = {
                item['id'] for item in thoughts if item['status'] in {'open', 'prepared'}
            }
            for row in connection.execute(
                "SELECT id,thought_id,created_at FROM cognitive_research "
                "WHERE status='queued' ORDER BY created_at,id LIMIT 16"
            ):
                if row['thought_id'] in resumable_thought_ids:
                    research_job = dict(row)
                    break

        share_job = None
        for row in connection.execute(
            "SELECT r.id,r.thought_id,r.result_json,t.priority FROM cognitive_research r "
            "JOIN thought_pool t ON t.id=r.thought_id "
            "JOIN public_sources s ON s.id=r.source_id "
            "JOIN tool_runs u ON u.id=s.tool_run_id "
            "WHERE r.status='completed' AND r.intention_id IS NULL "
            "AND t.status IN ('open','prepared') AND t.expires_at>? AND u.status='succeeded' "
            "ORDER BY r.updated_at,r.id LIMIT 16",
            (utc_text(now),),
        ):
            try:
                conclusion = json.loads(row['result_json'])
            except (TypeError, ValueError):
                continue
            if conclusion.get('next_action') == 'share' and conclusion.get('evidence_ids'):
                share_job = dict(row)
                break

        topic_job = None
        if topic_share_allowed and drives.energy >= 0.1:
            for candidate_thought in actionable_thoughts:
                already_selected = connection.execute(
                    "SELECT 1 FROM cognitive_decisions WHERE thought_id=? AND action='share' "
                    "AND reason_code='explicit_profile_topic_selected' LIMIT 1",
                    (candidate_thought['id'],),
                ).fetchone()
                if already_selected:
                    continue
                topic_job = profile_topic_for_thought(
                    connection, thought=candidate_thought, now=now
                )
                if topic_job is not None:
                    break

        due_intentions = list(connection.execute(
            "SELECT id,priority,next_run_at,origin FROM intentions WHERE status='ready' "
            "AND next_run_at IS NOT NULL AND next_run_at<=? "
            "AND (expires_at IS NULL OR expires_at>?) "
            "ORDER BY priority DESC,next_run_at,id LIMIT 100",
            (utc_text(now), utc_text(now)),
        ))
        due_intention = next(
            (row for row in due_intentions if row['origin'] != 'motivation.care'), None
        )
        due_world_followup = (
            next((row for row in due_intentions if row['origin'] == 'motivation.care'), None)
            if world_followup_allowed
            else None
        )

        learning_task = None
        if learning_allowed and learning_max_tasks_daily > 0 and drives.energy >= 0.1:
            learning_task, _available_learning_budget = select_learning_task(
                connection,
                now=now,
                timezone_name=timezone_name,
                max_tasks_daily=learning_max_tasks_daily,
                daily_budget_micro=learning_budget_micro,
            )

        candidate_scores = {'wait': 0.5}
        if thought is not None and drives.energy >= 0.1:
            priority = float(thought['priority'])
            candidate_scores['reflect'] = (
                0.42 + 0.18 * priority + 0.20 * drives.reflection
                + 0.10 * drives.goal + 0.05 * drives.energy
            )
            if matches:
                association_strength = max(item[0] for item in matches)
                candidate_scores['associate'] = (
                    0.40 + 0.27 * drives.curiosity + 0.19 * drives.learning
                    + 0.20 * association_strength
                )
        if research_job is not None:
            created_at = datetime.fromisoformat(research_job['created_at'])
            age_hours = max(0.0, (now - created_at).total_seconds() / 3600)
            candidate_scores['research'] = (
                0.54 + 0.16 * drives.learning + 0.12 * drives.curiosity
                + 0.10 * min(1.0, age_hours / 24)
                + 0.08 * float(next(
                    (item['priority'] for item in thoughts if item['id'] == research_job['thought_id']),
                    0.0,
                ))
            )
        if share_job is not None and drives.energy >= 0.1:
            candidate_scores['cognitive_share'] = (
                0.43 + 0.22 * drives.social + 0.18 * drives.goal
                + 0.10 * float(share_job['priority']) + 0.08 * drives.energy
            )
        selected_topic_share = False
        if topic_job is not None:
            topic_score = (
                0.40 + 0.22 * drives.social + 0.16 * drives.curiosity
                + 0.12 * float(topic_job['priority']) + 0.08 * drives.energy
            )
            if topic_score > candidate_scores.get('cognitive_share', -1.0):
                candidate_scores['cognitive_share'] = topic_score
                selected_topic_share = True
        if due_intention is not None and drives.energy >= 0.1:
            overdue_hours = max(
                0.0,
                (now - datetime.fromisoformat(due_intention['next_run_at'])).total_seconds() / 3600,
            )
            candidate_scores['intention_reminder'] = (
                0.55 + 0.07 * min(5, max(0, int(due_intention['priority'])))
                + 0.12 * min(1.0, overdue_hours / 24)
                + 0.10 * drives.goal + 0.05 * drives.energy
            )
        if due_world_followup is not None and drives.energy >= 0.1:
            overdue_hours = max(
                0.0,
                (now - datetime.fromisoformat(due_world_followup['next_run_at'])).total_seconds() / 3600,
            )
            candidate_scores['world_followup'] = (
                0.48 + 0.07 * min(5, max(0, int(due_world_followup['priority'])))
                + 0.10 * min(1.0, overdue_hours / 24)
                + 0.12 * drives.social + 0.08 * drives.goal + 0.05 * drives.energy
            )
        if learning_task is not None:
            candidate_scores['learning_practice'] = (
                0.38 + 0.28 * drives.learning + 0.16 * drives.goal
                + 0.10 * float(learning_task['selected_score']) + 0.08 * drives.energy
            )

        selected = choose_behavior(
            connection,
            candidates={key: value for key, value in candidate_scores.items() if key != 'wait'},
            context=_time_segment(now, timezone_name),
        )
        result = {'action': 'wait', 'reason_code': 'no_actionable_candidate'}
        if selected == 'research' and research_job is not None:
            decision_id = str(uuid5(
                NAMESPACE_URL, f"loverghost:cognitive-decision:research:{research_job['id']}"
            ))
            connection.execute(
                "INSERT OR IGNORE INTO cognitive_decisions(id,thought_id,action,reason_code,created_at) "
                "VALUES (?,?, 'research','research_task_selected_by_competition',?)",
                (decision_id, research_job['thought_id'], utc_text(now)),
            )
            result = {
                'action': 'research',
                'reason_code': 'research_task_selected_by_competition',
                'thought_id': research_job['thought_id'],
                'research_id': research_job['id'],
            }
            drives.learning = max(0.0, drives.learning - 0.03)
        elif selected == 'cognitive_share' and selected_topic_share and topic_job is not None:
            decision_id = str(uuid5(
                NAMESPACE_URL,
                f"loverghost:cognitive-decision:profile-topic:{topic_job['thought_id']}",
            ))
            connection.execute(
                "INSERT OR IGNORE INTO cognitive_decisions(id,thought_id,action,reason_code,created_at) "
                "VALUES (?,?, 'share','explicit_profile_topic_selected',?)",
                (decision_id, topic_job['thought_id'], utc_text(now)),
            )
            connection.execute(
                "UPDATE thought_pool SET status='prepared',note=?,updated_at=? WHERE id=? AND status='open'",
                (
                    '已基于明确确认的普通兴趣准备一次讨论话题；不会读取敏感记忆或猜测近期状态。',
                    utc_text(now), topic_job['thought_id'],
                ),
            )
            result = {
                'action': 'share',
                'reason_code': 'explicit_profile_topic_selected',
                'thought_id': topic_job['thought_id'],
                'memory_id': topic_job['memory_id'],
            }
            drives.social = max(0.0, drives.social - 0.05)
        elif selected == 'cognitive_share' and share_job is not None:
            decision_id = str(uuid5(
                NAMESPACE_URL, f"loverghost:cognitive-decision:share:{share_job['id']}"
            ))
            connection.execute(
                "INSERT OR IGNORE INTO cognitive_decisions(id,thought_id,action,reason_code,created_at) "
                "VALUES (?,?, 'share','evidence_backed_share_selected',?)",
                (decision_id, share_job['thought_id'], utc_text(now)),
            )
            result = {
                'action': 'share',
                'reason_code': 'evidence_backed_share_selected',
                'thought_id': share_job['thought_id'],
                'research_id': share_job['id'],
            }
        elif selected == 'intention_reminder' and due_intention is not None:
            decision_id = str(uuid5(
                NAMESPACE_URL,
                f"loverghost:cognitive-decision:intention-reminder:{due_intention['id']}",
            ))
            connection.execute(
                "INSERT OR IGNORE INTO cognitive_decisions(id,thought_id,intention_id,action,reason_code,created_at) "
                "VALUES (?,NULL,?,'intention_reminder','scheduled_followup_selected',?)",
                (decision_id, due_intention['id'], utc_text(now)),
            )
            result = {
                'action': 'intention_reminder',
                'reason_code': 'scheduled_followup_selected',
                'intention_id': due_intention['id'],
            }
        elif selected == 'world_followup' and due_world_followup is not None:
            decision_id = str(uuid5(
                NAMESPACE_URL,
                f"loverghost:cognitive-decision:world-followup:{due_world_followup['id']}",
            ))
            connection.execute(
                "INSERT OR IGNORE INTO cognitive_decisions(id,thought_id,intention_id,action,reason_code,created_at) "
                "VALUES (?,NULL,?,'world_followup','evidence_backed_life_followup_selected',?)",
                (decision_id, due_world_followup['id'], utc_text(now)),
            )
            result = {
                'action': 'world_followup',
                'reason_code': 'evidence_backed_life_followup_selected',
                'intention_id': due_world_followup['id'],
            }
        elif selected == 'learning_practice' and learning_task is not None:
            decision_id = str(uuid5(
                NAMESPACE_URL, f"loverghost:cognitive-decision:learning:{learning_task['id']}"
            ))
            connection.execute(
                "INSERT OR IGNORE INTO cognitive_decisions(id,thought_id,learning_task_id,action,reason_code,created_at) "
                "VALUES (?,NULL,?,'learning_practice','learning_task_selected_by_competition',?)",
                (decision_id, learning_task['id'], utc_text(now)),
            )
            result = {
                'action': 'learning_practice',
                'reason_code': 'learning_task_selected_by_competition',
                'learning_task_id': learning_task['id'],
            }
            drives.learning = max(0.0, drives.learning - 0.03)
        elif selected in {'reflect', 'associate'} and thought is not None:
            if selected == 'associate':
                for activation, memory_id in sorted(matches, reverse=True)[:4]:
                    connection.execute(
                        'INSERT OR REPLACE INTO thought_associations VALUES (?,?,?)',
                        (thought['id'], memory_id, activation),
                    )
            result = {
                'action': selected,
                'reason_code': (
                    'local_association_prepared' if selected == 'associate'
                    else ('reflection_selected_over_association' if matches else 'awaiting_new_evidence')
                ),
                'thought_id': thought['id'],
            }
            progress_note = thought['note'] if thought.get('source_research_id') else (
                '已检查本地关联；需要新证据或人工确认后继续。'
                if selected == 'associate'
                else '本轮选择继续整理当前问题，等待新证据或人工确认。'
            )
            connection.execute("UPDATE thought_pool SET status='prepared',note=?,updated_at=? WHERE id=?",
                               (
                                   progress_note,
                                   utc_text(now), thought['id'],
                               ))
            drives.energy=max(0.0,drives.energy-0.05)
            if selected == 'associate':
                drives.curiosity=max(0.0,drives.curiosity-0.03)
            else:
                drives.reflection=max(0.0,drives.reflection-0.05)
            connection.execute(
                'INSERT INTO cognitive_decisions(id,thought_id,action,reason_code,created_at) '
                'VALUES (?,?,?,?,?)',
                (
                    str(uuid4()), thought['id'], result['action'],
                    result['reason_code'], utc_text(now),
                ),
            )
        elif selected == 'wait':
            result = {
                'action': 'wait',
                'reason_code': (
                    'insufficient_cognitive_energy'
                    if (actionable_thoughts or research_job is not None) and drives.energy < 0.1
                    else 'wait_selected_by_competition'
                ),
            }
        # Empty ticks do not create unlimited wait logs or repeated model thoughts.
        save_drives(connection,drives,now=now)
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise
