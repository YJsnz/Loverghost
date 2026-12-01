import asyncio
import json
from datetime import datetime, timedelta, timezone
import pytest

from app.clock import FakeClock
from app.autonomy.preferences import (
    AutonomyProfile,
    AutonomyProfileUpdate,
    get_autonomy_profile,
    update_autonomy_profile,
)
from app.autonomy.worker import AutonomyWorker
import app.autonomy.worker as autonomy_worker_module
from app.settings import load_settings
from app.storage.db import migrate, open_database
from app.cognition.loop import cognitive_tick
from app.cognition.research import ResearchWorker, approve_research
from app.providers.deepseek import DeepSeekCallError
from app.cognition.web_search import SearchHit, WebSearchError
from app.cognition.sharing import prepare_research_shares
from app.providers.base import ModelResult
from app.growth.web_read import PublicReadError, ReadResult
from app.growth.sources import delete_public_source

NOW=datetime(2026,5,1,10,tzinfo=timezone.utc)

class Provider:
    def __init__(self):
        self.calls=0
        self.requests=[]

    async def generate(self,request):
        self.calls+=1
        self.requests.append(request)
        data=json.loads(request.messages[-1].content)
        return ModelResult(text=json.dumps({'summary':'合成资料结论','evidence_ids':[data['evidence_id']],
            'open_questions':['合成后续问题'],'next_action':'share',
            'share_text':'我刚读到合成资料结论，里面有个点挺有意思。你觉得这个方向值得继续看吗？'}),
            provider='mock',model='mock-v1',status='ok')


class CostedProvider(Provider):
    def __init__(self):
        super().__init__()

    def estimate_cost_micro(self,_input_tokens,_output_tokens):
        return 1

    async def generate(self,request):
        self.calls+=1
        return await super().generate(request)


class FakeSearchProvider:
    def __init__(self, hits=None, error=None):
        self.hits=hits if hits is not None else [SearchHit('合成来源','https://example.org/discovered')]
        self.error=error
        self.calls=[]

    def search(self, query, *, max_results=3):
        self.calls.append((query,max_results))
        if self.error:
            raise self.error
        return self.hits[:max_results]


def setup(tmp_path,monkeypatch):
    import app.growth.sources as sources
    monkeypatch.setattr(sources,'read_public_url',lambda *a,**kw:ReadResult('https://example.org','合成标题','合成内容','a'*64))
    path=tmp_path/'research.db'
    c=open_database(path); migrate(c)
    c.execute("INSERT INTO world_events(id,title,status,time_precision,timezone,evidence_json,confidence,updated_at) VALUES ('w','合成计划','planned','unknown','UTC','[]',1,?)",(NOW.isoformat(),))
    cognitive_tick(c,now=NOW,enabled=True)
    thought=c.execute('SELECT id FROM thought_pool').fetchone()[0]
    identity=approve_research(c,thought_id=thought,question='研究合成问题',urls=['https://example.org'],now=NOW)
    settings=load_settings()
    settings=settings.model_copy(update={
        'autonomy':settings.autonomy.model_copy(update={'enabled':True,'allowed_categories':['cognitive_research','cognitive_share']}),
        'learning':settings.learning.model_copy(update={'enabled':True,'max_tasks_daily':3}),
        'web_read':settings.web_read.model_copy(update={'enabled':True})})
    c.close()
    return path,identity,settings


def test_discovery_search_is_budgeted_then_read_by_existing_evidence_pipeline(tmp_path,monkeypatch):
    path,identity,settings=setup(tmp_path,monkeypatch)
    settings=settings.model_copy(update={
        'web_search':settings.web_search.model_copy(update={'enabled':True}),
    })
    connection=open_database(path)
    connection.execute("UPDATE cognitive_research SET source_mode='discover',urls_json='[]' WHERE id=?",(identity,))
    connection.close()
    search=FakeSearchProvider()
    provider=CostedProvider()
    worker=ResearchWorker(path,FakeClock(NOW),settings,provider,search_provider=search)

    assert asyncio.run(worker.run_once(research_id=identity))=='completed'
    assert search.calls==[('研究合成问题',3)]
    assert provider.requests[0].response_format=='json_object'
    connection=open_database(path)
    row=connection.execute(
        "SELECT source_mode,urls_json,status FROM cognitive_research WHERE id=?",(identity,)
    ).fetchone()
    assert tuple(row)==('discover','["https://example.org/discovered"]','completed')
    search_call=connection.execute(
        "SELECT provider,model,purpose,status,reserved_micro,actual_micro,usage_json "
        "FROM model_calls WHERE purpose='cognition_search'"
    ).fetchone()
    assert tuple(search_call[:6])==('brave','web-search','cognition_search','settled',100000,100000)
    assert json.loads(search_call['usage_json'])=={
        'estimated':True,'search_queries':1,'result_count':1,
    }
    assert '研究合成问题' not in search_call['usage_json']
    assert connection.execute("SELECT count(*) FROM tool_runs WHERE status='succeeded'").fetchone()[0]==1
    followups=connection.execute(
        "SELECT t.note,t.source_research_id,t.evidence_ids_json,u.status,u.id AS tool_run_id "
        "FROM thought_pool t JOIN cognitive_research r ON r.id=t.source_research_id "
        "JOIN public_sources s ON s.id=r.source_id JOIN tool_runs u ON u.id=s.tool_run_id "
        "WHERE r.id=?",(identity,)
    ).fetchall()
    assert len(followups)==1
    assert followups[0]['note']=='合成后续问题'
    assert followups[0]['source_research_id']==identity
    assert json.loads(followups[0]['evidence_ids_json'])==[followups[0]['tool_run_id']]
    assert followups[0]['status']=='succeeded'
    connection.close()


def test_public_source_read_failure_preserves_safe_error_and_does_not_retry(
    tmp_path, monkeypatch,
):
    import app.growth.sources as sources

    path, identity, settings = setup(tmp_path, monkeypatch)
    read_calls = []

    def fail_read(*_args, **_kwargs):
        read_calls.append(True)
        raise PublicReadError("network_error")

    monkeypatch.setattr(sources, "read_public_url", fail_read)
    provider = Provider()
    worker = ResearchWorker(path, FakeClock(NOW), settings, provider)

    assert asyncio.run(worker.run_once(research_id=identity)) == "blocked"
    assert asyncio.run(worker.run_once(research_id=identity)) == "wait"
    assert len(read_calls) == 1
    assert provider.calls == 0

    connection = open_database(path)
    try:
        research = connection.execute(
            "SELECT status,error_code FROM cognitive_research WHERE id=?", (identity,)
        ).fetchone()
        tool_run = connection.execute(
            "SELECT status,error_code FROM tool_runs WHERE tool_name='public_https_read'"
        ).fetchone()
        assert tuple(research) == ("blocked", "network_error")
        assert tuple(tool_run) == ("failed", "network_error")
    finally:
        connection.close()


def test_discovery_search_counts_attempts_and_never_retries_unknown_calls(tmp_path,monkeypatch):
    path,identity,settings=setup(tmp_path,monkeypatch)
    settings=settings.model_copy(update={
        'web_search':settings.web_search.model_copy(update={'enabled':True}),
    })
    connection=open_database(path)
    connection.execute("UPDATE cognitive_research SET source_mode='discover',urls_json='[]' WHERE id=?",(identity,))
    connection.close()
    search=FakeSearchProvider(error=WebSearchError('web_search_transport_error',uncertain=True))
    worker=ResearchWorker(path,FakeClock(NOW),settings,CostedProvider(),search_provider=search)

    assert asyncio.run(worker.run_once(research_id=identity))=='unknown'
    assert asyncio.run(worker.run_once(research_id=identity))=='wait'
    connection=open_database(path)
    assert connection.execute("SELECT status FROM cognitive_research WHERE id=?",(identity,)).fetchone()[0]=='unknown'
    assert connection.execute("SELECT status FROM model_calls WHERE purpose='cognition_search'").fetchone()[0]=='uncertain'
    assert connection.execute("SELECT count(*) FROM model_calls WHERE purpose='cognition_search'").fetchone()[0]==1
    connection.close()


def test_discovery_search_quota_and_missing_provider_keep_task_safe(tmp_path,monkeypatch):
    path,identity,settings=setup(tmp_path,monkeypatch)
    settings=settings.model_copy(update={
        'web_search':settings.web_search.model_copy(update={'enabled':True,'max_queries_daily':0}),
    })
    connection=open_database(path)
    connection.execute("UPDATE cognitive_research SET source_mode='discover',urls_json='[]' WHERE id=?",(identity,))
    connection.close()
    search=FakeSearchProvider()
    worker=ResearchWorker(path,FakeClock(NOW),settings,CostedProvider(),search_provider=search)

    assert asyncio.run(worker.run_once(research_id=identity))=='search_daily_limit'
    assert search.calls==[]
    connection=open_database(path)
    assert connection.execute("SELECT status FROM cognitive_research WHERE id=?",(identity,)).fetchone()[0]=='queued'
    connection.close()

    unavailable=settings.model_copy(update={
        'web_search':settings.web_search.model_copy(update={'max_queries_daily':1}),
    })
    assert asyncio.run(ResearchWorker(path,FakeClock(NOW),unavailable,CostedProvider()).run_once(
        research_id=identity,
    ))=='search_unavailable'
    connection=open_database(path)
    row=connection.execute("SELECT status,error_code FROM cognitive_research WHERE id=?",(identity,)).fetchone()
    assert tuple(row)==('blocked','web_search_unavailable')
    connection.close()


def test_research_records_evidence_and_withdraws_derived_share_on_source_delete(tmp_path,monkeypatch):
    path,identity,settings=setup(tmp_path,monkeypatch)
    worker=ResearchWorker(path,FakeClock(NOW),settings,Provider())
    assert asyncio.run(worker.run_once())=='completed'
    assert asyncio.run(worker.run_once())=='wait'
    c=open_database(path)
    assert c.execute("SELECT count(*) FROM tool_runs WHERE status='succeeded'").fetchone()[0]==1
    assert c.execute("SELECT count(*) FROM model_calls WHERE status='settled'").fetchone()[0]==1
    assert prepare_research_shares(
        c,now=NOW,enabled=True,allowed_categories=('cognitive_share',),
        timezone_name='UTC',channel='web',
    )==0
    assert c.execute('SELECT count(*) FROM intentions').fetchone()[0]==0
    choice=cognitive_tick(c,now=NOW+timedelta(minutes=1),enabled=True)
    assert choice['action']=='share'
    assert choice['research_id']==identity
    assert prepare_research_shares(
        c,now=NOW+timedelta(minutes=1),enabled=True,allowed_categories=(),
        timezone_name='UTC',research_id=identity,
    )==1
    assert c.execute('SELECT status FROM intentions').fetchone()[0]=='proposed'
    assert c.execute('SELECT count(*) FROM outbox').fetchone()[0]==0
    c.execute("UPDATE intentions SET status='ready'")
    assert prepare_research_shares(c,now=NOW+timedelta(minutes=1),enabled=True,
        allowed_categories=('cognitive_share',),timezone_name='UTC',channel='web')==1
    assert prepare_research_shares(c,now=NOW+timedelta(minutes=1),enabled=True,
        allowed_categories=('cognitive_share',),timezone_name='UTC',channel='web')==0
    payload=json.loads(c.execute('SELECT payload_json FROM outbox').fetchone()[0])
    assert payload['text']=='[Mock 演练] 我刚读到合成资料结论，里面有个点挺有意思。你觉得这个方向值得继续看吗？'
    source=c.execute('SELECT source_id FROM cognitive_research').fetchone()[0]
    delete_public_source(c,source_id=source,now=NOW)
    assert c.execute('SELECT count(*) FROM cognitive_research').fetchone()[0]==0
    assert c.execute('SELECT status FROM intentions').fetchone()[0]=='cancelled'
    assert c.execute('SELECT status FROM outbox').fetchone()[0]=='cancelled'
    assert '合成资料结论' not in c.execute('SELECT payload_json FROM outbox').fetchone()[0]
    c.close()


@pytest.mark.parametrize('url',[
    'http://example.org/article',
    'https://user:pass@example.org/article',
    'https://example.org:8443/article',
    'https://example.org/article?api_key=synthetic-secret',
])
def test_approval_rejects_unsafe_or_credentialed_urls_before_queueing(tmp_path,monkeypatch,url):
    path,identity,_settings=setup(tmp_path,monkeypatch)
    c=open_database(path)
    try:
        thought=c.execute('SELECT thought_id FROM cognitive_research WHERE id=?',(identity,)).fetchone()[0]
        with pytest.raises(ValueError,match='invalid_research_url'):
            approve_research(c,thought_id=thought,question='合成研究问题',urls=[url],now=NOW)
        assert c.execute('SELECT count(*) FROM cognitive_research').fetchone()[0]==1
    finally:
        c.close()


def test_disabled_and_interrupted_research_never_repeats_external_step(tmp_path,monkeypatch):
    path,identity,settings=setup(tmp_path,monkeypatch)
    disabled=settings.model_copy(update={'learning':settings.learning.model_copy(update={'enabled':False})})
    assert asyncio.run(ResearchWorker(path,FakeClock(NOW),disabled,Provider()).run_once())=='disabled'
    c=open_database(path)
    assert c.execute('SELECT count(*) FROM tool_runs').fetchone()[0]==0
    c.execute("UPDATE cognitive_research SET status='thinking'")
    c.close()
    worker=ResearchWorker(path,FakeClock(NOW),settings,Provider()); worker.recover()
    assert asyncio.run(worker.run_once())=='wait'
    c=open_database(path)
    assert c.execute('SELECT status FROM cognitive_research').fetchone()[0]=='unknown'
    c.close()


def test_personal_zero_research_quota_prevents_public_read_and_model_call(tmp_path,monkeypatch):
    path,identity,settings=setup(tmp_path,monkeypatch)
    c=open_database(path)
    current=get_autonomy_profile(c,settings=settings)
    limited=AutonomyProfile(autonomy_enabled=True,allowed_categories=['cognitive_research'],
        max_nonessential_messages_daily=0,
        minimum_interval_minutes=settings.autonomy.min_message_interval_minutes,
        max_research_tasks_daily=0)
    saved=update_autonomy_profile(c,update=AutonomyProfileUpdate(
        revision=current.revision,ceiling_fingerprint=current.ceiling_fingerprint,profile=limited,
    ),settings=settings,now=NOW)
    c.close()

    provider=Provider()
    result=asyncio.run(ResearchWorker(path,FakeClock(NOW),settings,provider).run_once(
        expected_profile_revision=saved.revision,
        research_id=identity,
    ))
    assert result=='daily_limit'
    assert provider.calls==0
    c=open_database(path)
    try:
        assert c.execute('SELECT status FROM cognitive_research WHERE id=?',(identity,)).fetchone()[0]=='queued'
        assert c.execute('SELECT count(*) FROM tool_runs').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM model_calls').fetchone()[0]==0
    finally:
        c.close()


@pytest.mark.parametrize('status',['uncertain','cancelled'])
def test_unknown_or_cancelled_research_call_consumes_personal_daily_quota(
    tmp_path,monkeypatch,status,
):
    path,identity,settings=setup(tmp_path,monkeypatch)
    c=open_database(path)
    current=get_autonomy_profile(c,settings=settings)
    limited=AutonomyProfile(autonomy_enabled=True,allowed_categories=['cognitive_research'],
        max_nonessential_messages_daily=0,
        minimum_interval_minutes=settings.autonomy.min_message_interval_minutes,
        max_research_tasks_daily=1)
    saved=update_autonomy_profile(c,update=AutonomyProfileUpdate(
        revision=current.revision,ceiling_fingerprint=current.ceiling_fingerprint,profile=limited,
    ),settings=settings,now=NOW)
    c.execute(
        "INSERT INTO model_calls(id,provider,model,purpose,day_key,month_key,status,reserved_micro,price_version,started_at) "
        "VALUES ('prior-uncertain','mock','mock-v1','cognition','2026-05-01','2026-05',?,1,'test',?)",
        (status,NOW.isoformat()),
    )
    c.close()

    provider=Provider()
    result=asyncio.run(ResearchWorker(path,FakeClock(NOW),settings,provider).run_once(
        expected_profile_revision=saved.revision,
        research_id=identity,
    ))
    assert result=='daily_limit'
    assert provider.calls==0
    c=open_database(path)
    try:
        assert c.execute('SELECT status FROM cognitive_research WHERE id=?',(identity,)).fetchone()[0]=='queued'
        assert c.execute('SELECT count(*) FROM tool_runs').fetchone()[0]==0
    finally:
        c.close()


def test_zero_personal_research_quota_keeps_autonomy_from_selecting_research(tmp_path,monkeypatch):
    path,identity,settings=setup(tmp_path,monkeypatch)
    c=open_database(path)
    current=get_autonomy_profile(c,settings=settings)
    limited=AutonomyProfile(autonomy_enabled=True,allowed_categories=['cognitive_research'],
        max_nonessential_messages_daily=0,
        minimum_interval_minutes=settings.autonomy.min_message_interval_minutes,
        max_research_tasks_daily=0)
    update_autonomy_profile(c,update=AutonomyProfileUpdate(
        revision=current.revision,ceiling_fingerprint=current.ceiling_fingerprint,profile=limited,
    ),settings=settings,now=NOW)
    c.close()

    worker=AutonomyWorker(path,FakeClock(NOW),enabled=True,settings=settings)
    worker.run_once()
    assert worker._cognitive_choice['action']!='research'
    c=open_database(path)
    try:
        assert c.execute('SELECT status FROM cognitive_research WHERE id=?',(identity,)).fetchone()[0]=='queued'
        assert c.execute('SELECT count(*) FROM tool_runs').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM model_calls').fetchone()[0]==0
    finally:
        c.close()


def test_revoked_autonomy_revision_cannot_claim_a_research_job(tmp_path,monkeypatch):
    path,identity,settings=setup(tmp_path,monkeypatch)
    c=open_database(path)
    fingerprint=get_autonomy_profile(c,settings=settings).ceiling_fingerprint
    update_autonomy_profile(c,update=AutonomyProfileUpdate(revision=0,
        ceiling_fingerprint=fingerprint,profile=AutonomyProfile(autonomy_enabled=True,
            allowed_categories=['cognitive_research'],max_nonessential_messages_daily=1,
            minimum_interval_minutes=settings.autonomy.min_message_interval_minutes)),
        settings=settings,now=NOW)
    c.close()
    worker=ResearchWorker(path,FakeClock(NOW),settings,Provider())
    assert asyncio.run(worker.run_once(expected_profile_revision=0))=='policy_changed'
    c=open_database(path)
    assert c.execute('SELECT status FROM cognitive_research WHERE id=?',(identity,)).fetchone()[0]=='queued'
    assert c.execute('SELECT count(*) FROM tool_runs').fetchone()[0]==0
    assert c.execute('SELECT count(*) FROM model_calls').fetchone()[0]==0
    c.close()


def test_selected_research_id_does_not_fall_back_to_another_queued_job(tmp_path,monkeypatch):
    path,identity,settings=setup(tmp_path,monkeypatch)
    c=open_database(path)
    try:
        result=asyncio.run(ResearchWorker(path,FakeClock(NOW),settings,Provider()).run_once(
            research_id='stale-selection',
        ))
        assert result=='wait'
        assert c.execute('SELECT status FROM cognitive_research WHERE id=?',(identity,)).fetchone()[0]=='queued'
        assert c.execute('SELECT count(*) FROM tool_runs').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM model_calls').fetchone()[0]==0
    finally:
        c.close()


@pytest.mark.parametrize('thought_status',['paused','cancelled'])
def test_research_worker_cancels_jobs_without_an_active_source_thought(
    tmp_path,monkeypatch,thought_status,
):
    path,identity,settings=setup(tmp_path,monkeypatch)
    c=open_database(path)
    c.execute(
        "UPDATE thought_pool SET status=? WHERE id=(SELECT thought_id FROM cognitive_research WHERE id=?)",
        (thought_status,identity),
    )
    c.close()

    assert asyncio.run(ResearchWorker(path,FakeClock(NOW),settings,Provider()).run_once(
        research_id=identity,
    ))=='wait'
    c=open_database(path)
    try:
        assert c.execute('SELECT status FROM cognitive_research WHERE id=?',(identity,)).fetchone()[0]=='cancelled'
        assert c.execute('SELECT count(*) FROM tool_runs').fetchone()[0]==0
        assert c.execute('SELECT count(*) FROM model_calls').fetchone()[0]==0
    finally:
        c.close()


def test_revocation_during_public_read_prevents_model_call(tmp_path,monkeypatch):
    path,identity,settings=setup(tmp_path,monkeypatch)
    c=open_database(path)
    fingerprint=get_autonomy_profile(c,settings=settings).ceiling_fingerprint
    enabled=update_autonomy_profile(c,update=AutonomyProfileUpdate(revision=0,
        ceiling_fingerprint=fingerprint,profile=AutonomyProfile(autonomy_enabled=True,
            allowed_categories=['cognitive_research'],max_nonessential_messages_daily=1,
            minimum_interval_minutes=settings.autonomy.min_message_interval_minutes)),
        settings=settings,now=NOW)
    c.close()

    worker=ResearchWorker(path,FakeClock(NOW),settings,Provider())
    original_read=worker._read
    def read_then_revoke(url,job_id):
        source=original_read(url,job_id)
        connection=open_database(path)
        update_autonomy_profile(connection,update=AutonomyProfileUpdate(
            revision=enabled.revision,ceiling_fingerprint=fingerprint,
            profile=AutonomyProfile(autonomy_enabled=False,allowed_categories=[],
                max_nonessential_messages_daily=0,
                minimum_interval_minutes=settings.autonomy.min_message_interval_minutes)),
            settings=settings,now=NOW)
        connection.close()
        return source
    monkeypatch.setattr(worker,'_read',read_then_revoke)

    assert asyncio.run(worker.run_once(expected_profile_revision=enabled.revision))=='policy_changed'
    assert worker.provider.calls==0
    c=open_database(path)
    job=c.execute('SELECT status,source_id,error_code FROM cognitive_research WHERE id=?',(identity,)).fetchone()
    assert job['status']=='cancelled'
    assert job['source_id'] is not None
    assert job['error_code']=='autonomy_permission_revoked'
    assert c.execute("SELECT count(*) FROM tool_runs WHERE status='succeeded'").fetchone()[0]==1
    assert c.execute('SELECT count(*) FROM model_calls').fetchone()[0]==0
    c.close()


@pytest.mark.parametrize('period',['day','month'])
def test_research_respects_personal_budget_before_model_call(tmp_path,monkeypatch,period):
    path,identity,settings=setup(tmp_path,monkeypatch)
    c=open_database(path)
    current=get_autonomy_profile(c,settings=settings)
    limited=AutonomyProfile(autonomy_enabled=True,allowed_categories=['cognitive_research'],
        max_nonessential_messages_daily=1,
        minimum_interval_minutes=settings.autonomy.min_message_interval_minutes,
        daily_model_budget_micro=0 if period=='day' else settings.budget.daily_micro,
        monthly_model_budget_micro=0 if period=='month' else settings.budget.monthly_micro)
    saved=update_autonomy_profile(c,update=AutonomyProfileUpdate(revision=current.revision,
        ceiling_fingerprint=current.ceiling_fingerprint,profile=limited),settings=settings,now=NOW)
    c.close()

    provider=CostedProvider()
    worker=ResearchWorker(path,FakeClock(NOW),settings,provider)
    assert asyncio.run(worker.run_once(expected_profile_revision=saved.revision))=='blocked'
    assert provider.calls==0
    c=open_database(path)
    assert c.execute('SELECT status,error_code FROM cognitive_research WHERE id=?',(identity,)).fetchone()[0]=='blocked'
    assert c.execute('SELECT count(*) FROM tool_runs WHERE status=\'succeeded\'').fetchone()[0]==1
    assert c.execute('SELECT count(*) FROM model_calls').fetchone()[0]==0
    c.close()


def test_invalid_model_evidence_does_not_create_conclusion_or_share(tmp_path,monkeypatch):
    class Invalid(Provider):
        async def generate(self,request):
            result=await super().generate(request)
            value=json.loads(result.text); value['evidence_ids']=['invented']
            return result.model_copy(update={'text':json.dumps(value)})
    path,identity,settings=setup(tmp_path,monkeypatch)
    assert asyncio.run(ResearchWorker(path,FakeClock(NOW),settings,Invalid()).run_once())=='blocked'
    c=open_database(path)
    assert c.execute('SELECT result_json FROM cognitive_research').fetchone()[0] is None
    assert c.execute('SELECT count(*) FROM outbox').fetchone()[0]==0
    c.close()


def test_ungrounded_research_share_text_does_not_create_conclusion_or_share(tmp_path,monkeypatch):
    class Ungrounded(Provider):
        async def generate(self,request):
            result=await super().generate(request)
            value=json.loads(result.text)
            value['share_text']='今天天气不错，感觉适合出去走走。你今天想做什么？'
            return result.model_copy(update={'text':json.dumps(value,ensure_ascii=False)})

    path,identity,settings=setup(tmp_path,monkeypatch)
    assert asyncio.run(ResearchWorker(path,FakeClock(NOW),settings,Ungrounded()).run_once())=='blocked'
    c=open_database(path)
    assert c.execute('SELECT result_json FROM cognitive_research').fetchone()[0] is None
    assert c.execute('SELECT count(*) FROM outbox').fetchone()[0]==0
    c.close()


def test_uncertain_model_result_keeps_provider_code_and_is_never_retried(tmp_path,monkeypatch):
    class Uncertain(CostedProvider):
        async def generate(self,request):
            self.calls+=1
            raise DeepSeekCallError('provider_timeout',uncertain=True)

    path,identity,settings=setup(tmp_path,monkeypatch)
    provider=Uncertain()
    worker=ResearchWorker(path,FakeClock(NOW),settings,provider)
    assert asyncio.run(worker.run_once(research_id=identity))=='unknown'
    assert asyncio.run(worker.run_once(research_id=identity))=='wait'
    c=open_database(path)
    row=c.execute('SELECT status,error_code FROM cognitive_research WHERE id=?',(identity,)).fetchone()
    assert tuple(row)==('unknown','provider_timeout')
    assert provider.calls==1
    assert c.execute("SELECT status FROM model_calls WHERE purpose='cognition'").fetchone()[0]=='uncertain'
    c.close()



def test_wechat_outbox_sends_only_with_explicit_gates_and_never_retries_unknown(tmp_path):
    from app.autonomy.intentions import deliver_pending_wechat_outbox
    from app.channels.base import DeliveryResult
    class Adapter:
        def __init__(self,status): self.status=status; self.calls=0
        async def send_proactive(self,message,key):
            self.calls+=1
            return DeliveryResult(status=self.status,mode='real')
    path=tmp_path/'send.db'; c=open_database(path); migrate(c)
    c.execute("INSERT INTO intentions(id,title,origin,goal,scope_json,priority,status,evidence_json,created_at,updated_at) VALUES ('i','t','cognition','g','{}',1,'waiting','[]',?,?)",(NOW.isoformat(),NOW.isoformat()))
    c.execute("INSERT INTO actions(id,intention_id,kind,score,reason_code,evidence_json,decision_json,status,created_at) VALUES ('a','i','notify',0.5,'test','[]',?, 'pending',?)",(json.dumps({'category':'cognitive_share','time_segment':'morning'}),NOW.isoformat()))
    c.execute("INSERT INTO outbox(id,action_id,channel,target_ref,payload_json,status,created_at,updated_at) VALUES ('o','a','personal_wechat','owner',?,'pending',?,?)",(json.dumps({'category':'cognitive_share','text':'合成摘要'}),NOW.isoformat(),NOW.isoformat()))
    adapter=Adapter('unknown')
    args=dict(adapter=adapter,now=NOW,autonomy_enabled=True,channel_enabled=True,
        allowed_categories=('cognitive_share',),timezone_name='UTC',quiet_start='22:30',quiet_end='08:00',
        max_messages_daily=2,minimum_interval_minutes=120,budget_available_micro=100)
    assert asyncio.run(deliver_pending_wechat_outbox(c,**args))==0
    assert asyncio.run(deliver_pending_wechat_outbox(c,**args))==0
    assert adapter.calls==1, (tuple(c.execute("SELECT status FROM outbox WHERE id='o'").fetchone()), c.execute("SELECT reason_code FROM actions WHERE id='a'").fetchone()[0])
    assert c.execute("SELECT status FROM outbox WHERE id='o'").fetchone()[0]=='unknown'
    assert c.execute("SELECT provider_message_id FROM outbox WHERE id='o'").fetchone()[0] is None
    adapter2=Adapter('sent')
    c.execute("UPDATE outbox SET status='pending' WHERE id='o'")
    c.execute("UPDATE intentions SET status='waiting' WHERE id='i'")
    args['adapter']=adapter2; args['allowed_categories']=()
    assert asyncio.run(deliver_pending_wechat_outbox(c,**args))==0
    assert adapter2.calls==0
    assert c.execute("SELECT status FROM outbox WHERE id='o'").fetchone()[0]=='cancelled'
    c.close()


def test_crashed_wechat_outbox_becomes_unknown_and_is_not_replayed(tmp_path):
    from app.autonomy.intentions import recover_wechat_outbox, deliver_pending_wechat_outbox
    from app.channels.base import DeliveryResult
    class Adapter:
        calls=0
        async def send_proactive(self,*args): self.calls+=1; return DeliveryResult(status='sent',mode='real')
    c=open_database(tmp_path/'crash.db'); migrate(c)
    c.execute("INSERT INTO actions(id,kind,reason_code,evidence_json,decision_json,status,created_at) VALUES ('a','notify','test','[]','{}','sending',?)",(NOW.isoformat(),))
    c.execute("INSERT INTO outbox(id,action_id,channel,target_ref,payload_json,status,created_at,updated_at) VALUES ('o','a','personal_wechat','owner','{}','sending',?,?)",(NOW.isoformat(),NOW.isoformat()))
    assert recover_wechat_outbox(c,now=NOW)==1
    adapter=Adapter()
    args=dict(adapter=adapter,now=NOW,autonomy_enabled=True,channel_enabled=True,allowed_categories=('cognitive_share',),timezone_name='UTC',quiet_start='22:30',quiet_end='08:00',max_messages_daily=2,minimum_interval_minutes=0,budget_available_micro=100)
    assert asyncio.run(deliver_pending_wechat_outbox(c,**args))==0
    assert adapter.calls==0
    assert c.execute("SELECT status FROM outbox WHERE id='o'").fetchone()[0]=='unknown'
    c.close()


def test_wechat_outbox_waits_for_fresh_context_and_defers_local_staleness(tmp_path):
    from app.autonomy.intentions import deliver_pending_wechat_outbox
    from app.channels.base import DeliveryResult

    class Adapter:
        fresh = False
        status = 'failed'
        error_code = 'weixin_proactive_context_stale'
        calls = 0

        def has_fresh_proactive_context(self):
            return self.fresh

        async def send_proactive(self, _message, _key):
            self.calls += 1
            return DeliveryResult(status=self.status, mode='real', error_code=self.error_code)

    c=open_database(tmp_path/'deferred-context.db'); migrate(c)
    c.execute("INSERT INTO actions(id,kind,reason_code,evidence_json,decision_json,status,created_at) "
        "VALUES ('a','notify','test','[]',?,'pending',?)",
        (json.dumps({'category':'cognitive_share','time_segment':'morning'}),NOW.isoformat()))
    c.execute("INSERT INTO outbox(id,action_id,channel,target_ref,payload_json,status,created_at,updated_at) "
        "VALUES ('o','a','personal_wechat','owner',?,'pending',?,?)",
        (json.dumps({'category':'cognitive_share','text':'合成分享消息'}),NOW.isoformat(),NOW.isoformat()))
    adapter=Adapter()
    args=dict(adapter=adapter,now=NOW,autonomy_enabled=True,channel_enabled=True,
        allowed_categories=('cognitive_share',),timezone_name='UTC',quiet_start='22:30',quiet_end='08:00',
        max_messages_daily=2,minimum_interval_minutes=0,budget_available_micro=100)

    assert asyncio.run(deliver_pending_wechat_outbox(c,**args))==0
    assert adapter.calls==0
    assert c.execute("SELECT status FROM outbox WHERE id='o'").fetchone()[0]=='pending'

    adapter.fresh=True
    assert asyncio.run(deliver_pending_wechat_outbox(c,**args))==0
    assert adapter.calls==1
    assert tuple(c.execute("SELECT status,attempts FROM outbox WHERE id='o'").fetchone())==('pending',0)
    assert tuple(c.execute("SELECT delivery_status FROM messages").fetchone())==('available',)
    assert c.execute("SELECT status FROM actions WHERE id='a'").fetchone()[0]=='pending'

    adapter.status='sent'; adapter.error_code=None
    assert asyncio.run(deliver_pending_wechat_outbox(c,**args))==1
    assert c.execute("SELECT status FROM outbox WHERE id='o'").fetchone()[0]=='sent'
    assert adapter.calls==2
    c.close()


def test_worker_flushes_composed_outbox_using_current_authorization(tmp_path):
    from app.channels.base import DeliveryResult

    settings_data=load_settings().model_dump()
    settings_data['autonomy'].update({
        'enabled':True,'allowed_categories':['cognitive_share'],
        'max_nonessential_messages_daily':2,'min_message_interval_minutes':0,
    })
    settings_data['channels'].update({
        'wechat_enabled':True,'wechat_proactive_enabled':True,
    })
    settings=type(load_settings()).model_validate(settings_data)
    path=tmp_path/'worker-flush.db'; connection=open_database(path); migrate(connection)
    current=get_autonomy_profile(connection,settings=settings,runtime_enabled=True)
    profile=AutonomyProfile(
        autonomy_enabled=True,
        allowed_categories=['cognitive_share'],
        max_nonessential_messages_daily=2,
        minimum_interval_minutes=0,
        quiet_start=settings.autonomy.quiet_start,
        quiet_end=settings.autonomy.quiet_end,
        wechat_proactive_enabled=True,
        daily_model_budget_micro=settings.budget.daily_micro,
        monthly_model_budget_micro=settings.budget.monthly_micro,
    )
    update_autonomy_profile(
        connection,
        update=AutonomyProfileUpdate(
            revision=current.revision,
            ceiling_fingerprint=current.ceiling_fingerprint,
            profile=profile,
        ),
        settings=settings,
        now=NOW,
    )
    connection.execute("INSERT INTO actions(id,kind,reason_code,evidence_json,decision_json,status,created_at) "
        "VALUES ('a','notify','test','[]',?,'pending',?)",
        (json.dumps({'category':'cognitive_share','time_segment':'morning'}),NOW.isoformat()))
    connection.execute("INSERT INTO outbox(id,action_id,channel,target_ref,payload_json,status,created_at,updated_at) "
        "VALUES ('o','a','personal_wechat','owner',?,'pending',?,?)",
        (json.dumps({'category':'cognitive_share','text':'合成分享消息'}),NOW.isoformat(),NOW.isoformat()))
    connection.close()

    class Adapter:
        async def send_proactive(self, _message, _key):
            return DeliveryResult(status='sent',mode='mock',provider_message_id='synthetic')

    worker=AutonomyWorker(
        path,FakeClock(NOW),enabled=True,settings=settings,
        wechat_adapter=Adapter(),budget_available_micro=100,
    )
    assert asyncio.run(worker.flush_pending_wechat())==1
    connection=open_database(path)
    assert connection.execute("SELECT status FROM outbox WHERE id='o'").fetchone()[0]=='sent'
    connection.close()


def test_recovery_marks_reserved_research_call_uncertain(tmp_path,monkeypatch):
    path,identity,settings=setup(tmp_path,monkeypatch)
    c=open_database(path)
    from app.budget.service import reserve_model_call
    reservation=reserve_model_call(path,call_id='reserved',event_id=None,provider='mock',model='mock-v1',purpose='cognition',
        now=NOW,estimate_micro=10,daily_limit_micro=1000,monthly_limit_micro=1000,timezone_name='UTC',price_version='test')
    c.execute("UPDATE cognitive_research SET status='thinking',model_call_id='reserved'")
    c.close()
    ResearchWorker(path,FakeClock(NOW),settings,Provider()).recover()
    c=open_database(path)
    assert c.execute("SELECT status FROM model_calls WHERE id='reserved'").fetchone()[0]=='uncertain'
    assert c.execute("SELECT uncertain_micro FROM budget_periods WHERE period_type='day'").fetchone()[0]==10
    assert c.execute('SELECT status FROM cognitive_research').fetchone()[0]=='unknown'
    c.close()


def test_research_api_requires_auth_csrf_and_idempotency(tmp_path):
    from app.auth.admin import initialize_admin
    from app.main import create_app
    from app.clock import FakeClock
    from fastapi.testclient import TestClient
    path=tmp_path/'api.db'; c=open_database(path); migrate(c); initialize_admin(c,'SyntheticPassphrase123!')
    c.execute("INSERT INTO world_events(id,title,status,time_precision,timezone,evidence_json,confidence,updated_at) VALUES ('world','合成问题','planned','unknown','UTC','[]',1,?)",(NOW.isoformat(),))
    cognitive_tick(c,now=NOW,enabled=True); thought=c.execute('SELECT id FROM thought_pool').fetchone()[0]; c.close()
    base=load_settings()
    settings=base.model_copy(update={'autonomy':base.autonomy.model_copy(update={'enabled':True,'allowed_categories':['cognitive_research']}),
        'learning':base.learning.model_copy(update={'enabled':True}),'web_read':base.web_read.model_copy(update={'enabled':True})})
    with TestClient(create_app(settings=settings,db_path=path,clock=FakeClock(NOW))) as client:
        assert client.get('/v1/cognition').status_code==401
        login=client.post('/v1/auth/login',json={'password':'SyntheticPassphrase123!'})
        csrf=login.json()['csrf_token']; headers={'X-CSRF-Token':csrf,'Idempotency-Key':'research-1'}
        body={'thought_id':thought,'question':'合成研究问题','urls':['https://example.org/public']}
        first=client.post('/v1/cognition/research',headers=headers,json=body)
        assert first.status_code==201
        assert client.post('/v1/cognition/research',headers=headers,json=body).json()['id']==first.json()['id']
        changed={**body,'question':'changed'}
        assert client.post('/v1/cognition/research',headers=headers,json=changed).status_code==400
        assert client.get('/v1/cognition').status_code==200
        assert client.post('/v1/cognition/research/'+first.json()['id']+'/cancel',headers={'X-CSRF-Token':csrf}).json()['status']=='cancelled'


def test_recovery_marks_interrupted_public_read_unknown(tmp_path,monkeypatch):
    path,identity,settings=setup(tmp_path,monkeypatch)
    c=open_database(path)
    import hashlib
    key_hash=hashlib.sha256(('research:'+identity).encode()).digest()
    c.execute("INSERT INTO tool_runs(id,tool_name,tool_version,args_hash,status,result_ref,evidence_json,started_at) VALUES ('tool','public_https_read','1','hash','running',NULL,'[]',?)",(NOW.isoformat(),))
    c.execute("INSERT INTO growth_requests(idempotency_key_hash,request_hash,tool_run_id,status,created_at,updated_at) VALUES (?,?,?,'pending',?,?)",(key_hash,'hash','tool',NOW.isoformat(),NOW.isoformat()))
    c.execute("UPDATE cognitive_research SET status='reading'")
    c.close()
    ResearchWorker(path,FakeClock(NOW),settings,Provider()).recover()
    c=open_database(path)
    assert c.execute("SELECT status FROM tool_runs WHERE id='tool'").fetchone()[0]=='unknown'
    assert c.execute('SELECT status FROM cognitive_research').fetchone()[0]=='unknown'
    assert asyncio.run(ResearchWorker(path,FakeClock(NOW),settings,Provider()).run_once())=='wait'
    c.close()


def test_autonomy_loop_runs_only_the_research_action_selected_by_cognition(tmp_path, monkeypatch):
    path, identity, settings = setup(tmp_path, monkeypatch)
    connection = open_database(path)
    try:
        current = get_autonomy_profile(connection, settings=settings)
        profile = AutonomyProfile(
            autonomy_enabled=True,
            allowed_categories=['cognitive_research'],
            max_nonessential_messages_daily=0,
            minimum_interval_minutes=settings.autonomy.min_message_interval_minutes,
            daily_model_budget_micro=settings.budget.daily_micro,
            monthly_model_budget_micro=settings.budget.monthly_micro,
        )
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=current.revision,
                ceiling_fingerprint=current.ceiling_fingerprint,
                profile=profile,
            ),
            settings=settings,
            now=NOW,
        )
    finally:
        connection.close()

    async def serve_once():
        stop = asyncio.Event()

        class Runner:
            calls = []

            async def run_once(self, *, expected_profile_revision=None, research_id=None):
                self.calls.append((expected_profile_revision, research_id))
                stop.set()
                return 'selected'

        runner = Runner()
        worker = AutonomyWorker(
            path,
            FakeClock(NOW),
            enabled=True,
            settings=settings,
            research_worker=runner,
            tick_seconds=180,
        )
        asyncio.get_running_loop().call_later(0.05, stop.set)
        await worker.serve(stop)
        return runner.calls, worker._cognitive_choice

    calls, choice = asyncio.run(serve_once())
    assert choice['action'] == 'research'
    assert choice['research_id'] == identity
    assert calls == [(1, identity)]
    connection = open_database(path)
    try:
        assert connection.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
    finally:
        connection.close()


def test_autonomy_loop_prepares_only_the_selected_research_share(tmp_path, monkeypatch):
    path, identity, settings = setup(tmp_path, monkeypatch)
    assert asyncio.run(ResearchWorker(path,FakeClock(NOW),settings,Provider()).run_once())=='completed'
    connection = open_database(path)
    try:
        current = get_autonomy_profile(connection, settings=settings)
        profile = AutonomyProfile(
            autonomy_enabled=True,
            allowed_categories=['cognitive_share'],
            max_nonessential_messages_daily=0,
            minimum_interval_minutes=settings.autonomy.min_message_interval_minutes,
            daily_model_budget_micro=settings.budget.daily_micro,
            monthly_model_budget_micro=settings.budget.monthly_micro,
        )
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=current.revision,
                ceiling_fingerprint=current.ceiling_fingerprint,
                profile=profile,
            ),
            settings=settings,
            now=NOW,
        )
    finally:
        connection.close()

    selected_ids = []
    def capture_share_selection(connection, **kwargs):
        selected_ids.append(kwargs.get('research_id'))
        return 0

    monkeypatch.setattr(autonomy_worker_module,'prepare_research_shares',capture_share_selection)

    async def serve_once():
        stop = asyncio.Event()
        worker = AutonomyWorker(
            path,
            FakeClock(NOW + timedelta(minutes=1)),
            enabled=True,
            settings=settings,
            tick_seconds=180,
        )
        asyncio.get_running_loop().call_later(0.02,stop.set)
        await worker.serve(stop)
        return worker._cognitive_choice

    choice = asyncio.run(serve_once())
    assert choice['action'] == 'share'
    assert choice['research_id'] == identity
    assert selected_ids == [identity]


def test_autonomy_loop_discards_research_selection_after_profile_revision_changes(tmp_path, monkeypatch):
    path, identity, settings = setup(tmp_path, monkeypatch)
    connection = open_database(path)
    try:
        current = get_autonomy_profile(connection, settings=settings)
        profile = AutonomyProfile(
            autonomy_enabled=True,
            allowed_categories=['cognitive_research'],
            max_nonessential_messages_daily=0,
            minimum_interval_minutes=settings.autonomy.min_message_interval_minutes,
            daily_model_budget_micro=settings.budget.daily_micro,
            monthly_model_budget_micro=settings.budget.monthly_micro,
        )
        update_autonomy_profile(
            connection,
            update=AutonomyProfileUpdate(
                revision=current.revision,
                ceiling_fingerprint=current.ceiling_fingerprint,
                profile=profile,
            ),
            settings=settings,
            now=NOW,
        )
    finally:
        connection.close()

    async def serve_with_revocation():
        stop = asyncio.Event()

        class Runner:
            calls = 0

            async def run_once(self, *, expected_profile_revision=None, research_id=None):
                self.calls += 1
                return 'unexpected'

        runner = Runner()
        worker = AutonomyWorker(
            path,
            FakeClock(NOW),
            enabled=True,
            settings=settings,
            research_worker=runner,
            tick_seconds=180,
        )
        original_runtime_policy = worker._runtime_policy
        policy_reads = 0

        def revoke_after_selection(db_connection):
            nonlocal policy_reads
            policy_reads += 1
            if policy_reads == 2:
                current_profile = get_autonomy_profile(db_connection, settings=settings)
                withdrawn = current_profile.profile.model_copy(
                    update={'allowed_categories': []}
                )
                update_autonomy_profile(
                    db_connection,
                    update=AutonomyProfileUpdate(
                        revision=current_profile.revision,
                        ceiling_fingerprint=current_profile.ceiling_fingerprint,
                        profile=withdrawn,
                    ),
                    settings=settings,
                    now=NOW,
                )
            return original_runtime_policy(db_connection)

        worker._runtime_policy = revoke_after_selection
        asyncio.get_running_loop().call_later(0.01, stop.set)
        await worker.serve(stop)
        return worker._cognitive_choice, runner.calls, policy_reads

    choice, calls, policy_reads = asyncio.run(serve_with_revocation())
    assert choice['action'] == 'research'
    assert calls == 0
    assert policy_reads >= 2
    connection = open_database(path)
    try:
        assert connection.execute(
            "SELECT status FROM cognitive_research WHERE id=?", (identity,)
        ).fetchone()[0] == 'queued'
        assert connection.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
    finally:
        connection.close()
