from datetime import datetime, timedelta, timezone

from app.cognition.loop import cognitive_tick
from app.cognition.thought_pool import list_thoughts
from app.storage.db import migrate, open_database

NOW = datetime(2026,5,1,10,tzinfo=timezone.utc)


def seed(connection):
    connection.execute("INSERT INTO world_events(id,title,status,start_at,time_precision,timezone,evidence_json,confidence,updated_at) VALUES ('world','合成机器学习计划','planned',NULL,'unknown','UTC','[]',1,?)", (NOW.isoformat(),))


def test_disabled_tick_writes_nothing(tmp_path):
    c = open_database(tmp_path/'disabled.db')
    migrate(c)
    seed(c)
    assert cognitive_tick(c,now=NOW,enabled=False)['action']=='wait'
    assert c.execute('SELECT count(*) FROM thought_pool').fetchone()[0]==0
    assert c.execute('SELECT count(*) FROM cognitive_drives').fetchone()[0]==0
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
