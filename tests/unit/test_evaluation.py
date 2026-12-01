from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app import cli
from app.chat.store import enqueue_message
from app.evaluation.soak import _cgroup_memory_limit, run_mock_soak
from app.evaluation.trajectory import run_30_day_trajectory
from app.storage.db import migrate, open_database


def test_fixed_30_day_trajectory_meets_fact_and_world_state_targets(tmp_path) -> None:
    report = run_30_day_trajectory(tmp_path / "trajectory.db")

    assert report["acceptance_id"] == "T20"
    assert report["status"] == "PASS"
    assert report["trajectory_days"] == 30
    assert report["processed_messages"] == 30
    assert report["fixed_fact_questions"] == {
        "correct": 10,
        "sample_count": 10,
        "accuracy": 1.0,
        "target": 0.9,
        "failed_items": [],
    }
    assert report["world_event_records"]["correct"] == 20
    assert report["world_event_records"]["sample_count"] == 20
    assert report["world_event_records"]["accuracy"] == 1.0
    assert report["world_event_records"]["failed_items"] == []
    assert report["external_calls"] == 0


def test_trajectory_cli_emits_a_machine_readable_report(capsys) -> None:
    assert cli.main(["evaluate-trajectory"]) == 0

    report = json.loads(capsys.readouterr().out)
    assert report["acceptance_id"] == "T20"
    assert report["status"] == "PASS"


def test_trajectory_evaluation_refuses_a_database_with_user_events(tmp_path) -> None:
    database = tmp_path / "not-isolated.db"
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    connection = open_database(database)
    try:
        migrate(connection)
        enqueue_message(
            connection,
            conversation_id="primary",
            text="合成但已存在的用户数据",
            idempotency_key="existing-data",
            now=now,
        )
    finally:
        connection.close()

    with pytest.raises(ValueError, match="empty isolated database"):
        run_30_day_trajectory(database)


def test_mock_soak_smoke_records_latency_rss_and_duplicate_gate(tmp_path) -> None:
    report = asyncio.run(
        run_mock_soak(
            tmp_path / "soak.db",
            duration_seconds=0.08,
            interval_seconds=0.01,
        )
    )

    assert report["acceptance_id"] == "T18"
    assert report["synthetic_only"] is True
    assert report["provider"] == "mock"
    assert report["messages_completed"] > 0
    assert report["idempotency_replays"] == report["messages_completed"]
    assert report["duplicate_count"] == 0
    assert report["error_count"] == 0
    assert report["latency_p95_ms"] is not None
    assert report["target_duration_seconds"] == 72 * 60 * 60
    assert report["environment"]["target_duration_met"] is False
    assert report["status"] == "BLOCKED_EXTERNAL"


def test_mock_soak_cli_returns_a_report_for_a_short_local_smoke(capsys) -> None:
    assert cli.main(
        ["mock-soak", "--duration-seconds", "0.05", "--interval-seconds", "0.01"]
    ) == 0

    report = json.loads(capsys.readouterr().out)
    assert report["acceptance_id"] == "T18"
    assert report["status"] == "BLOCKED_EXTERNAL"
    assert report["error_count"] == 0
    assert report["duplicate_count"] == 0


def test_soak_detects_memory_limit_on_current_cgroup_v2_process(tmp_path) -> None:
    root = tmp_path / "cgroup"
    relative = Path("user.slice/user-1000.slice/loverghost.scope")
    target = root / relative / "memory.max"
    target.parent.mkdir(parents=True)
    target.write_text("2147483648", encoding="ascii")
    (root / "memory.max").write_text("max", encoding="ascii")
    membership = tmp_path / "self.cgroup"
    membership.write_text(f"0::{relative.as_posix()}\n", encoding="ascii")

    assert _cgroup_memory_limit(cgroup_root=root, cgroup_membership=membership) == (
        2 * 1024**3,
        str(target),
    )


def test_soak_detects_memory_limit_on_current_cgroup_v1_process(tmp_path) -> None:
    root = tmp_path / "cgroup"
    relative = Path("user.slice/loverghost.scope")
    target = root / "memory" / relative / "memory.limit_in_bytes"
    target.parent.mkdir(parents=True)
    target.write_text("1073741824", encoding="ascii")
    membership = tmp_path / "self.cgroup"
    membership.write_text(f"5:cpu,memory:{relative.as_posix()}\n", encoding="ascii")

    assert _cgroup_memory_limit(cgroup_root=root, cgroup_membership=membership) == (
        1024**3,
        str(target),
    )
