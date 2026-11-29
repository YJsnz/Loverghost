from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Header, Path as PathParameter, Query, Request, Response
from fastapi.responses import JSONResponse

from app.auth.guards import error_response, request_csrf_is_valid, require_session
from app.autonomy.intentions import (
    IntentionConflict,
    IntentionNotFound,
    create_intention,
    get_intention,
    list_intentions,
    record_feedback,
    transition_intention,
    update_user_intention,
)
from app.autonomy.schemas import (
    FeedbackCreateRequest,
    FeedbackRecord,
    IntentionCreateRequest,
    IntentionListResponse,
    IntentionRecord,
    IntentionTransitionRequest,
    IntentionUpdateRequest,
)
from app.clock import Clock
from app.storage.db import open_database


def register_autonomy_routes(app: FastAPI, db_path: str | Path, clock: Clock) -> None:
    @app.get(
        "/v1/intentions",
        response_model=IntentionListResponse,
        summary="读取持久意图",
    )
    def intentions(
        request: Request,
        response: Response,
        include_terminal: bool = False,
        limit: int = Query(50, ge=1, le=100),
    ) -> IntentionListResponse | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            result = list_intentions(connection, include_terminal=include_terminal, limit=limit)
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return IntentionListResponse(intentions=result)

    @app.get(
        "/v1/intentions/{id}",
        response_model=IntentionRecord,
        summary="读取单项待办或目标，包括已结束事项",
    )
    def get_one(
        request: Request,
        response: Response,
        id: str = PathParameter(..., min_length=1, max_length=120),
    ) -> IntentionRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            result = get_intention(connection, intention_id=id)
        except IntentionNotFound:
            return error_response(404, "not_found", "未找到待办或目标")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return IntentionRecord(**result)

    @app.post(
        "/v1/intentions",
        status_code=201,
        response_model=IntentionRecord,
        summary="创建待确认的持久意图",
    )
    def create(
        payload: IntentionCreateRequest,
        request: Request,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> IntentionRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = create_intention(
                connection,
                title=payload.title,
                goal=payload.goal,
                scope=payload.scope,
                due_at=payload.due_at,
                expires_at=payload.expires_at,
                priority=payload.priority,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except IntentionConflict:
            return error_response(409, "idempotency_conflict", "幂等键已用于不同的意图请求")
        except ValueError:
            return error_response(400, "invalid_intention", "意图内容或时间无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return IntentionRecord(**result)

    @app.put(
        "/v1/intentions/{id}",
        response_model=IntentionRecord,
        summary="编辑用户管理的待办或目标",
    )
    def update(
        payload: IntentionUpdateRequest,
        request: Request,
        response: Response,
        id: str = PathParameter(..., min_length=1, max_length=120),
        idempotency_key: str = Header(
            ..., alias="Idempotency-Key", min_length=1, max_length=128
        ),
    ) -> IntentionRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = update_user_intention(
                connection,
                intention_id=id,
                revision=payload.revision,
                title=payload.title,
                goal=payload.goal,
                due_at=payload.due_at,
                expires_at=payload.expires_at,
                priority=payload.priority,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except IntentionNotFound:
            return error_response(404, "not_found", "未找到待办或目标")
        except IntentionConflict:
            return error_response(409, "intention_conflict", "该事项已变化或当前状态不可编辑")
        except ValueError:
            return error_response(400, "invalid_intention", "待办、目标或时间无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return IntentionRecord(**result)

    @app.post(
        "/v1/intentions/{id}/transition",
        response_model=IntentionRecord,
        summary="确认、暂停、恢复或取消意图",
    )
    def change_intention(
        payload: IntentionTransitionRequest,
        request: Request,
        response: Response,
        id: str = PathParameter(..., min_length=1, max_length=120),
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> IntentionRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = transition_intention(
                connection,
                intention_id=id,
                revision=payload.revision,
                action=payload.action,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
        except IntentionNotFound:
            return error_response(404, "not_found", "未找到持久意图")
        except IntentionConflict:
            return error_response(409, "intention_conflict", "意图已变化或该状态流转无效")
        except ValueError:
            return error_response(400, "invalid_transition", "意图状态更新无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return IntentionRecord(**result)

    @app.post(
        "/v1/feedback",
        status_code=201,
        response_model=FeedbackRecord,
        summary="记录明确行为反馈",
    )
    def feedback(
        payload: FeedbackCreateRequest,
        request: Request,
        response: Response,
        idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=128),
    ) -> FeedbackRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = record_feedback(
                connection,
                action_id=payload.action_id,
                kind=payload.kind,
                idempotency_key=idempotency_key,
                now=clock.now(),
                timezone_name=app.state.settings.identity.timezone,
            )
        except IntentionNotFound:
            return error_response(404, "not_found", "未找到行为记录")
        except IntentionConflict:
            return error_response(409, "feedback_conflict", "该行为已有反馈或幂等键冲突")
        except ValueError:
            return error_response(400, "invalid_feedback", "反馈内容无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return FeedbackRecord(**result)
