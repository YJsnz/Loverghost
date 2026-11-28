from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pytest

from app.budget.service import (
    BudgetExceeded,
    BudgetPolicyChanged,
    cancel_model_call,
    mark_model_call_uncertain,
    reserve_model_call,
    settle_model_call,
    settle_uncertain_model_call,
)
from app.storage.db import migrate, open_database


NOW = datetime(2026, 11, 28, 8, 0, tzinfo=timezone.utc)


def _reserve(
    database,
    *,
    call_id: str,
    estimate: int,
    daily: int = 100,
    monthly: int = 100,
    now: datetime = NOW,
):
    return reserve_model_call(
        database,
        call_id=call_id,
        event_id=None,
        provider="mock",
        model="mock-v1",
        purpose="chat",
        now=now,
        estimate_micro=estimate,
        daily_limit_micro=daily,
        monthly_limit_micro=monthly,
        timezone_name="Asia/Shanghai",
        price_version="mock-v1",
    )


def _initialize(path) -> None:
    connection = open_database(path)
    try:
        migrate(connection)
    finally:
        connection.close()


def test_budget_reservation_and_settlement_update_both_periods(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _initialize(database)
    reservation = _reserve(database, call_id="call-1", estimate=60)

    over_budget = settle_model_call(
        database,
        reservation,
        actual_micro=40,
        usage={"mode": "synthetic"},
        provider_request_id=None,
        finished_at=NOW,
    )

    assert over_budget is False
    connection = open_database(database)
    try:
        periods = list(
            connection.execute(
                "SELECT period_type,used_micro,reserved_micro,uncertain_micro "
                "FROM budget_periods ORDER BY period_type"
            )
        )
        assert [(row["period_type"], row["used_micro"], row["reserved_micro"], row["uncertain_micro"]) for row in periods] == [
            ("day", 40, 0, 0),
            ("month", 40, 0, 0),
        ]
        call = connection.execute(
            "SELECT status,reserved_micro,actual_micro FROM model_calls WHERE id='call-1'"
        ).fetchone()
        assert tuple(call) == ("settled", 60, 40)
    finally:
        connection.close()


def test_reservation_rejects_a_stale_user_budget_revision_before_writing(tmp_path) -> None:
    database = tmp_path / "stale-budget-profile.db"
    _initialize(database)
    connection = open_database(database)
    try:
        connection.execute(
            "INSERT INTO settings(key,value_json,revision,updated_at) VALUES ('autonomy.user_profile.v1','{}',2,?)",
            (NOW.isoformat(),),
        )
    finally:
        connection.close()

    with pytest.raises(BudgetPolicyChanged):
        reserve_model_call(
            database,
            call_id="stale-profile-call",
            event_id=None,
            provider="mock",
            model="mock-v1",
            purpose="chat",
            now=NOW,
            estimate_micro=1,
            daily_limit_micro=100,
            monthly_limit_micro=100,
            timezone_name="UTC",
            price_version="test",
            expected_profile_revision=1,
        )

    connection = open_database(database)
    try:
        assert connection.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM budget_periods").fetchone()[0] == 0
    finally:
        connection.close()


@pytest.mark.parametrize(
    ("daily", "monthly", "estimate", "expected_period"),
    [(50, 100, 51, "day"), (100, 50, 51, "month")],
)
def test_budget_blocks_daily_or_monthly_overspend(
    tmp_path, daily: int, monthly: int, estimate: int, expected_period: str
) -> None:
    database = tmp_path / "lifeagent.db"
    _initialize(database)

    with pytest.raises(BudgetExceeded) as error:
        _reserve(
            database,
            call_id="blocked-call",
            estimate=estimate,
            daily=daily,
            monthly=monthly,
        )

    assert error.value.period_type == expected_period
    connection = open_database(database)
    try:
        assert connection.execute("SELECT COUNT(*) FROM model_calls").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM budget_periods").fetchone()[0] == 0
    finally:
        connection.close()


def test_uncertain_usage_keeps_budget_reserved_until_reconciled(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _initialize(database)
    reservation = _reserve(database, call_id="uncertain-call", estimate=70)
    assert mark_model_call_uncertain(database, reservation, finished_at=NOW) is True

    connection = open_database(database)
    try:
        day = connection.execute(
            "SELECT used_micro,reserved_micro,uncertain_micro FROM budget_periods "
            "WHERE period_type='day'"
        ).fetchone()
        assert tuple(day) == (0, 0, 70)
    finally:
        connection.close()

    with pytest.raises(BudgetExceeded):
        _reserve(database, call_id="over-cap-call", estimate=31)

    assert settle_uncertain_model_call(
        database,
        reservation,
        actual_micro=80,
        usage={"reconciled": True},
        finished_at=NOW,
    ) is False
    connection = open_database(database)
    try:
        day = connection.execute(
            "SELECT used_micro,reserved_micro,uncertain_micro FROM budget_periods "
            "WHERE period_type='day'"
        ).fetchone()
        assert tuple(day) == (80, 0, 0)
    finally:
        connection.close()


def test_settlement_overrun_is_recorded_and_blocks_followup_reservations(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _initialize(database)
    reservation = _reserve(database, call_id="overrun-call", estimate=80)

    assert settle_model_call(
        database,
        reservation,
        actual_micro=120,
        usage={"mode": "synthetic"},
        provider_request_id=None,
        finished_at=NOW,
    ) is True
    with pytest.raises(BudgetExceeded):
        _reserve(database, call_id="after-overrun", estimate=0)


def test_budget_period_uses_configured_local_timezone(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _initialize(database)
    local_midnight = datetime(2026, 12, 31, 16, 0, tzinfo=timezone.utc)
    reservation = _reserve(database, call_id="new-day-call", estimate=0, now=local_midnight)

    assert reservation.day_key == "2027-01-01"
    assert reservation.month_key == "2027-01"


def test_concurrent_reservations_cannot_exceed_daily_budget(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _initialize(database)

    def reserve(index: int) -> bool:
        try:
            _reserve(
                database,
                call_id=f"concurrent-{index}",
                estimate=70,
                daily=100,
                monthly=100,
            )
            return True
        except BudgetExceeded:
            return False

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(reserve, range(2)))
    assert outcomes.count(True) == 1

    connection = open_database(database)
    try:
        day = connection.execute(
            "SELECT reserved_micro FROM budget_periods WHERE period_type='day'"
        ).fetchone()[0]
        assert day == 70
    finally:
        connection.close()


def test_cancel_releases_reserved_budget(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    _initialize(database)
    reservation = _reserve(database, call_id="cancel-call", estimate=60)

    assert cancel_model_call(database, reservation, finished_at=NOW) is True
    assert cancel_model_call(database, reservation, finished_at=NOW) is False
    connection = open_database(database)
    try:
        day = connection.execute(
            "SELECT used_micro,reserved_micro FROM budget_periods WHERE period_type='day'"
        ).fetchone()
        assert tuple(day) == (0, 0)
    finally:
        connection.close()
