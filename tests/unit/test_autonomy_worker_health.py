from __future__ import annotations

import asyncio
import logging
import sqlite3
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.autonomy.worker import AutonomyWorker, _safe_tick_error_code
from app.clock import FakeClock
from app.cognition.web_search import WebSearchError
from app.growth.web_read import PublicReadError
from app.main import create_app
from app.providers.deepseek import DeepSeekCallError
from app.settings import load_settings
from app.storage.db import migrate, open_database
from app.channels.weixin import WeixinError


PASSWORD = "合成自主循环健康检查-123"
NOW = datetime(2026, 12, 1, 12, tzinfo=timezone.utc)


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (sqlite3.OperationalError("secret"), "storage_error"),
        (TimeoutError("secret"), "timeout"),
        (OSError("secret"), "local_io_error"),
        (PublicReadError("secret"), "upstream_error"),
        (WebSearchError("secret", uncertain=False), "upstream_error"),
        (DeepSeekCallError("secret", uncertain=False), "upstream_error"),
        (WeixinError("secret"), "upstream_error"),
        (ValueError("secret"), "invalid_data"),
        (RuntimeError("secret"), "unexpected_error"),
    ],
)
def test_safe_tick_error_code_uses_fixed_categories(error, expected):
    assert _safe_tick_error_code(error) == expected


def test_autonomy_serve_logs_sanitized_failure_and_recovers(tmp_path, caplog):
    database = tmp_path / "autonomy-health.db"
    connection = open_database(database)
    try:
        migrate(connection)
    finally:
        connection.close()

    worker = AutonomyWorker(
        database,
        FakeClock(NOW),
        enabled=True,
        tick_seconds=1,
        settings=load_settings(),
    )
    stop = asyncio.Event()
    calls = 0

    def run_once() -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise sqlite3.OperationalError("synthetic secret must not be logged")
        stop.set()
        return 0

    worker.run_once = run_once
    caplog.set_level(logging.WARNING, logger="app.autonomy.worker")
    asyncio.run(worker.serve(stop))

    assert calls == 2
    assert worker.autonomy_last_error_code == "storage_error"
    assert worker.autonomy_last_error_at == "2026-12-01T12:00:00+00:00"
    assert worker.autonomy_consecutive_failures == 0
    assert "autonomy_tick_failed" in caplog.text
    assert "synthetic secret" not in caplog.text
    assert [record.error_code for record in caplog.records if record.msg == "autonomy_tick_failed"] == [
        "storage_error"
    ]


def test_readyz_and_admin_overview_show_repeated_autonomy_failures(tmp_path):
    database = tmp_path / "autonomy-health-api.db"
    connection = open_database(database)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
    finally:
        connection.close()

    class LiveTask:
        @staticmethod
        def done() -> bool:
            return False

    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        worker = client.app.state.autonomy_worker
        original_task = client.app.state.autonomy_worker_task
        worker.enabled = True
        client.app.state.autonomy_worker_task = LiveTask()
        try:
            assert client.get("/readyz").json() == {"status": "ready"}

            client.post("/v1/auth/login", json={"password": PASSWORD})
            worker.autonomy_last_error_code = "storage_error"
            worker.autonomy_last_error_at = "2026-12-01T11:59:00+00:00"
            worker.autonomy_consecutive_failures = 3

            assert client.get("/readyz").status_code == 503
            overview = client.get("/v1/admin/overview")
            assert overview.status_code == 200
            report = overview.json()
            assert report["status"] == "degraded"
            assert report["management"]["autonomy_worker_running"] is True
            assert report["management"]["autonomy_worker_last_error_code"] == "storage_error"
            assert report["management"]["autonomy_worker_last_error_at"] == "2026-12-01T11:59:00+00:00"
            assert report["management"]["autonomy_worker_consecutive_failures"] == 3
            assert client.get("/v1/admin/overview").headers["cache-control"] == "no-store"
        finally:
            worker.enabled = False
            client.app.state.autonomy_worker_task = original_task
