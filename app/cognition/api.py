from __future__ import annotations

from pathlib import Path
from fastapi import FastAPI, Header, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from app.auth.guards import error_response, request_csrf_is_valid, require_session
from app.cognition.research import approve_research
from app.cognition.thought_pool import list_thoughts
from app.memory.store import utc_text
from app.storage.db import open_database

class ResearchRequest(BaseModel):
    model_config=ConfigDict(strict=True,extra='forbid')
    thought_id:str=Field(min_length=1,max_length=80)
    question:str=Field(min_length=1,max_length=500)
    urls:list[str]=Field(min_length=1,max_length=3)


def register_cognition_routes(app:FastAPI,db_path:str|Path,clock)->None:
    @app.get('/v1/cognition',summary='读取动机、持久思绪与研究任务')
    def cognition(request:Request,response:Response):
        connection=open_database(db_path)
        try:
            session=require_session(connection,request,clock.now())
            if isinstance(session,JSONResponse): return session
            thoughts=list_thoughts(connection,now=clock.now())
            drives=connection.execute('SELECT * FROM cognitive_drives WHERE id=1').fetchone()
            research=[dict(row) for row in connection.execute("SELECT id,thought_id,question,status,depth,error_code,intention_id,created_at,updated_at FROM cognitive_research ORDER BY created_at DESC LIMIT 50")]
        finally: connection.close()
        response.headers['Cache-Control']='no-store'
        return {'thoughts':thoughts,'drives':dict(drives) if drives else None,'research':research}

    @app.post('/v1/cognition/research',status_code=201,summary='确认问题与资料网址并排入自主研究')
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
            identity=approve_research(connection,thought_id=payload.thought_id,question=payload.question,
                                      urls=payload.urls,now=clock.now(),idempotency_key=idempotency_key)
            connection.execute("INSERT OR IGNORE INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) VALUES (?,?,?,?,?,?,?,?)",
                (__import__('uuid').uuid4().hex,'admin','cognition.research.approved','research',identity,idempotency_key,'success',utc_text(clock.now())))
            connection.commit()
            result=connection.execute('SELECT id,thought_id,question,status,depth,created_at,updated_at FROM cognitive_research WHERE id=?',(identity,)).fetchone()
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
