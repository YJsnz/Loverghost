import json
from datetime import datetime, timedelta, timezone

from app.cognition.loop import cognitive_tick
from app.cognition.thought_pool import list_thoughts, materialize_research_questions
from app.autonomy.intentions import process_due_intentions
from app.storage.db import migrate, open_database

NOW = datetime(2026,5,1,10,tzinfo=timezone.utc)


def seed(connection):
    connection.execute("INSERT INTO world_events(id,title,status,start_at,time_precision,timezone,evidence_json,confidence,updated_at) VALUES ('world','合成机器学习计划','planned',NULL,'unknown','UTC','[]',1,?)", (NOW.isoformat(),))


def seed_profile_interest(connection, *, explicit=1, sensitivity="normal"):
    connection.execute(
        "INSERT INTO memories(id,type,subject,predicate,object_json,explicit,confidence,importance,"
        "status,sensitivity,created_at,updated_at,revision) VALUES "
        "('interest-memory','profile','user','兴趣',?, ?,1,0.9,'active',?,?,?,1)",
        (
            json.dumps({"topic": "自主智能体研究"}, ensure_ascii=False),
            explicit,
            sensitivity,
            NOW.isoformat(),
            NOW.isoformat(),
        ),
    )


def test_disabled_tick_writes_nothing(tmp_path):
    c = open_database(tmp_path/'disabled.db')
    migrate(c)
    seed(c)
    assert cognitive_tick(c,now=NOW,enabled=False)['action']=='wait'
    assert c.execute('SELECT count(*) FROM thought_pool').fetchone()[0]==0
    assert c.execute('SELECT count(*) FROM cognitive_drives').fetchone()[0]==0
    c.close()


def test_explicit_interest_queues_one_budgeted_public_discovery(tmp_path):
    c = open_database(tmp_path / "interest-discovery.db")
    migrate(c)
    seed(c)
    seed_profile_interest(c)

    for minute in (0, 1, 2):
        cognitive_tick(
            c,
            now=NOW + timedelta(minutes=minute),
            enabled=True,
            research_allowed=True,
            research_discovery_allowed=True,
            research_max_tasks_daily=3,
            timezone_name="UTC",
        )

    rows = c.execute(
        "SELECT thought_id,question,source_mode,status FROM cognitive_research"
    ).fetchall()
    assert len(rows) == 1
    assert rows[0]["source_mode"] == "discover"
    assert rows[0]["status"] == "queued"
    assert "自主智能体研究" in rows[0]["question"]
    c.close()


def test_interest_discovery_requires_search_gate_and_non_sensitive_explicit_memory(tmp_path):
    for name, options in (
        ("search-disabled", {"research_discovery_allowed": False}),
        ("private-interest", {"research_discovery_allowed": True, "sensitivity": "sensitive"}),
        ("unconfirmed-interest", {"research_discovery_allowed": True, "explicit": 0}),
    ):
        c = open_database(tmp_path / f"{name}.db")
        migrate(c)
        seed(c)
        seed_profile_interest(
            c,
            explicit=options.get("explicit", 1),
            sensitivity=options.get("sensitivity", "normal"),
        )
        cognitive_tick(
            c,
            now=NOW,
            enabled=True,
            research_allowed=True,
            research_discovery_allowed=options["research_discovery_allowed"],
            research_max_tasks_daily=3,
            timezone_name="UTC",
        )
        assert c.execute("SELECT COUNT(*) FROM cognitive_research").fetchone()[0] == 0
        c.close()


def test_persistent_thoughts_resume_and_then_wait_without_spam(tmp_path):
    path = tmp_path/'restart.db'
    c = open_database(path)
    migrate(c)
    seed(c)
    # Zero energy defers work; a later tick can continue after reopening the DB.
    c.execute('INSERT INTO cognitive_drives VALUES (1,0.2,0.15,0,0.1,0.1,0,?)',(NOW.isoformat(),))
    assert cognitive_tick(c,now=NOW,enabled=True)['action']=='wait'
    assert list_thoughts(c,now=NOW)[0]['status']=='open'
    c.close()
    c = open_database(path)
    assert cognitive_tick(c,now=NOW+timedelta(hours=2),enabled=True)['action']=='reflect'
    assert list_thoughts(c,now=NOW)[0]['status']=='prepared'
    assert cognitive_tick(c,now=NOW+timedelta(days=1),enabled=True)['action']=='wait'
    assert c.execute('SELECT count(*) FROM cognitive_decisions').fetchone()[0]==1
    assert c.execute('SELECT social FROM cognitive_drives').fetchone()[0]==0.15
    assert c.execute('SELECT count(*) FROM outbox').fetchone()[0]==0
    c.close()


def test_changed_source_invalidates_thought_and_cascades_decisions(tmp_path):
    c = open_database(tmp_path/'delete.db')
    migrate(c)
    seed(c)
    cognitive_tick(c,now=NOW,enabled=True)
    c.execute("UPDATE world_events SET status='cancelled',revision=revision+1")
    assert list_thoughts(c,now=NOW)==[]
    cognitive_tick(c,now=NOW,enabled=True)
    assert c.execute('SELECT count(*) FROM thought_pool').fetchone()[0]==0
    assert c.execute('SELECT count(*) FROM cognitive_decisions').fetchone()[0]==0
    c.close()


def test_associations_require_valid_memory_and_disappear_after_delete(tmp_path):
    c = open_database(tmp_path/'association.db')
    migrate(c)
    seed(c)
    c.execute("INSERT INTO memories(id,type,subject,predicate,object_json,explicit,confidence,importance,status,created_at,updated_at) VALUES ('m','episodic','合成机器学习','资料','{}',1,1,1,'active',?,?)", (NOW.isoformat(),NOW.isoformat()))
    assert cognitive_tick(c,now=NOW,enabled=True)['action']=='associate'
    assert c.execute('SELECT count(*) FROM thought_associations').fetchone()[0]==1
    c.execute("DELETE FROM memories WHERE id='m'")
    assert c.execute('SELECT count(*) FROM thought_associations').fetchone()[0]==0
    c.execute("DELETE FROM world_events WHERE id='world'")
    assert c.execute('SELECT count(*) FROM thought_pool').fetchone()[0]==0
    assert c.execute('SELECT count(*) FROM cognitive_decisions').fetchone()[0]==0
    c.close()


def test_expired_thought_does_not_recreate_without_new_evidence(tmp_path):
    c = open_database(tmp_path/'expiry.db')
    migrate(c)
    seed(c)
    cognitive_tick(c,now=NOW,enabled=True)
    assert cognitive_tick(c,now=NOW+timedelta(days=8),enabled=True)['action']=='wait'
    assert list_thoughts(c,now=NOW+timedelta(days=8))==[]
    assert c.execute('SELECT count(*) FROM thought_pool').fetchone()[0]==1
    assert c.execute('SELECT count(*) FROM cognitive_decisions').fetchone()[0]==1
    c.close()


def test_explicit_feedback_updates_contextual_policy_but_not_silence(tmp_path):
    from app.cognition.policy import learn_explicit_feedback,choose_behavior,offline_policy_report
    from app.autonomy.intentions import record_feedback
    c=open_database(tmp_path/'policy.db'); migrate(c)
    for index in range(10):
        action_id=f'a{index}'
        decision={'category':'cognitive_share','time_segment':'morning'}
        c.execute("INSERT INTO actions(id,kind,reason_code,evidence_json,decision_json,status,created_at) VALUES (?, 'notify','test','[]',?,'sent',?)",
                  (action_id,__import__('json').dumps(decision),NOW.isoformat()))
        record_feedback(c,action_id=action_id,kind='helpful',idempotency_key=f'feedback-{index}',now=NOW,timezone_name='UTC')
    assert learn_explicit_feedback(c)==10
    assert choose_behavior(c,candidates={'cognitive_share':0.45},context='morning')=='cognitive_share'
    assert learn_explicit_feedback(c)==0
    report=offline_policy_report([{'baseline':'wait','selected':'wait','preferred':'wait'}])
    assert report['production_improvement_verified'] is False
    assert report['status']=='offline_only'
    c.close()


def _queue_research(connection, *, thought_id, research_id='approved-research'):
    connection.execute(
        "INSERT INTO cognitive_research(id,request_hash,thought_id,question,urls_json,status,created_at,updated_at) "
        "VALUES (?, ?, ?, ?, ?, 'queued', ?, ?)",
        (
            research_id,
            'synthetic-request-hash',
            thought_id,
            '获准的合成研究问题',
            '[\"https://example.org/article\"]',
            NOW.isoformat(),
            NOW.isoformat(),
        ),
    )


def _complete_research_with_evidence(connection, *, research_id='approved-research', thought_id):
    tool_run_id = 'synthetic-tool-run'
    source_id = 'synthetic-public-source'
    connection.execute(
        "INSERT INTO tool_runs(id,tool_name,tool_version,args_hash,status,result_ref,evidence_json,started_at,finished_at) "
        "VALUES (?,'public_https_read','1','synthetic-hash','succeeded',?, ?, ?, ?)",
        (tool_run_id,f'public_source:{source_id}',json.dumps([
            {'kind':'public_source','id':source_id,'sha256':'a'*64}
        ]),NOW.isoformat(),NOW.isoformat()),
    )
    connection.execute(
        "INSERT INTO public_sources(id,source_url,title,excerpt,content_sha256,tool_run_id,fetched_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (source_id,'https://example.org/article','合成资料','不含私人数据','a'*64,tool_run_id,NOW.isoformat()),
    )
    _queue_research(connection,thought_id=thought_id,research_id=research_id)
    connection.execute(
        "UPDATE cognitive_research SET status='completed',source_id=?,result_json=? WHERE id=?",
        (source_id,json.dumps({
            'summary':'有来源支持的合成结论',
            'evidence_ids':[tool_run_id],
            'open_questions':['这种机制如何在资源受限时工作？','怎样验证跨日持续性？'],
            'next_action':'wait',
        },ensure_ascii=False),research_id),
    )
    return source_id


def test_research_open_questions_persist_and_enter_cognitive_competition(tmp_path):
    path=tmp_path/'research-followups.db'
    c=open_database(path); migrate(c); seed(c)
    cognitive_tick(c,now=NOW,enabled=True)
    parent_id=c.execute('SELECT id FROM thought_pool LIMIT 1').fetchone()[0]
    _complete_research_with_evidence(c,thought_id=parent_id)

    assert materialize_research_questions(c,research_id='approved-research',now=NOW)==2
    assert materialize_research_questions(c,research_id='approved-research',now=NOW)==0
    child=c.execute("SELECT id,note,status,source_research_id,evidence_ids_json,next_activation_at FROM thought_pool "
                    "WHERE source_research_id='approved-research' ORDER BY id LIMIT 1").fetchone()
    assert child['note'] in {'这种机制如何在资源受限时工作？','怎样验证跨日持续性？'}
    assert child['status']=='open'
    assert child['source_research_id']=='approved-research'
    assert json.loads(child['evidence_ids_json'])==['synthetic-tool-run']
    assert datetime.fromisoformat(child['next_activation_at'])==NOW+timedelta(minutes=15)
    assert c.execute("SELECT count(*) FROM cognitive_research WHERE status='queued'").fetchone()[0]==0
    child_id=child['id']
    c.close()

    c=open_database(path)
    assert any(item['id']==child_id for item in list_thoughts(c,now=NOW+timedelta(minutes=16)))
    c.execute("UPDATE thought_pool SET status='prepared' WHERE id=?",(parent_id,))
    c.execute("UPDATE thought_pool SET status='prepared' WHERE source_research_id='approved-research' AND id!=?",(child_id,))
    choice=cognitive_tick(c,now=NOW+timedelta(minutes=16),enabled=True)
    assert choice=={'action':'reflect','reason_code':'awaiting_new_evidence','thought_id':child_id}
    continued=next(item for item in list_thoughts(c,now=NOW+timedelta(minutes=16)) if item['id']==child_id)
    assert continued['note'] in {'这种机制如何在资源受限时工作？','怎样验证跨日持续性？'}
    assert continued['source_research_id']=='approved-research'
    assert continued['evidence_ids']==['synthetic-tool-run']
    c.close()


def test_research_followup_is_withdrawn_when_public_source_is_deleted(tmp_path):
    c=open_database(tmp_path/'research-followup-delete.db'); migrate(c); seed(c)
    cognitive_tick(c,now=NOW,enabled=True)
    parent_id=c.execute('SELECT id FROM thought_pool LIMIT 1').fetchone()[0]
    _complete_research_with_evidence(c,thought_id=parent_id)
    assert materialize_research_questions(c,research_id='approved-research',now=NOW)==2
    c.execute("DELETE FROM public_sources WHERE id='synthetic-public-source'")
    assert c.execute("SELECT count(*) FROM thought_pool WHERE source_research_id='approved-research'").fetchone()[0]==0
    assert all(item.get('source_research_id') is None for item in list_thoughts(c,now=NOW))
    c.close()


def test_research_followup_rejects_unverified_evidence_ids(tmp_path):
    c=open_database(tmp_path/'research-followup-invalid.db'); migrate(c); seed(c)
    cognitive_tick(c,now=NOW,enabled=True)
    parent_id=c.execute('SELECT id FROM thought_pool LIMIT 1').fetchone()[0]
    _complete_research_with_evidence(c,thought_id=parent_id)
    c.execute("UPDATE cognitive_research SET result_json=json_set(result_json,'$.evidence_ids[0]','forged-id') "
              "WHERE id='approved-research'")
    assert materialize_research_questions(c,research_id='approved-research',now=NOW)==0
    assert c.execute("SELECT count(*) FROM thought_pool WHERE source_research_id IS NOT NULL").fetchone()[0]==0
    c.close()


def test_approved_research_competes_with_reflection_using_current_drives(tmp_path):
    c = open_database(tmp_path / 'arbitration.db')
    migrate(c)
    seed(c)
    cognitive_tick(c, now=NOW, enabled=True)
    thought_id = c.execute('SELECT id FROM thought_pool').fetchone()[0]
    _queue_research(c, thought_id=thought_id)
    c.execute(
        'UPDATE cognitive_drives SET curiosity=0.8,learning=0.8,reflection=0.1,energy=0.9 WHERE id=1'
    )

    choice = cognitive_tick(
        c, now=NOW + timedelta(minutes=1), enabled=True, research_allowed=True
    )
    assert choice == {
        'action': 'research',
        'reason_code': 'research_task_selected_by_competition',
        'thought_id': thought_id,
        'research_id': 'approved-research',
    }
    decision = c.execute(
        "SELECT action,reason_code FROM cognitive_decisions WHERE action='research'"
    ).fetchone()
    assert tuple(decision) == ('research', 'research_task_selected_by_competition')
    assert c.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0

    # If the external runner has not claimed the task yet, repeated arbitration
    # does not duplicate its durable decision record.
    cognitive_tick(c, now=NOW + timedelta(minutes=2), enabled=True, research_allowed=True)
    assert c.execute(
        "SELECT COUNT(*) FROM cognitive_decisions WHERE action='research'"
    ).fetchone()[0] == 1
    c.close()


def test_reflection_can_beat_queued_research_and_disabled_research_is_not_a_candidate(tmp_path):
    c = open_database(tmp_path / 'arbitration-reflection.db')
    migrate(c)
    seed(c)
    cognitive_tick(c, now=NOW, enabled=True)
    thought_id = c.execute('SELECT id FROM thought_pool').fetchone()[0]
    c.execute("UPDATE thought_pool SET status='open'")
    _queue_research(c, thought_id=thought_id)
    c.execute(
        'UPDATE cognitive_drives SET curiosity=0.1,learning=0.1,reflection=0.95,energy=0.9 WHERE id=1'
    )

    choice = cognitive_tick(
        c, now=NOW + timedelta(minutes=1), enabled=True, research_allowed=True
    )
    assert choice['action'] == 'reflect'
    assert choice['thought_id'] == thought_id
    assert c.execute(
        "SELECT COUNT(*) FROM cognitive_decisions WHERE action='research'"
    ).fetchone()[0] == 0

    c.execute("UPDATE thought_pool SET status='prepared'")
    c.execute('UPDATE cognitive_drives SET energy=0.9 WHERE id=1')
    choice = cognitive_tick(
        c, now=NOW + timedelta(minutes=2), enabled=True, research_allowed=False
    )
    assert choice['action'] == 'wait'
    assert choice['reason_code'] == 'wait_selected_by_competition'
    assert c.execute(
        "SELECT COUNT(*) FROM cognitive_decisions WHERE action='research'"
    ).fetchone()[0] == 0
    c.close()


def test_learning_task_enters_competition_only_when_explicitly_allowed(tmp_path):
    from app.growth.learning import create_learning_task

    c = open_database(tmp_path / "learning-competition.db")
    migrate(c)
    task = create_learning_task(
        c,
        goal="合成学习任务",
        goal_value=1.0,
        knowledge_gap=1.0,
        loss_previous=0.0,
        loss_recent=0.0,
        estimated_cost_micro=100,
        idempotency_key="learning-candidate",
        now=NOW,
    )
    c.execute(
        "INSERT INTO cognitive_drives VALUES (1,0.1,0.1,0.3,1.0,0.1,0.9,?)",
        (NOW.isoformat(),),
    )

    denied_choice = cognitive_tick(
        c,
        now=NOW,
        enabled=True,
        learning_allowed=False,
        learning_max_tasks_daily=1,
        learning_budget_micro=500_000,
    )
    assert denied_choice["action"] != "learning_practice"
    assert c.execute(
        "SELECT COUNT(*) FROM cognitive_decisions WHERE action='learning_practice'"
    ).fetchone()[0] == 0

    c.execute("UPDATE thought_pool SET status='prepared'")
    c.execute("UPDATE cognitive_drives SET learning=1.0,goal=0.8,reflection=0.0,energy=0.9 WHERE id=1")
    allowed_choice = cognitive_tick(
        c,
        now=NOW + timedelta(minutes=1),
        enabled=True,
        learning_allowed=True,
        learning_max_tasks_daily=1,
        learning_budget_micro=500_000,
    )
    assert allowed_choice == {
        "action": "learning_practice",
        "reason_code": "learning_task_selected_by_competition",
        "learning_task_id": task["id"],
    }
    assert c.execute(
        "SELECT learning_task_id FROM cognitive_decisions WHERE action='learning_practice'"
    ).fetchone()[0] == task["id"]
    assert c.execute(
        "SELECT status FROM learning_tasks WHERE id=?", (task["id"],)
    ).fetchone()[0] == "proposed"
    assert c.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
    c.close()


def test_due_reminders_compete_by_priority_and_only_selected_intention_is_processed(tmp_path):
    c = open_database(tmp_path / 'reminder-competition.db')
    migrate(c)
    seed(c)
    cognitive_tick(c, now=NOW, enabled=True)
    due_at = NOW - timedelta(minutes=10)
    for identity, priority in (('low-priority', 1), ('high-priority', 4)):
        c.execute(
            "INSERT INTO intentions(id,title,origin,goal,scope_json,priority,status,due_at,"
            "next_run_at,evidence_json,created_at,updated_at) "
            "VALUES (?,?, 'user','检查当前安排','{}',?,'ready',?,?, '[]',?,?)",
            (
                identity,
                f'合成事项 {identity}',
                priority,
                due_at.isoformat(),
                due_at.isoformat(),
                NOW.isoformat(),
                NOW.isoformat(),
            ),
        )

    choice = cognitive_tick(c, now=NOW + timedelta(minutes=1), enabled=True)
    assert choice == {
        'action': 'intention_reminder',
        'reason_code': 'scheduled_followup_selected',
        'intention_id': 'high-priority',
    }
    assert process_due_intentions(
        c,
        now=NOW + timedelta(minutes=1),
        autonomy_enabled=True,
        selected_intention_id=choice['intention_id'],
    ) == 1
    assert c.execute(
        "SELECT status FROM intentions WHERE id='high-priority'"
    ).fetchone()[0] == 'waiting'
    assert c.execute(
        "SELECT status FROM intentions WHERE id='low-priority'"
    ).fetchone()[0] == 'ready'
    assert c.execute(
        "SELECT action FROM cognitive_decisions WHERE action='intention_reminder'"
    ).fetchone()[0] == 'intention_reminder'
    c.close()


def test_care_followup_is_a_separate_permission_gated_candidate(tmp_path):
    c = open_database(tmp_path / "world-followup-competition.db")
    migrate(c)
    seed(c)
    c.execute(
        "INSERT INTO world_events(id,title,status,start_at,time_precision,timezone,evidence_json,confidence,updated_at) "
        "VALUES ('care-event','合成考试','planned','2026-05-01','date','UTC','[]',1,?)",
        (NOW.isoformat(),),
    )
    c.execute(
        "INSERT INTO intentions(id,title,origin,goal,scope_json,priority,status,due_at,next_run_at,expires_at,"
        "evidence_json,created_at,updated_at) VALUES (?,?, 'motivation.care',?,?,2,'ready',?,?,?,'[]',?,?)",
        (
            "care-intention",
            "关心近期安排",
            "询问已登记安排是否需要准备",
            '{"world_event_id":"care-event","world_revision":1}',
            NOW.isoformat(),
            NOW.isoformat(),
            (NOW + timedelta(hours=8)).isoformat(),
            NOW.isoformat(),
            NOW.isoformat(),
        ),
    )

    denied = cognitive_tick(c, now=NOW, enabled=True, world_followup_allowed=False)
    assert denied["action"] != "world_followup"
    assert c.execute(
        "SELECT COUNT(*) FROM cognitive_decisions WHERE action='world_followup'"
    ).fetchone()[0] == 0

    c.execute("UPDATE thought_pool SET status='prepared'")
    selected = cognitive_tick(
        c,
        now=NOW + timedelta(minutes=1),
        enabled=True,
        world_followup_allowed=True,
    )
    assert selected == {
        "action": "world_followup",
        "reason_code": "evidence_backed_life_followup_selected",
        "intention_id": "care-intention",
    }
    assert c.execute(
        "SELECT intention_id FROM cognitive_decisions WHERE action='world_followup'"
    ).fetchone()[0] == "care-intention"
    assert process_due_intentions(
        c,
        now=NOW + timedelta(minutes=1),
        autonomy_enabled=True,
        allowed_categories=("world_followup", "intention_reminder"),
        selected_intention_id=selected["intention_id"],
    ) == 1
    assert json.loads(c.execute(
        "SELECT payload_json FROM outbox WHERE status='pending'"
    ).fetchone()[0])["category"] == "world_followup"
    assert c.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
    c.close()


def test_schema_v14_preserves_cognitive_history_and_accepts_reminder_decisions(tmp_path):
    c = open_database(tmp_path / 'cognition-migration.db')
    migrate(c, target_version=11)
    seed(c)
    local_choice = cognitive_tick(c, now=NOW, enabled=True)
    thought_id = c.execute('SELECT id FROM thought_pool').fetchone()[0]
    prior = c.execute('SELECT action,reason_code FROM cognitive_decisions').fetchone()
    assert local_choice['action'] in {'reflect', 'associate'}
    assert prior is not None

    assert migrate(c) is True
    migrated_prior = c.execute('SELECT action,reason_code FROM cognitive_decisions').fetchone()
    assert tuple(migrated_prior) == tuple(prior)
    c.execute(
        "INSERT INTO cognitive_decisions(id,thought_id,action,reason_code,created_at) "
        "VALUES ('research-decision',?,'research','approved_research_selected',?)",
        (thought_id, NOW.isoformat()),
    )
    c.execute(
        "INSERT INTO cognitive_decisions(id,thought_id,action,reason_code,created_at) "
        "VALUES ('share-decision',?,'share','evidence_backed_share_selected',?)",
        (thought_id, NOW.isoformat()),
    )
    c.execute(
        "INSERT INTO cognitive_decisions(id,thought_id,action,reason_code,created_at) "
        "VALUES ('reminder-decision',NULL,'intention_reminder','scheduled_followup_selected',?)",
        (NOW.isoformat(),),
    )
    assert c.execute('PRAGMA foreign_key_check').fetchall() == []
    assert c.execute(
        "SELECT action FROM cognitive_decisions WHERE id='research-decision'"
    ).fetchone()[0] == 'research'
    assert c.execute(
        "SELECT action FROM cognitive_decisions WHERE id='share-decision'"
    ).fetchone()[0] == 'share'
    assert c.execute(
        "SELECT action FROM cognitive_decisions WHERE id='reminder-decision'"
    ).fetchone()[0] == 'intention_reminder'
    c.close()
