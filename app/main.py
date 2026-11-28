from __future__ import annotations

import os
import asyncio
import sqlite3
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.admin.api import register_admin_routes
from app.autonomy.api import register_autonomy_routes
from app.autonomy.worker import AutonomyWorker
from app.auth.api import register_auth_routes
from app.chat.api import register_chat_routes
from app.chat.worker import ChatWorker
from app.clock import Clock, SystemClock
from app.memory.api import register_memory_routes
from app.growth.api import register_growth_routes
from app.providers.mock import MockProvider
from app.settings import Settings, load_settings
from app.storage.db import open_database, SCHEMA_VERSION
from app.world_api import register_world_routes


def create_app(
    settings: Settings | None = None,
    db_path: str | Path | None = None,
    clock: Clock | None = None,
    secure_cookies: bool | None = None,
) -> FastAPI:
    app_settings = settings or load_settings()
    database_path = db_path or os.environ.get("LIFEAGENT_DB", "./data/lifeagent.db")
    app_clock = clock or SystemClock()
    worker = ChatWorker(
        database_path,
        app_clock,
        provider=MockProvider(),
        timeout_seconds=app_settings.model.timeout_seconds,
        max_retries=app_settings.model.max_retries,
        max_output_tokens=app_settings.model.max_output_tokens,
        daily_budget_micro=app_settings.budget.daily_micro,
        monthly_budget_micro=app_settings.budget.monthly_micro,
        budget_timezone=app_settings.identity.timezone,
        user_timezone=app_settings.identity.timezone,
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
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        connection = open_database(database_path)
        try:
            quarantine = bool(
                connection.execute(
                    "SELECT restore_quarantined FROM runtime_controls WHERE id=1"
                ).fetchone()[0]
            )
        except sqlite3.Error:
            quarantine = False
        finally:
            connection.close()
        autonomy_worker.enabled = app_settings.autonomy.enabled and not quarantine
        _app.state.restore_quarantined = quarantine
        stop = asyncio.Event()
        worker_task = asyncio.create_task(worker.serve(stop), name="lifeagent-chat-worker")
        autonomy_task = None
        _app.state.chat_worker_task = worker_task
        if autonomy_worker.enabled:
            autonomy_task = asyncio.create_task(
                autonomy_worker.serve(stop), name="lifeagent-autonomy-worker"
            )
        _app.state.autonomy_worker_task = autonomy_task
        try:
            yield
        finally:
            stop.set()
            worker_task.cancel()
            with suppress(asyncio.CancelledError):
                await worker_task
            if autonomy_task is not None:
                autonomy_task.cancel()
                with suppress(asyncio.CancelledError):
                    await autonomy_task
            _app.state.chat_worker_task = None
            _app.state.autonomy_worker_task = None

    app = FastAPI(
        title="LifeAgent",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.db_path = str(database_path)
    app.state.settings = app_settings
    app.state.clock = app_clock
    app.state.chat_worker = worker
    app.state.autonomy_worker = autonomy_worker
    app.state.chat_worker_task = None
    app.state.autonomy_worker_task = None
    app.state.restore_quarantined = False

    web_root = Path(__file__).resolve().parent / "web"
    app.mount(
        "/static",
        StaticFiles(directory=str(web_root / "static")),
        name="static",
    )

    @app.get("/", include_in_schema=False)
    def web_home() -> FileResponse:
        return FileResponse(web_root / "index.html")

    register_auth_routes(app, database_path, app.state.clock, secure_cookies)
    register_chat_routes(app, database_path, app.state.clock)
    register_memory_routes(app, database_path, app.state.clock)
    register_world_routes(app, database_path, app.state.clock)
    register_autonomy_routes(app, database_path, app.state.clock)
    register_growth_routes(app, database_path, app.state.clock)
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
            workers_healthy = workers_healthy and autonomy_task is not None and not autonomy_task.done()
        if not healthy_database or not workers_healthy:
            return JSONResponse(status_code=503, content={"status": "not_ready"})
        return {"status": "ready"}

    return app


app = create_app()
