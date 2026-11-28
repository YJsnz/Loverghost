from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI

from app.auth.api import register_auth_routes
from app.clock import Clock, SystemClock
from app.settings import Settings, load_settings


def create_app(
    settings: Settings | None = None,
    db_path: str | Path | None = None,
    clock: Clock | None = None,
    secure_cookies: bool | None = None,
) -> FastAPI:
    app_settings = settings or load_settings()
    app = FastAPI(title="LifeAgent", docs_url=None, redoc_url=None)
    database_path = db_path or os.environ.get("LIFEAGENT_DB", "./data/lifeagent.db")
    app.state.db_path = str(database_path)
    app.state.settings = app_settings
    app.state.clock = clock or SystemClock()

    register_auth_routes(app, database_path, app.state.clock, secure_cookies)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
