from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Header, Path as PathParameter, Query, Request, Response
from fastapi.responses import JSONResponse

from app.auth.guards import error_response, request_csrf_is_valid, require_session
from app.clock import Clock
from app.life_record_schemas import (
    LifeRecordCreateRequest,
    LifeRecordDeleteResponse,
    LifeRecordListResponse,
    LifeRecordRecord,
    LifeRecordUpdateRequest,
)
from app.life_records import (
    LifeRecordConflict,
    LifeRecordNotFound,
    create_life_record,
    delete_life_record,
    get_life_record,
    list_life_records,
    update_life_record,
)
from app.storage.db import open_database


def register_life_record_routes(app: FastAPI, db_path: str | Path, clock: Clock) -> None:
    @app.get(
        "/v1/life-records",
        response_model=LifeRecordListResponse,
        summary="读取用户维护的日常记录",
    )
    def list_records(
        request: Request,
        response: Response,
        start_date: str | None = Query(default=None, min_length=10, max_length=10),
        end_date: str | None = Query(default=None, min_length=10, max_length=10),
        limit: int = Query(50, ge=1, le=100),
    ) -> LifeRecordListResponse | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            records = list_life_records(
                connection, start_date=start_date, end_date=end_date, limit=limit
            )
        except ValueError:
            return error_response(400, "invalid_life_record_range", "日常记录日期范围无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return LifeRecordListResponse(records=[LifeRecordRecord(**item) for item in records])

    @app.get(
        "/v1/life-records/{record_id}",
        response_model=LifeRecordRecord,
        summary="读取一条日常记录",
    )
    def record_detail(
        request: Request,
        response: Response,
        record_id: str = PathParameter(..., min_length=1, max_length=120),
    ) -> LifeRecordRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            record = get_life_record(connection, record_id=record_id)
        except LifeRecordNotFound:
            return error_response(404, "not_found", "未找到日常记录")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return LifeRecordRecord(**record)

    @app.post(
        "/v1/life-records",
        status_code=201,
        response_model=LifeRecordRecord,
        summary="创建一条个人日常记录",
    )
    def create_record(
        payload: LifeRecordCreateRequest,
        request: Request,
        response: Response,
        idempotency_key: str = Header(
            ..., alias="Idempotency-Key", min_length=1, max_length=128
        ),
    ) -> LifeRecordRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            record = create_life_record(
                connection,
                entry_date=payload.entry_date,
                timezone_name=payload.timezone,
                title=payload.title,
                content=payload.content,
                conversation_use_enabled=payload.conversation_use_enabled,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except LifeRecordConflict:
            return error_response(409, "idempotency_conflict", "幂等键已用于不同的日常记录请求")
        except ValueError:
            return error_response(400, "invalid_life_record", "日常记录内容或日期无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return LifeRecordRecord(**record)

    @app.put(
        "/v1/life-records/{record_id}",
        response_model=LifeRecordRecord,
        summary="修改一条个人日常记录",
    )
    def update_record(
        payload: LifeRecordUpdateRequest,
        request: Request,
        response: Response,
        record_id: str = PathParameter(..., min_length=1, max_length=120),
        idempotency_key: str = Header(
            ..., alias="Idempotency-Key", min_length=1, max_length=128
        ),
    ) -> LifeRecordRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            record = update_life_record(
                connection,
                record_id=record_id,
                revision=payload.revision,
                entry_date=payload.entry_date,
                timezone_name=payload.timezone,
                title=payload.title,
                content=payload.content,
                idempotency_key=idempotency_key,
                now=clock.now(),
                conversation_use_enabled=payload.conversation_use_enabled,
            )
        except LifeRecordNotFound:
            return error_response(404, "not_found", "未找到日常记录")
        except LifeRecordConflict:
            return error_response(409, "life_record_conflict", "记录已变化或请求键冲突，请刷新后重试")
        except ValueError:
            return error_response(400, "invalid_life_record", "日常记录内容或日期无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return LifeRecordRecord(**record)

    @app.delete(
        "/v1/life-records/{record_id}",
        response_model=LifeRecordDeleteResponse,
        summary="删除一条个人日常记录",
    )
    def delete_record(
        request: Request,
        response: Response,
        revision: int = Query(..., ge=1),
        record_id: str = PathParameter(..., min_length=1, max_length=120),
        idempotency_key: str = Header(
            ..., alias="Idempotency-Key", min_length=1, max_length=128
        ),
    ) -> LifeRecordDeleteResponse | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = delete_life_record(
                connection,
                record_id=record_id,
                revision=revision,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except LifeRecordNotFound:
            return error_response(404, "not_found", "未找到日常记录")
        except LifeRecordConflict:
            return error_response(409, "life_record_conflict", "记录已变化或请求键冲突，请刷新后重试")
        except ValueError:
            return error_response(400, "invalid_life_record", "日常记录删除请求无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return LifeRecordDeleteResponse(**result)

