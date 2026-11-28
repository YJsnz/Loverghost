from __future__ import annotations

from pathlib import Path
import time

from fastapi import FastAPI, Query, Request, Response
from fastapi.responses import JSONResponse

from app.admin.schemas import AdminOverview, AuditList, AuditRecord
from app.admin.service import ExportTooLarge, build_data_export, get_overview, list_audit
from app.autonomy.preferences import (
    AutonomyProfileConflict,
    AutonomyProfileSnapshot,
    AutonomyProfileUpdate,
    AutonomyProfileViolation,
    get_autonomy_profile,
    update_autonomy_profile,
)
from app.auth.guards import error_response, request_csrf_is_valid, require_session
from app.clock import Clock
from app.storage.db import open_database

MAX_EXPORT_BYTES = 25 * 1024 * 1024


def register_admin_routes(app: FastAPI, db_path: str | Path, clock: Clock) -> None:
    @app.get(
        "/v1/admin/autonomy-profile",
        response_model=AutonomyProfileSnapshot,
        summary="读取自主行为用户策略与服务器硬上限",
    )
    def admin_autonomy_profile(
        request: Request, response: Response
    ) -> AutonomyProfileSnapshot | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            result = get_autonomy_profile(
                connection,
                settings=request.app.state.settings,
                restore_quarantined=bool(request.app.state.restore_quarantined),
            )
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return result

    @app.put(
        "/v1/admin/autonomy-profile",
        response_model=AutonomyProfileSnapshot,
        summary="更新受服务器硬上限约束的自主行为用户策略",
    )
    def update_admin_autonomy_profile(
        payload: AutonomyProfileUpdate, request: Request, response: Response
    ) -> AutonomyProfileSnapshot | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = update_autonomy_profile(
                connection,
                update=payload,
                settings=request.app.state.settings,
                now=clock.now(),
                restore_quarantined=bool(request.app.state.restore_quarantined),
            )
        except AutonomyProfileConflict:
            return error_response(409, "profile_revision_conflict", "自主策略已被更新，请刷新后再保存。")
        except AutonomyProfileViolation as exc:
            return error_response(exc.status_code, exc.code, str(exc))
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return result

    @app.get("/v1/admin/overview", response_model=AdminOverview, summary="读取管理总览")
    def admin_overview(request: Request, response: Response) -> AdminOverview | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            chat_task = getattr(request.app.state, "chat_worker_task", None)
            autonomy_task = getattr(request.app.state, "autonomy_worker_task", None)
            autonomy_required = request.app.state.autonomy_worker.enabled
            worker_status = {
                "chat": bool(chat_task is not None and not chat_task.done()),
                "autonomy": bool(autonomy_task is not None and not autonomy_task.done()),
            }
            settings = request.app.state.settings
            channel_adapter = request.app.state.wechat_channel
            credentials_path = getattr(channel_adapter, "credentials_path", None)
            try:
                credentials_file_present = bool(
                    credentials_path is not None and Path(credentials_path).is_file()
                )
            except OSError:
                credentials_file_present = False
            management_status = {
                "runtime_seconds": max(
                    0, int(time.monotonic() - request.app.state.started_monotonic)
                ),
                "model_provider": settings.model.provider,
                "model_id": settings.model.model_id or "mock-v1",
                "autonomy_configured": settings.autonomy.enabled,
                "autonomy_enabled": bool(request.app.state.autonomy_worker.enabled),
                "autonomy_worker_running": worker_status["autonomy"],
                "autonomy_quarantined": bool(request.app.state.restore_quarantined),
                "learning_enabled": settings.learning.enabled,
                "wechat_enabled": settings.channels.wechat_enabled,
                "wechat_credentials_file_present": credentials_file_present,
                "wechat_connected": bool(getattr(channel_adapter, "connected", False)),
                "wechat_proactive_enabled": settings.channels.wechat_proactive_enabled,
            }
            autonomy_profile = get_autonomy_profile(
                connection,
                settings=settings,
                restore_quarantined=bool(request.app.state.restore_quarantined),
            )
            result = get_overview(
                connection,
                now=clock.now(),
                timezone_name=request.app.state.settings.identity.timezone,
                worker_status=worker_status,
                autonomy_required=autonomy_required,
                management_status=management_status,
                effective_daily_budget_micro=autonomy_profile.effective.daily_model_budget_micro,
                effective_monthly_budget_micro=autonomy_profile.effective.monthly_model_budget_micro,
            )
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return AdminOverview(**result)

    @app.get("/v1/admin/audit", response_model=AuditList, summary="读取脱敏审计摘要")
    def admin_audit(
        request: Request,
        response: Response,
        limit: int = Query(50, ge=1, le=100),
    ) -> AuditList | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            entries = list_audit(connection, limit)
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return AuditList(entries=[AuditRecord(**entry) for entry in entries])

    @app.get("/v1/admin/export", summary="导出个人数据但排除认证凭据")
    def admin_export(request: Request) -> Response:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            schema_version = connection.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
            content = build_data_export(
                connection,
                generated_at=clock.now().isoformat(timespec="microseconds"),
                schema_version=int(schema_version or 0),
                max_bytes=MAX_EXPORT_BYTES,
            )
        except ExportTooLarge:
            return error_response(413, "export_too_large", "数据导出超过本机大小上限")
        finally:
            connection.close()
        return Response(
            content=content,
            media_type="application/json; charset=utf-8",
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": 'attachment; filename="loverghost-personal-data.json"',
                "X-Content-Type-Options": "nosniff",
            },
        )
