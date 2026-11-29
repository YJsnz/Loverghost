from __future__ import annotations

import json
from pathlib import Path
from typing import Literal
from fastapi import FastAPI, Header, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.auth.guards import error_response, request_csrf_is_valid, require_session
from app.cognition.research import approve_research
from app.cognition.web_search import web_search_ready
from app.cognition.thought_pool import list_thoughts
from app.autonomy.preferences import get_autonomy_profile
from app.growth.consolidation import latest_consolidation
from app.memory.store import utc_text
from app.storage.db import open_database

class ResearchRequest(BaseModel):
    model_config=ConfigDict(strict=True,extra='forbid')
    thought_id:str=Field(min_length=1,max_length=80)
    question:str=Field(min_length=1,max_length=500)
    source_mode:Literal['provided_urls','discover']='provided_urls'
    urls:list[str]=Field(default_factory=list,max_length=3)

    @model_validator(mode='after')
    def validate_source_mode(self):
        if self.source_mode=='provided_urls' and not self.urls:
            raise ValueError('provided_urls_requires_urls')
        if self.source_mode=='discover' and self.urls:
            raise ValueError('discover_does_not_accept_urls')
        return self


def register_cognition_routes(app:FastAPI,db_path:str|Path,clock)->None:
    @app.get('/v1/cognition',summary='读取动机、持久思绪与研究任务')
    def cognition(request:Request,response:Response):
        connection=open_database(db_path)
        try:
            session=require_session(connection,request,clock.now())
            if isinstance(session,JSONResponse): return session
            thoughts=list_thoughts(connection,now=clock.now())
            drives=connection.execute('SELECT * FROM cognitive_drives WHERE id=1').fetchone()
            research=[]
            for row in connection.execute("SELECT r.id,r.thought_id,r.question,r.source_mode,r.status,r.depth,r.error_code,r.intention_id,r.created_at,r.updated_at,r.result_json,r.urls_json,s.tool_run_id AS evidence_id FROM cognitive_research r LEFT JOIN public_sources s ON s.id=r.source_id ORDER BY r.created_at DESC LIMIT 50"):
                record=dict(row)
                raw_result=record.pop('result_json')
                record['urls']=json.loads(record.pop('urls_json'))
                record['result']=json.loads(raw_result) if raw_result else None
                research.append(record)
            settings=request.app.state.settings
            consolidation=latest_consolidation(connection)
            runtime_profile=get_autonomy_profile(
                connection,settings=settings,runtime_enabled=settings.autonomy.enabled
            )
            consolidation_enabled=(runtime_profile.effective.autonomy_enabled
                                   and 'memory_consolidation' in runtime_profile.effective.allowed_categories)
            research_enabled=(settings.autonomy.enabled and settings.learning.enabled and settings.web_read.enabled
                             and 'cognitive_research' in settings.autonomy.allowed_categories)
            source_discovery_enabled=research_enabled and web_search_ready(settings)
            share_enabled=('cognitive_share' in settings.autonomy.allowed_categories)
            wechat_share_enabled=(settings.channels.wechat_enabled and settings.channels.wechat_proactive_enabled)
            model_provider=settings.model.provider
            model_id=settings.model.model_id or 'mock-v1'
        finally: connection.close()
        response.headers['Cache-Control']='no-store'
        return {'thoughts':thoughts,'drives':dict(drives) if drives else None,'research':research,
                'latest_consolidation':consolidation,
                'capabilities':{'research_enabled':research_enabled,'share_policy_enabled':share_enabled,
                                'source_discovery_enabled':source_discovery_enabled,
                                'search_estimated_cost_micro_cny':settings.web_search.estimated_cost_micro_cny_per_query,
                                'search_max_queries_daily':settings.web_search.max_queries_daily,
                                'search_max_queries_monthly':settings.web_search.max_queries_monthly,
                                'wechat_share_enabled':wechat_share_enabled,
                                'consolidation_enabled':consolidation_enabled,
                                'model_provider':model_provider,'model_id':model_id}}

    @app.post('/v1/cognition/research',status_code=201,summary='确认研究问题与资料来源方式并排入自主研究')
    def create_research(payload:ResearchRequest,request:Request,response:Response,
                        idempotency_key:str=Header(...,alias='Idempotency-Key',min_length=1,max_length=128)):
        connection=open_database(db_path)
        try:
            session=require_session(connection,request,clock.now())
            if isinstance(session,JSONResponse): return session
            if not request_csrf_is_valid(session,request): return error_response(403,'csrf_invalid','CSRF 令牌无效')
            settings=request.app.state.settings
            if not (settings.autonomy.enabled and settings.learning.enabled and settings.web_read.enabled
                    and 'cognitive_research' in settings.autonomy.allowed_categories):
                return error_response(409,'research_disabled','自主研究尚未启用')
            if payload.source_mode=='discover' and not web_search_ready(settings):
                return error_response(409,'web_search_disabled','来源发现未启用或缺少搜索服务密钥')
            identity=approve_research(connection,thought_id=payload.thought_id,question=payload.question,
                                      urls=payload.urls,now=clock.now(),idempotency_key=idempotency_key,
                                      source_mode=payload.source_mode)
            connection.execute("INSERT OR IGNORE INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) VALUES (?,?,?,?,?,?,?,?)",
                (__import__('uuid').uuid4().hex,'admin','cognition.research.approved','research',identity,idempotency_key,'success',utc_text(clock.now())))
            connection.commit()
            result=connection.execute('SELECT id,thought_id,question,source_mode,status,depth,created_at,updated_at FROM cognitive_research WHERE id=?',(identity,)).fetchone()
        except ValueError as exc:
            connection.rollback()
            return error_response(400,'invalid_research_request',str(exc))
        finally: connection.close()
        response.headers['Cache-Control']='no-store'
        return dict(result)

    @app.post('/v1/cognition/research/{research_id}/cancel',summary='取消尚未开始或被阻塞的研究任务')
    def cancel_research(research_id:str,request:Request,response:Response):
        connection=open_database(db_path)
        try:
            session=require_session(connection,request,clock.now())
            if isinstance(session,JSONResponse): return session
            if not request_csrf_is_valid(session,request): return error_response(403,'csrf_invalid','CSRF 令牌无效')
            row=connection.execute('SELECT status FROM cognitive_research WHERE id=?',(research_id,)).fetchone()
            if row is None: return error_response(404,'not_found','未找到研究任务')
            if row['status'] not in {'queued','blocked','unknown'}: return error_response(409,'research_already_started','已开始的研究不能撤销外部读取')
            connection.execute("UPDATE cognitive_research SET status='cancelled',updated_at=? WHERE id=?",(utc_text(clock.now()),research_id))
            connection.commit()
        finally: connection.close()
        response.headers['Cache-Control']='no-store'
        return {'id':research_id,'status':'cancelled'}
