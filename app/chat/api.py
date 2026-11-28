from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse

from app.auth.guards import error_response, request_csrf_is_valid, require_session
from app.chat.schemas import (
    ChatEventStatus,
    ChatHistory,
    ChatMessageRequest,
    EnqueuedMessage,
)
from app.chat.store import (
    IdempotencyConflict,
    InvalidCursor,
    enqueue_message,
    get_event_status,
    list_messages,
)
from app.clock import Clock
from app.storage.db import open_database


def register_chat_routes(app: FastAPI, db_path: str | Path, clock: Clock) -> None:
    @app.post(
        "/v1/chat/messages",
        status_code=202,
        response_model=EnqueuedMessage,
        summary="提交聊天消息",
    )
    def submit_message(
        payload: ChatMessageRequest,
        request: Request,
        response: Response,
        idempotency_key: str = Header(
            ..., alias="Idempotency-Key", min_length=1, max_length=128
        ),
    ) -> EnqueuedMessage | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            try:
                result = enqueue_message(
                    connection,
                    conversation_id=payload.conversation_id,
                    text=payload.text,
                    idempotency_key=idempotency_key,
                    now=clock.now(),
                )
            except IdempotencyConflict:
                return error_response(
                    409,
                    "idempotency_conflict",
                    "Idempotency-Key 已用于不同的请求",
                )
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return EnqueuedMessage(
            event_id=result.event_id,
            message_id=result.message_id,
            status=result.status,
        )

    @app.get(
        "/v1/chat/messages",
        response_model=ChatHistory,
        summary="读取聊天历史",
    )
    def message_history(
        request: Request,
        response: Response,
        conversation_id: str = Query(..., min_length=1, max_length=80),
        limit: int = Query(30, ge=1, le=100),
        cursor: str | None = Query(None, max_length=512),
    ) -> ChatHistory | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            messages, next_cursor = list_messages(
                connection,
                conversation_id=conversation_id,
                limit=limit,
                cursor=cursor,
            )
        except InvalidCursor:
            return error_response(400, "invalid_cursor", "分页游标无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return ChatHistory(messages=messages, next_cursor=next_cursor)

    @app.get(
        "/v1/chat/events/{event_id}",
        response_model=ChatEventStatus,
        summary="读取聊天处理状态",
    )
    def chat_event_status(
        event_id: str,
        request: Request,
        response: Response,
    ) -> ChatEventStatus | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            event = get_event_status(connection, event_id)
            if event is None:
                return error_response(404, "not_found", "未找到聊天事件")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return ChatEventStatus(**event)
