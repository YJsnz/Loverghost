from __future__ import annotations

import asyncio
import logging
import sqlite3
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.autonomy.worker import AutonomyWorker, _safe_tick_error_code
from app.autonomy.health import (
    read_autonomy_health,
    record_session_started,
    record_session_stopped,
    record_tick_failed,
    record_tick_started,
    record_tick_succeeded,
)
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
    connection = open_database(database)
    try:
        health = read_autonomy_health(connection)
        assert health is not None
        assert health["state"] == "stopped"
        assert health["start_count"] == 1
        assert health["total_ticks"] == 2
        assert health["last_error_code"] == "storage_error"
        assert health["consecutive_failures"] == 0
        assert health["last_tick_succeeded_at"] == "2026-12-01T12:00:00+00:00"
    finally:
        connection.close()


def test_autonomy_health_failure_and_success_survive_worker_restart(tmp_path):
    database = tmp_path / "autonomy-health-restart.db"
    connection = open_database(database)
    try:
        migrate(connection)
    finally:
        connection.close()

    first_worker = AutonomyWorker(
        database, FakeClock(NOW), enabled=True, tick_seconds=1, settings=load_settings()
    )
    first_stop = asyncio.Event()

    def fail_first_tick() -> None:
        first_stop.set()
        raise TimeoutError("synthetic timeout")

    first_worker.run_once = fail_first_tick
    asyncio.run(first_worker.serve(first_stop))

    second_worker = AutonomyWorker(
        database, FakeClock(NOW), enabled=True, tick_seconds=1, settings=load_settings()
    )
    second_stop = asyncio.Event()

    def recover_after_restart() -> None:
        second_stop.set()

    second_worker.run_once = recover_after_restart
    asyncio.run(second_worker.serve(second_stop))

    connection = open_database(database)
    try:
        health = read_autonomy_health(connection)
        assert health is not None
        assert health["state"] == "stopped"
        assert health["start_count"] == 2
        assert health["total_ticks"] == 2
        assert health["consecutive_failures"] == 0
        assert health["last_error_code"] == "timeout"
        assert health["last_error_at"] == "2026-12-01T12:00:00+00:00"
        assert health["last_tick_succeeded_at"] == "2026-12-01T12:00:00+00:00"
    finally:
        connection.close()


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


def test_admin_overview_reads_durable_autonomy_run_history(tmp_path):
    database = tmp_path / "autonomy-health-overview.db"
    connection = open_database(database)
    try:
        migrate(connection)
        initialize_admin(connection, PASSWORD)
        record_session_started(connection, now=NOW)
        record_tick_started(connection, now=NOW)
        record_tick_succeeded(connection, now=NOW)
        record_session_stopped(connection, now=NOW)
    finally:
        connection.close()

    with TestClient(create_app(db_path=database, clock=FakeClock(NOW))) as client:
        client.post("/v1/auth/login", json={"password": PASSWORD})
        management = client.get("/v1/admin/overview").json()["management"]
        assert management["autonomy_worker_state"] == "stopped"
        assert management["autonomy_worker_last_success_at"] == "2026-12-01T12:00:00+00:00"
        assert management["autonomy_worker_start_count"] == 1
        assert management["autonomy_worker_total_ticks"] == 1


def test_restart_detects_tick_interrupted_by_process_exit(tmp_path):
    database = tmp_path / "autonomy-health-interrupted.db"
    connection = open_database(database)
    try:
        migrate(connection)
        record_session_started(connection, now=NOW)
        record_tick_started(connection, now=NOW)
        health = record_session_started(connection, now=NOW)
        assert health["state"] == "degraded"
        assert health["last_error_code"] == "unexpected_error"
        assert health["last_error_at"] == "2026-12-01T12:00:00+00:00"
        assert health["consecutive_failures"] == 1
        assert health["start_count"] == 2
        assert health["tick_in_progress"] == 0
        record_tick_started(connection, now=NOW)
        record_tick_succeeded(connection, now=NOW)
        health = read_autonomy_health(connection)
        assert health is not None
        assert health["consecutive_failures"] == 0
        assert health["tick_in_progress"] == 0
        assert health["state"] == "running"
    finally:
        connection.close()


def test_restart_detects_process_exit_between_ticks(tmp_path):
    database = tmp_path / "autonomy-health-idle-crash.db"
    connection = open_database(database)
    try:
        migrate(connection)
        record_session_started(connection, now=NOW)
        health = record_session_started(
            connection, now=NOW.replace(minute=1)
        )
        assert health["state"] == "degraded"
        assert health["last_error_code"] == "unexpected_error"
        assert health["last_error_at"] == "2026-12-01T12:01:00+00:00"
        assert health["consecutive_failures"] == 1
        assert health["tick_in_progress"] == 0
        assert health["start_count"] == 2
    finally:
        connection.close()


def test_restart_detects_cancelled_tick_after_clean_worker_shutdown(tmp_path):
    database = tmp_path / "autonomy-health-cancelled-tick.db"
    connection = open_database(database)
    try:
        migrate(connection)
        record_session_started(connection, now=NOW)
        record_tick_started(connection, now=NOW)
        record_session_stopped(connection, now=NOW)
        health = record_session_started(connection, now=NOW.replace(minute=1))
        assert health["state"] == "degraded"
        assert health["last_error_code"] == "unexpected_error"
        assert health["consecutive_failures"] == 1
        assert health["tick_in_progress"] == 0
    finally:
        connection.close()


def test_restart_keeps_previous_failure_visible_until_successful_tick(tmp_path):
    database = tmp_path / "autonomy-health-degraded-restart.db"
    connection = open_database(database)
    try:
        migrate(connection)
        record_session_started(connection, now=NOW)
        record_tick_started(connection, now=NOW)
        record_tick_failed(connection, error_code="timeout", now=NOW)
        record_session_stopped(connection, now=NOW)
        health = record_session_started(connection, now=NOW.replace(minute=1))
        assert health["state"] == "degraded"
        assert health["last_error_code"] == "timeout"
        assert health["consecutive_failures"] == 1
        record_tick_started(connection, now=NOW.replace(minute=1))
        record_tick_succeeded(connection, now=NOW.replace(minute=1))
        health = read_autonomy_health(connection)
        assert health is not None
        assert health["state"] == "running"
        assert health["consecutive_failures"] == 0
        assert health["last_error_code"] == "timeout"
    finally:
        connection.close()
