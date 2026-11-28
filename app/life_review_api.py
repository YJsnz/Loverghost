from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from app.auth.guards import error_response, request_csrf_is_valid, require_session
from app.clock import Clock
from app.life_review import build_life_review
from app.life_review_schemas import LifeReviewRequest, LifeReviewResponse
from app.storage.db import open_database


def register_life_review_routes(app: FastAPI, db_path: str | Path, clock: Clock) -> None:
    @app.post(
        "/v1/life-review",
        response_model=LifeReviewResponse,
        summary="按用户选择的数据源生成生活回顾",
    )
    def life_review(
        payload: LifeReviewRequest,
        request: Request,
        response: Response,
    ) -> LifeReviewResponse | JSONResponse:
        connection = open_database(db_path)
        try:
            session = require_session(connection, request, clock.now())
            if isinstance(session, JSONResponse):
                return session
            if not request_csrf_is_valid(session, request):
                return error_response(403, "csrf_invalid", "CSRF 令牌无效")
            result = build_life_review(connection, request=payload, now=clock.now())
        except ValueError:
            return error_response(400, "invalid_life_review", "回顾日期范围或数据无效")
        finally:
            connection.close()
        response.headers["Cache-Control"] = "no-store"
        return LifeReviewResponse(**result)
