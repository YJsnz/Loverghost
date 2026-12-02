from __future__ import annotations

from pathlib import Path
import time

from fastapi import FastAPI, Query, Request, Response
from fastapi.responses import JSONResponse

from app.admin.schemas import (
    AdminOverview,
    AuditList,
    AuditRecord,
    ResearchReadinessReport,
)
from app.admin.service import ExportTooLarge, build_data_export, get_overview, list_audit
from app.admin.server_policy import (
    ServerPolicyConflict,
    ServerPolicySnapshot,
    ServerPolicyUpdate,
    ServerPolicyViolation,
    read_server_policy,
    server_policy_capabilities,
    update_server_policy,
)
from app.admin.research_readiness import build_research_readiness
from app.cognition.weekly_digest import (
    WeeklyDigestConfigUpdate,
    WeeklyDigestConflict,
    WeeklyDigestSnapshot,
    get_weekly_digest_snapshot,
    update_weekly_digest_config,
)
from app.autonomy.preferences import (
    AutonomyProfileConflict,
    AutonomyProfileSnapshot,
    AutonomyProfileUpdate,
    AutonomyProfileViolation,
    get_autonomy_profile,
    update_autonomy_profile,
)
from app.autonomy.health import read_autonomy_health
from app.auth.guards import error_response, request_csrf_is_valid, require_session
from app.clock import Clock
from app.storage.db import open_database

MAX_EXPORT_BYTES = 25 * 1024 * 1024


def register_admin_routes(app: FastAPI, db_path: str | Path, clock: Clock) -> None:
    @app.post(
        "/v1/admin/research-readiness/check",
        response_model=ResearchReadinessReport,
        summary="显式检查自主研究配置与固定服务主机 TLS 连通性",
    )
    def admin_research_readiness(
        request: Request, response: Response
    ) -> ResearchReadinessReport | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            report = build_research_readiness(
                settings=request.app.state.settings,
                personal_profile=get_autonomy_profile(
                    connection,
                    settings=request.app.state.settings,
                    restore_quarantined=bool(request.app.state.restore_quarantined),
                ),
                restore_quarantined=bool(request.app.state.restore_quarantined),
            )
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return report

    @app.get(
        "/v1/admin/server-policy",
        response_model=ServerPolicySnapshot,
        summary="读取手机可管理的服务器级权限上限",
    )
    def admin_server_policy(
        request: Request, response: Response
    ) -> ServerPolicySnapshot | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            channel = request.app.state.wechat_channel
            result = read_server_policy(
                connection,
                settings=request.app.state.settings,
                capabilities=server_policy_capabilities(
                    wechat_credentials_path=getattr(channel, "credentials_path", None),
                ),
            )
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return result

    @app.put(
        "/v1/admin/server-policy",
        response_model=ServerPolicySnapshot,
        summary="更新服务器级权限上限",
    )
    async def update_admin_server_policy(
        payload: ServerPolicyUpdate, request: Request, response: Response
    ) -> ServerPolicySnapshot | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            channel = request.app.state.wechat_channel
            capabilities = server_policy_capabilities(
                wechat_credentials_path=getattr(channel, "credentials_path", None),
            )
            result = update_server_policy(
                connection,
                update=payload,
                settings=request.app.state.settings,
                capabilities=capabilities,
                now=clock.now(),
            )
        except ServerPolicyConflict:
            return error_response(409, "server_policy_revision_conflict", "服务器权限已在其他页面更新，请刷新后重试。")
        except ServerPolicyViolation as exc:
            return error_response(exc.status_code, exc.code, str(exc))
        finally:
            connection.close()
        try:
            await request.app.state.apply_server_policy(result.policy)
        except Exception:
            return error_response(503, "server_policy_runtime_apply_failed", "权限已保存，但运行时应用失败；请刷新状态并重启服务器。")
        response.headers["Cache-Control"] = "no-store"
        return result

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

    @app.get(
        "/v1/admin/weekly-digest",
        response_model=WeeklyDigestSnapshot,
        summary="读取每周专题周报设置与生成记录",
    )
    def get_admin_weekly_digest(request: Request, response: Response) -> WeeklyDigestSnapshot | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            result = get_weekly_digest_snapshot(
                connection, timezone_name=request.app.state.settings.identity.timezone
            )
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return result

    @app.put(
        "/v1/admin/weekly-digest",
        response_model=WeeklyDigestSnapshot,
        summary="更新每周专题周报计划；保存时不会调用外部服务",
    )
    def update_admin_weekly_digest(
        payload: WeeklyDigestConfigUpdate, request: Request, response: Response
    ) -> WeeklyDigestSnapshot | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            _revision, _config, cancelled = update_weekly_digest_config(
                connection,
                update=payload,
                now=clock.now(),
                timezone_name=request.app.state.settings.identity.timezone,
            )
            result = get_weekly_digest_snapshot(
                connection,
                timezone_name=request.app.state.settings.identity.timezone,
                cancelled_pending_count=cancelled,
            )
        except WeeklyDigestConflict:
            return error_response(409, "weekly_digest_revision_conflict", "周报设置已在其他页面更新，请刷新后重试。")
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
            autonomy_worker = request.app.state.autonomy_worker
            autonomy_required = autonomy_worker.enabled
            autonomy_health = read_autonomy_health(connection)
            autonomy_failures = int(
                autonomy_health["consecutive_failures"]
                if autonomy_health is not None
                else autonomy_worker.autonomy_consecutive_failures
            )
            worker_status = {
                "chat": bool(chat_task is not None and not chat_task.done()),
                "autonomy": bool(
                    autonomy_required
                    and autonomy_task is not None
                    and not autonomy_task.done()
                    and autonomy_failures == 0
                ),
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
                "autonomy_enabled": bool(autonomy_worker.enabled),
                "autonomy_worker_running": bool(
                    autonomy_required and autonomy_task is not None and not autonomy_task.done()
                ),
                "autonomy_worker_state": (
                    autonomy_health["state"] if autonomy_health is not None
                    else autonomy_worker.autonomy_worker_state
                ),
                "autonomy_worker_last_error_code": (
                    autonomy_health["last_error_code"] if autonomy_health is not None
                    else autonomy_worker.autonomy_last_error_code
                ),
                "autonomy_worker_last_error_at": (
                    autonomy_health["last_error_at"] if autonomy_health is not None
                    else autonomy_worker.autonomy_last_error_at
                ),
                "autonomy_worker_consecutive_failures": autonomy_failures,
                "autonomy_worker_last_success_at": (
                    autonomy_health["last_tick_succeeded_at"] if autonomy_health is not None
                    else autonomy_worker.autonomy_last_success_at
                ),
                "autonomy_worker_start_count": (
                    autonomy_health["start_count"] if autonomy_health is not None
                    else autonomy_worker.autonomy_worker_start_count
                ),
                "autonomy_worker_total_ticks": (
                    autonomy_health["total_ticks"] if autonomy_health is not None
                    else autonomy_worker.autonomy_worker_total_ticks
                ),
                "autonomy_worker_tick_in_progress": bool(
                    autonomy_health["tick_in_progress"] if autonomy_health is not None else False
                ),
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
