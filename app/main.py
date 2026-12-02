from __future__ import annotations

import os
import asyncio
import logging
import sqlite3
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import AsyncIterator
from uuid import UUID

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.admin.api import register_admin_routes
from app.admin.server_policy import (
    ServerPolicy,
    apply_server_policy,
    read_server_policy,
    server_policy_capabilities,
)
from app.autonomy.api import register_autonomy_routes
from app.autonomy.worker import AutonomyWorker
from app.autonomy.intentions import recover_wechat_outbox
from app.autonomy.care_message import recover_interrupted_care_drafts
from app.cognition.research import ResearchWorker
from app.cognition.weekly_digest import WeeklyDigestWorker
from app.cognition.api import register_cognition_routes
from app.cognition.web_search import create_web_search_provider
from app.auth.api import register_auth_routes
from app.channels.base import ChannelAdapter, InboundMessage, OutboundMessage
from app.channels.weixin import (
    OWNER_CONVERSATION_ID,
    WeixinChannelAdapter,
    default_credentials_path,
)
from app.chat.api import register_chat_routes
from app.chat.store import (
    IdempotencyConflict,
    enqueue_message,
    get_assistant_reply,
    get_event_status,
    recover_unknown_deliveries,
    update_delivery_status,
)
from app.chat.worker import ChatWorker
from app.clock import Clock, SystemClock
from app.memory.api import register_memory_routes
from app.life_records_api import register_life_record_routes
from app.growth.api import register_growth_routes
from app.life_review_api import register_life_review_routes
from app.providers.factory import create_model_provider
from app.settings import Settings, load_settings
from app.storage.db import open_database, SCHEMA_VERSION
from app.world_api import register_world_routes


LOGGER = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    db_path: str | Path | None = None,
    clock: Clock | None = None,
    secure_cookies: bool | None = None,
    wechat_channel: ChannelAdapter | None = None,
) -> FastAPI:
    app_settings = settings or load_settings()
    database_path = db_path or os.environ.get("LIFEAGENT_DB", "./data/loverghost.db")
    app_clock = clock or SystemClock()
    channel_adapter = wechat_channel or WeixinChannelAdapter(default_credentials_path())
    worker = ChatWorker(
        database_path,
        app_clock,
        provider=create_model_provider(app_settings),
        timeout_seconds=app_settings.model.timeout_seconds,
        max_retries=app_settings.model.max_retries,
        max_input_tokens=app_settings.model.max_input_tokens,
        max_output_tokens=app_settings.model.max_output_tokens,
        daily_budget_micro=app_settings.budget.daily_micro,
        monthly_budget_micro=app_settings.budget.monthly_micro,
        budget_timezone=app_settings.identity.timezone,
        user_timezone=app_settings.identity.timezone,
        history_retention_days=app_settings.memory.raw_chat_retention_days,
        settings=app_settings,
    )
    search_provider = create_web_search_provider(app_settings)
    research_worker = ResearchWorker(
        database_path, app_clock, app_settings, worker.provider,
        search_provider=search_provider,
    )
    weekly_digest_worker = WeeklyDigestWorker(
        database_path, app_clock, app_settings, worker.provider,
        search_provider=search_provider,
    )
    autonomy_worker = AutonomyWorker(
        database_path,
        app_clock,
        enabled=app_settings.autonomy.enabled,
        tick_seconds=app_settings.autonomy.tick_seconds,
        allowed_categories=tuple(app_settings.autonomy.allowed_categories),
        timezone_name=app_settings.identity.timezone,
        quiet_start=app_settings.autonomy.quiet_start,
        quiet_end=app_settings.autonomy.quiet_end,
        max_messages_daily=app_settings.autonomy.max_nonessential_messages_daily,
        minimum_interval_minutes=app_settings.autonomy.min_message_interval_minutes,
        budget_available_micro=app_settings.budget.daily_micro,
        notify_threshold=app_settings.autonomy.notify_threshold,
        research_worker=research_worker,
        weekly_digest_worker=weekly_digest_worker,
        wechat_adapter=channel_adapter,
        wechat_proactive_enabled=(app_settings.channels.wechat_enabled and app_settings.channels.wechat_proactive_enabled),
        share_channel=("personal_wechat" if app_settings.channels.wechat_enabled and app_settings.channels.wechat_proactive_enabled else None),
        provider=worker.provider,
        settings=app_settings,
    )
    runtime = {
        "stop": None,
        "autonomy_stop": None,
        "wechat_started": False,
    }

    def sync_runtime_workers() -> None:
        worker.daily_budget_micro = app_settings.budget.daily_micro
        worker.monthly_budget_micro = app_settings.budget.monthly_micro
        autonomy_worker.enabled = (
            app_settings.autonomy.enabled and not app.state.restore_quarantined
        )
        autonomy_worker.budget_available_micro = app_settings.budget.daily_micro
        autonomy_worker.notify_threshold = app_settings.autonomy.notify_threshold
        autonomy_worker.wechat_proactive_enabled = (
            app_settings.channels.wechat_enabled
            and app_settings.channels.wechat_proactive_enabled
        )
        autonomy_worker.share_channel = (
            "personal_wechat"
            if autonomy_worker.wechat_proactive_enabled
            else None
        )
        research_worker.search_provider = create_web_search_provider(app_settings)
        weekly_digest_worker.search_provider = research_worker.search_provider

    async def apply_runtime_server_policy(policy: ServerPolicy) -> None:
        previous_wechat_enabled = app_settings.channels.wechat_enabled
        apply_server_policy(app_settings, policy)
        sync_runtime_workers()
        if runtime["stop"] is None:
            return

        if (
            previous_wechat_enabled
            and not app_settings.channels.wechat_enabled
            and runtime["wechat_started"]
        ):
            await channel_adapter.close()
            runtime["wechat_started"] = False

        task = app.state.autonomy_worker_task
        if autonomy_worker.enabled and (task is None or task.done()):
            autonomy_stop = asyncio.Event()
            runtime["autonomy_stop"] = autonomy_stop
            task = asyncio.create_task(
                autonomy_worker.serve(autonomy_stop), name="loverghost-autonomy-worker"
            )
            app.state.autonomy_worker_task = task
        elif not autonomy_worker.enabled and task is not None:
            autonomy_stop = runtime["autonomy_stop"]
            if autonomy_stop is not None:
                autonomy_stop.set()
            await task
            app.state.autonomy_worker_task = None
            runtime["autonomy_stop"] = None

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        _app.state.started_monotonic = time.monotonic()
        connection = open_database(database_path)
        try:
            policy_snapshot = read_server_policy(
                connection,
                settings=app_settings,
                capabilities=server_policy_capabilities(
                    wechat_credentials_path=getattr(
                        channel_adapter, "credentials_path", None
                    ),
                ),
            )
            apply_server_policy(app_settings, policy_snapshot.policy)
            recover_unknown_deliveries(connection, channel="personal_wechat")
            recover_wechat_outbox(connection, now=app_clock.now())
            has_care_drafts = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='proactive_message_drafts'"
            ).fetchone()
            if has_care_drafts:
                recover_interrupted_care_drafts(database_path, clock=app_clock)
            quarantine = bool(
                connection.execute(
                    "SELECT restore_quarantined FROM runtime_controls WHERE id=1"
                ).fetchone()[0]
            )
        except sqlite3.Error:
            quarantine = False
        finally:
            connection.close()
        _app.state.restore_quarantined = quarantine
        sync_runtime_workers()
        autonomy_worker.enabled = app_settings.autonomy.enabled and not quarantine
        if not quarantine:
            research_worker.recover()
            weekly_digest_worker.recover()
        stop = asyncio.Event()
        runtime["stop"] = stop
        async def handle_wechat_inbound(message: InboundMessage) -> None:
            connection = open_database(database_path)
            try:
                try:
                    enqueued = enqueue_message(
                        connection,
                        conversation_id=OWNER_CONVERSATION_ID,
                        text=message.text,
                        idempotency_key=message.provider_event_id,
                        now=app_clock.now(),
                        source="personal_wechat",
                        channel="personal_wechat",
                        sender_ref="owner",
                    )
                except IdempotencyConflict:
                    return
            finally:
                connection.close()

            for _ in range(600):
                connection = open_database(database_path)
                try:
                    event = get_event_status(
                        connection,
                        enqueued.event_id,
                        source="personal_wechat",
                    )
                    if event is None or event["status"] == "dead":
                        return
                    if event["status"] == "done":
                        reply = get_assistant_reply(
                            connection,
                            enqueued.event_id,
                            source="personal_wechat",
                        )
                        if reply is None or reply["delivery_status"] != "available":
                            return
                        if not update_delivery_status(
                            connection,
                            reply["message_id"],
                            status="sending",
                        ):
                            return
                        break
                finally:
                    connection.close()
                await asyncio.sleep(0.1)
            else:
                return

            try:
                delivery = await channel_adapter.send(
                    OutboundMessage(
                        message_id=UUID(reply["message_id"]),
                        channel="personal_wechat",
                        target_ref="owner",
                        text=reply["content"],
                    ),
                    message.provider_event_id,
                )
                delivery_status = delivery.status
            except asyncio.CancelledError:
                delivery_status = "unknown"
                raise
            except Exception:
                delivery_status = "unknown"
            finally:
                connection = open_database(database_path)
                try:
                    update_delivery_status(
                        connection,
                        reply["message_id"],
                        status=delivery_status,
                    )
                finally:
                    connection.close()
            if delivery_status == "sent":
                try:
                    autonomy_worker.note_chat_reply_delivered(reply["message_id"])
                except (sqlite3.Error, ValueError):
                    LOGGER.warning("conversation_followup_schedule_failed")
                with suppress(Exception):
                    await autonomy_worker.flush_pending_wechat()

        worker_task = asyncio.create_task(worker.serve(stop), name="loverghost-chat-worker")
        _app.state.chat_worker_task = worker_task
        if autonomy_worker.enabled:
            autonomy_stop = asyncio.Event()
            runtime["autonomy_stop"] = autonomy_stop
            _app.state.autonomy_worker_task = asyncio.create_task(
                autonomy_worker.serve(autonomy_stop), name="loverghost-autonomy-worker"
            )
        else:
            _app.state.autonomy_worker_task = None
        try:
            if app_settings.channels.wechat_enabled and not quarantine:
                await channel_adapter.start(handle_wechat_inbound)
                runtime["wechat_started"] = True
            yield
        finally:
            stop.set()
            autonomy_stop = runtime["autonomy_stop"]
            if autonomy_stop is not None:
                autonomy_stop.set()
            if runtime["wechat_started"]:
                await channel_adapter.close()
            worker_task.cancel()
            with suppress(asyncio.CancelledError):
                await worker_task
            autonomy_task = _app.state.autonomy_worker_task
            if autonomy_task is not None:
                with suppress(asyncio.CancelledError):
                    await autonomy_task
            _app.state.chat_worker_task = None
            _app.state.autonomy_worker_task = None
            runtime["stop"] = None
            runtime["autonomy_stop"] = None
            runtime["wechat_started"] = False

    app = FastAPI(
        title="LoverGhost",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.db_path = str(database_path)
    app.state.settings = app_settings
    app.state.clock = app_clock
    app.state.chat_worker = worker
    app.state.autonomy_worker = autonomy_worker
    app.state.weekly_digest_worker = weekly_digest_worker
    app.state.wechat_channel = channel_adapter
    app.state.apply_server_policy = apply_runtime_server_policy
    app.state.chat_worker_task = None
    app.state.autonomy_worker_task = None
    app.state.restore_quarantined = False
    app.state.started_monotonic = time.monotonic()

    web_root = Path(__file__).resolve().parent / "web"
    app.mount(
        "/static",
        StaticFiles(directory=str(web_root / "static")),
        name="static",
    )

    @app.get("/", include_in_schema=False)
    def web_home() -> FileResponse:
        return FileResponse(
            web_root / "index.html",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/manifest.webmanifest", include_in_schema=False)
    def pwa_manifest() -> FileResponse:
        return FileResponse(
            web_root / "manifest.webmanifest",
            media_type="application/manifest+json",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/sw.js", include_in_schema=False)
    def pwa_service_worker() -> FileResponse:
        return FileResponse(
            web_root / "service-worker.js",
            media_type="application/javascript",
            headers={
                "Cache-Control": "no-cache",
                "Service-Worker-Allowed": "/",
                "X-Content-Type-Options": "nosniff",
            },
        )

    register_auth_routes(app, database_path, app.state.clock, secure_cookies)
    register_chat_routes(app, database_path, app.state.clock)
    register_memory_routes(app, database_path, app.state.clock)
    register_world_routes(app, database_path, app.state.clock)
    register_life_record_routes(app, database_path, app.state.clock)
    register_life_review_routes(app, database_path, app.state.clock)
    register_autonomy_routes(app, database_path, app.state.clock)
    register_growth_routes(app, database_path, app.state.clock)
    register_cognition_routes(app, database_path, app.state.clock)
    register_admin_routes(app, database_path, app.state.clock)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", response_model=None)
    def readyz() -> dict[str, str] | JSONResponse:
        connection = open_database(database_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            schema_version = connection.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
            connection.rollback()
            healthy_database = schema_version == SCHEMA_VERSION
        except sqlite3.Error:
            healthy_database = False
        finally:
            connection.close()
        chat_task = app.state.chat_worker_task
        autonomy_task = app.state.autonomy_worker_task
        workers_healthy = chat_task is not None and not chat_task.done()
        if autonomy_worker.enabled:
            workers_healthy = (
                workers_healthy
                and autonomy_task is not None
                and not autonomy_task.done()
                and autonomy_worker.autonomy_consecutive_failures == 0
            )
        if not healthy_database or not workers_healthy:
            return JSONResponse(status_code=503, content={"status": "not_ready"})
        return {"status": "ready"}

    return app


app = create_app()
