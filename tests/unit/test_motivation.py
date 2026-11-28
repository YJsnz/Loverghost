from datetime import datetime, timezone, timedelta
from app.storage.db import migrate, open_database
from app.autonomy.motivation import refresh_motivated_intentions
from app.clock import FakeClock
from autonomy_test_support import configured_worker


def test_care_intention_persists_deduplicates_and_cancels(tmp_path):
    path = tmp_path / 'care.db'
    now = datetime(2026,5,1,10,tzinfo=timezone.utc)
    c = open_database(path)
    migrate(c)
    c.execute("INSERT INTO world_events(id,title,status,start_at,time_precision,timezone,evidence_json,confidence,updated_at) VALUES ('e','合成考试','planned','2026-05-02','date','UTC','[]',1,?)", (now.isoformat(),))
    args = dict(now=now, enabled=False, allowed_categories=())
    assert refresh_motivated_intentions(c, **args) == 0
    args['enabled'] = True
    assert refresh_motivated_intentions(c, **args) == 1
    assert c.execute('SELECT status FROM intentions').fetchone()[0] == 'proposed'
    c.close()
    c = open_database(path)
    assert refresh_motivated_intentions(c, **args) == 0
    c.execute("UPDATE world_events SET status='cancelled',revision=revision+1")
    refresh_motivated_intentions(c, **args)
    assert c.execute('SELECT status FROM intentions').fetchone()[0] == 'cancelled'
    assert c.execute('SELECT count(*) FROM outbox').fetchone()[0] == 0
    c.close()


def test_authorized_drive_reaches_local_action(tmp_path):
    path = tmp_path / 'action.db'
    now = datetime(2026,5,1,10,tzinfo=timezone.utc)
    c = open_database(path)
    migrate(c)
    c.execute("INSERT INTO world_events(id,title,status,start_at,time_precision,timezone,evidence_json,confidence,updated_at) VALUES ('e','合成考试','planned','2026-05-01','date','UTC','[]',1,?)", (now.isoformat(),))
    c.close()
    worker = configured_worker(path,FakeClock(now), enabled=True,
        allowed_categories=('world_followup','intention_reminder'),timezone_name='UTC',
        quiet_start='22:30',quiet_end='08:00',budget_available_micro=1)
    worker.run_once()
    worker.run_once()
    c = open_database(path)
    assert c.execute('SELECT count(*) FROM intentions').fetchone()[0] == 1
    assert c.execute("SELECT count(*) FROM outbox WHERE status='sent'").fetchone()[0] == 1
    assert c.execute('SELECT status FROM intentions').fetchone()[0] == 'waiting'
    c.close()
