from __future__ import annotations

from fastapi import FastAPI

from app.settings import Settings, load_settings


def create_app(
    settings: Settings | None = None,
) -> FastAPI:
    app_settings = settings or load_settings()
    app = FastAPI(title="LifeAgent", docs_url=None, redoc_url=None)
    app.state.settings = app_settings

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
