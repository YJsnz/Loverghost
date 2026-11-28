from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Header, Path, Query, Request, Response
from fastapi.responses import JSONResponse

from app.auth.guards import error_response, request_csrf_is_valid, require_session
from app.clock import Clock
from app.state.self_model import get_self_state
from app.storage.db import open_database
from app.world import (
    WorldEventConflict,
    WorldEventNotFound,
    create_world_event,
    correct_world_event,
    get_world_event,
    list_world_events,
    update_world_event_status,
)
from app.world_schemas import (
    SelfStateResponse,
    WorldEventCorrectionRequest,
    WorldEventCreateRequest,
    WorldEventListResponse,
    WorldEventRecord,
    WorldEventStatusChangeRequest,
)


def register_world_routes(app: FastAPI, db_path: str | Path, clock: Clock) -> None:
    @app.get("/v1/state", response_model=SelfStateResponse, summary="读取自我状态与已验证活动")
    def state(request: Request, response: Response) -> SelfStateResponse | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            result = get_self_state(connection, now=clock.now())
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return SelfStateResponse(**result)

    @app.get(
        "/v1/world/events",
        response_model=WorldEventListResponse,
        summary="读取生活事件和近期安排",
    )
    def events(
        request: Request,
        response: Response,
        include_cancelled: bool = False,
        limit: int = Query(100, ge=1, le=100),
    ) -> WorldEventListResponse | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            records = list_world_events(
                connection,
                now=clock.now(),
                include_cancelled=include_cancelled,
                limit=limit,
            )
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return WorldEventListResponse(events=records)

    @app.get(
        "/v1/world/events/{event_id}",
        response_model=WorldEventRecord,
        summary="读取一项生活事件",
    )
    def event_detail(
        request: Request,
        response: Response,
        event_id: str = Path(..., min_length=1, max_length=120),
    ) -> WorldEventRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            record = get_world_event(connection, event_id=event_id, now=clock.now())
        except WorldEventNotFound:
            return error_response(404, "not_found", "未找到生活安排")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return WorldEventRecord(**record)

    @app.post(
        "/v1/world/events",
        status_code=201,
        response_model=WorldEventRecord,
        summary="记录一项明确安排",
    )
    def create_event(
        payload: WorldEventCreateRequest,
        request: Request,
        response: Response,
        idempotency_key: str = Header(
            ..., alias="Idempotency-Key", min_length=1, max_length=128
        ),
    ) -> WorldEventRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = create_world_event(
                connection,
                title=payload.title,
                start_at=payload.start_at,
                end_at=payload.end_at,
                time_precision=payload.time_precision,
                timezone_name=payload.timezone,
                source_event_id=payload.source_event_id,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except WorldEventConflict:
            return error_response(409, "idempotency_conflict", "幂等键已用于不同的安排")
        except ValueError:
            return error_response(400, "invalid_world_event", "安排内容或来源无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return WorldEventRecord(**result)

    @app.patch(
        "/v1/world/events/{event_id}",
        response_model=WorldEventRecord,
        summary="更新生活事件状态",
    )
    def change_event_status(
        payload: WorldEventStatusChangeRequest,
        request: Request,
        response: Response,
        event_id: str = Path(..., min_length=1, max_length=120),
        idempotency_key: str = Header(
            ..., alias="Idempotency-Key", min_length=1, max_length=128
        ),
    ) -> WorldEventRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = update_world_event_status(
                connection,
                event_id=event_id,
                status=payload.status,
                revision=payload.revision,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except WorldEventNotFound:
            return error_response(404, "not_found", "未找到生活安排")
        except WorldEventConflict:
            return error_response(409, "event_conflict", "安排已变化或请求键冲突，请刷新后重试")
        except ValueError:
            return error_response(400, "invalid_world_event", "安排状态无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return WorldEventRecord(**result)

    @app.put(
        "/v1/world/events/{event_id}",
        response_model=WorldEventRecord,
        summary="更正一项生活安排并保留历史版本",
    )
    def correct_event(
        payload: WorldEventCorrectionRequest,
        request: Request,
        response: Response,
        event_id: str = Path(..., min_length=1, max_length=120),
        idempotency_key: str = Header(
            ..., alias="Idempotency-Key", min_length=1, max_length=128
        ),
    ) -> WorldEventRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = correct_world_event(
                connection,
                event_id=event_id,
                revision=payload.revision,
                title=payload.title,
                start_at=payload.start_at,
                end_at=payload.end_at,
                time_precision=payload.time_precision,
                timezone_name=payload.timezone,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except WorldEventNotFound:
            return error_response(404, "not_found", "未找到生活安排")
        except WorldEventConflict:
            return error_response(409, "event_conflict", "安排已变化或请求键冲突，请刷新后重试")
        except ValueError:
            return error_response(400, "invalid_world_event", "安排内容、日期或时区无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return WorldEventRecord(**result)
