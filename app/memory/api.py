from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse

from app.auth.guards import error_response, request_csrf_is_valid, require_session
from app.clock import Clock
from app.memory.schemas import (
    DeletionConfirmRequest,
    DeletionPreviewRequest,
    DeletionPreviewResponse,
    DeletionResultResponse,
    MemoryChangeRequest,
    MemoryConsolidationCandidateList,
    MemoryCreateRequest,
    MemoryListResponse,
    MemoryMergeRequest,
    MemoryMergeResponse,
    MemoryRecord,
)
from app.memory.deletion import (
    DeletionConflict,
    DeletionNotFound,
    confirm_deletion,
    preview_deletion,
)
from app.memory.store import (
    MemoryConflict,
    MemoryNotFound,
    correct_memory,
    get_memory,
    list_consolidation_candidates,
    list_memories,
    merge_equivalent_memories,
    propose_memory,
    review_memory,
)
from app.storage.db import open_database
from app.storage.deletion_journal import journal_path as database_journal_path


def register_memory_routes(app: FastAPI, db_path: str | Path, clock: Clock) -> None:
    @app.get(
        "/v1/memories/consolidation-candidates",
        response_model=MemoryConsolidationCandidateList,
        summary="列出需要人工判断的同字段记忆候选",
    )
    def memory_consolidation_candidates(
        request: Request,
        response: Response,
        limit: int = Query(30, ge=1, le=100),
    ) -> MemoryConsolidationCandidateList | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            candidates = list_consolidation_candidates(connection, limit=limit)
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return MemoryConsolidationCandidateList(candidates=candidates)

    @app.get("/v1/memories", response_model=MemoryListResponse, summary="搜索与查看记忆")
    def memories(
        request: Request,
        response: Response,
        query: str = Query("", max_length=200),
        status: str | None = Query(None, pattern="^(proposed|active|superseded|rejected)$"),
        limit: int = Query(30, ge=1, le=100),
    ) -> MemoryListResponse | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            records = list_memories(
                connection,
                now=clock.now(),
                query=query,
                status=status,
                limit=limit,
            )
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return MemoryListResponse(memories=records)

    @app.post(
        "/v1/memories",
        status_code=201,
        response_model=MemoryRecord,
        summary="建立待确认记忆候选",
    )
    def create_memory(
        payload: MemoryCreateRequest,
        request: Request,
        response: Response,
    ) -> MemoryRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌無效")
            connection.execute("BEGIN IMMEDIATE")
            memory_id = propose_memory(
                connection,
                memory_type=payload.type,
                subject=payload.subject,
                predicate=payload.predicate,
                object_value=payload.object,
                source_event_id=payload.source_event_id,
                explicit=True,
                confidence=1.0,
                importance=payload.importance,
                now=clock.now(),
            )
            if memory_id is None:
                connection.rollback()
                return error_response(409, "memory_suppressed", "该来源已设置不再提取此类记忆")
            connection.commit()
            result = get_memory(connection, memory_id)
            assert result is not None
        except ValueError:
            connection.rollback()
            return error_response(400, "invalid_memory", "记忆来源或内容无效")
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return MemoryRecord(**result)

    @app.post(
        "/v1/memories/{memory_id}/merge",
        response_model=MemoryMergeResponse,
        summary="经用户确认后归并同义记忆并保留双方证据",
    )
    def merge_memory_candidate(
        payload: MemoryMergeRequest,
        request: Request,
        response: Response,
        memory_id: str,
        idempotency_key: str = Header(
            ..., alias="Idempotency-Key", min_length=1, max_length=128
        ),
    ) -> MemoryMergeResponse | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            primary = merge_equivalent_memories(
                connection,
                primary_id=memory_id,
                primary_revision=payload.primary_revision,
                duplicate_id=payload.duplicate_memory_id,
                duplicate_revision=payload.duplicate_revision,
                confirm_same_meaning=payload.confirm_same_meaning,
                idempotency_key=idempotency_key,
                now=clock.now(),
            )
            absorbed = get_memory(connection, payload.duplicate_memory_id)
            if absorbed is None:
                return error_response(404, "memory_not_found", "没有找到待归并的记忆")
        except MemoryNotFound:
            return error_response(404, "memory_not_found", "没有找到待归并的记忆")
        except MemoryConflict:
            return error_response(409, "memory_merge_conflict", "记忆已变化或归并条件不成立，请刷新后核对")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return MemoryMergeResponse(primary=primary, absorbed=absorbed)

    @app.post(
        "/v1/deletions/preview",
        response_model=DeletionPreviewResponse,
        summary="预览记忆删除范围",
    )
    def deletion_preview(
        payload: DeletionPreviewRequest,
        request: Request,
        response: Response,
    ) -> DeletionPreviewResponse | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = preview_deletion(
                connection,
                memory_id=payload.object_id,
                include_sources=payload.include_sources,
                now=clock.now(),
            )
        except DeletionNotFound:
            return error_response(404, "not_found", "未找到可删除的记忆")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return DeletionPreviewResponse(**result)

    @app.post(
        "/v1/deletions/confirm",
        response_model=DeletionResultResponse,
        summary="确认删除预览中的记忆",
    )
    def deletion_confirm(
        payload: DeletionConfirmRequest,
        request: Request,
        response: Response,
        idempotency_key: str = Header(
            ..., alias="Idempotency-Key", min_length=1, max_length=128
        ),
    ) -> DeletionResultResponse | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = confirm_deletion(
                connection,
                preview_token=payload.preview_token,
                idempotency_key=idempotency_key,
                now=clock.now(),
                journal_path=database_journal_path(db_path),
            )
        except DeletionNotFound:
            return error_response(404, "not_found", "删除预览不存在")
        except DeletionConflict:
            return error_response(409, "deletion_conflict", "删除预览已过期、已使用或范围已变化")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return DeletionResultResponse(**result)

    @app.patch(
        "/v1/memories/{memory_id}",
        response_model=MemoryRecord,
        summary="确认、拒绝或更正记忆",
    )
    def change_memory(
        memory_id: str,
        payload: MemoryChangeRequest,
        request: Request,
        response: Response,
    ) -> MemoryRecord | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            if payload.action == "correct":
                result = correct_memory(
                    connection,
                    memory_id=memory_id,
                    revision=payload.revision,
                    object_value=payload.object or {},
                    now=clock.now(),
                )
            else:
                result = review_memory(
                    connection,
                    memory_id=memory_id,
                    revision=payload.revision,
                    status="active" if payload.action == "confirm" else "rejected",
                    now=clock.now(),
                )
        except MemoryNotFound:
            return error_response(404, "not_found", "未找到这条记忆")
        except MemoryConflict:
            return error_response(409, "revision_conflict", "记忆已变化，请刷新后重试")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return MemoryRecord(**result)
