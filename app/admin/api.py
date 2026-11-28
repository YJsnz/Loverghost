from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Query, Request, Response
from fastapi.responses import JSONResponse

from app.admin.schemas import AdminOverview, AuditList, AuditRecord
from app.admin.service import ExportTooLarge, build_data_export, get_overview, list_audit
from app.auth.guards import error_response, require_session
from app.clock import Clock
from app.storage.db import open_database

MAX_EXPORT_BYTES = 25 * 1024 * 1024


def register_admin_routes(app: FastAPI, db_path: str | Path, clock: Clock) -> None:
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
            result = get_overview(
                connection,
                now=clock.now(),
                timezone_name=request.app.state.settings.identity.timezone,
                worker_status=worker_status,
                autonomy_required=autonomy_required,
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
