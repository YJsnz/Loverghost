from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.autonomy.preferences import current_profile_revision
from app.storage.db import open_database


class BudgetExceeded(RuntimeError):
    def __init__(self, period_type: str) -> None:
        super().__init__(f"{period_type} budget exhausted")
        self.period_type = period_type


class InvalidReservation(RuntimeError):
    pass


class BudgetPolicyChanged(RuntimeError):
    """The user budget changed after a caller computed its effective limits."""


@dataclass(frozen=True)
class Reservation:
    call_id: str
    day_key: str
    month_key: str
    estimate_micro: int


def _utc_text(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("budget timestamps must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _period_keys(now: datetime, timezone_name: str) -> tuple[str, str]:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("budget timestamps must be timezone-aware")
    try:
        local_now = now.astimezone(ZoneInfo(timezone_name))
    except ZoneInfoNotFoundError as exc:
        raise ValueError("budget timezone is not available") from exc
    return local_now.date().isoformat(), local_now.strftime("%Y-%m")


def reserve_model_call(
    db_path: str | Path,
    *,
    call_id: str,
    event_id: str | None,
    provider: str,
    model: str,
    purpose: str,
    now: datetime,
    estimate_micro: int,
    daily_limit_micro: int,
    monthly_limit_micro: int,
    timezone_name: str,
    price_version: str,
    expected_profile_revision: int | None = None,
) -> Reservation:
    if estimate_micro < 0 or daily_limit_micro < 0 or monthly_limit_micro < 0:
        raise ValueError("budget values must be non-negative")
    day_key, month_key = _period_keys(now, timezone_name)
    timestamp = _utc_text(now)
    connection = open_database(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        if (
            expected_profile_revision is not None
            and current_profile_revision(connection) != expected_profile_revision
        ):
            raise BudgetPolicyChanged("autonomy budget profile changed")
        for period_type, period_key, limit_micro in (
            ("day", day_key, daily_limit_micro),
            ("month", month_key, monthly_limit_micro),
        ):
            connection.execute(
                "INSERT OR IGNORE INTO budget_periods(period_type,period_key,limit_micro) "
                "VALUES (?, ?, ?)",
                (period_type, period_key, limit_micro),
            )
            connection.execute(
                "UPDATE budget_periods SET limit_micro=? "
                "WHERE period_type=? AND period_key=?",
                (limit_micro, period_type, period_key),
            )
        for period_type, period_key in (("day", day_key), ("month", month_key)):
            period = connection.execute(
                "SELECT limit_micro,used_micro,reserved_micro,uncertain_micro "
                "FROM budget_periods WHERE period_type=? AND period_key=?",
                (period_type, period_key),
            ).fetchone()
            committed = period["used_micro"] + period["reserved_micro"] + period["uncertain_micro"]
            if committed + estimate_micro > period["limit_micro"]:
                raise BudgetExceeded(period_type)

        connection.execute(
            "UPDATE budget_periods SET reserved_micro=reserved_micro+? "
            "WHERE period_type='day' AND period_key=?",
            (estimate_micro, day_key),
        )
        connection.execute(
            "UPDATE budget_periods SET reserved_micro=reserved_micro+? "
            "WHERE period_type='month' AND period_key=?",
            (estimate_micro, month_key),
        )
        connection.execute(
            "INSERT INTO model_calls(id,event_id,provider,model,purpose,day_key,month_key,"
            "status,reserved_micro,price_version,started_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'reserved', ?, ?, ?)",
            (
                call_id,
                event_id,
                provider,
                model,
                purpose,
                day_key,
                month_key,
                estimate_micro,
                price_version,
                timestamp,
            ),
        )
        connection.commit()
        return Reservation(call_id, day_key, month_key, estimate_micro)
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def settle_model_call(
    db_path: str | Path,
    reservation: Reservation,
    *,
    actual_micro: int,
    usage: dict[str, object],
    provider_request_id: str | None,
    finished_at: datetime,
) -> bool:
    if actual_micro < 0:
        raise ValueError("actual cost must be non-negative")
    timestamp = _utc_text(finished_at)
    usage_json = json.dumps(usage, ensure_ascii=False, separators=(",", ":"))
    connection = open_database(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        call = connection.execute(
            "SELECT reserved_micro,status FROM model_calls WHERE id=?",
            (reservation.call_id,),
        ).fetchone()
        if call is None or call["status"] != "reserved":
            raise InvalidReservation("model call is not reserved")
        reserved_micro = call["reserved_micro"]
        for period_type, period_key in (
            ("day", reservation.day_key),
            ("month", reservation.month_key),
        ):
            cursor = connection.execute(
                "UPDATE budget_periods SET reserved_micro=reserved_micro-?, "
                "used_micro=used_micro+? WHERE period_type=? AND period_key=? "
                "AND reserved_micro>=?",
                (reserved_micro, actual_micro, period_type, period_key, reserved_micro),
            )
            if cursor.rowcount != 1:
                raise InvalidReservation("budget reservation ledger is inconsistent")
        connection.execute(
            "UPDATE model_calls SET status='settled',actual_micro=?,usage_json=?,"
            "provider_request_id=?,finished_at=? WHERE id=? AND status='reserved'",
            (actual_micro, usage_json, provider_request_id, timestamp, reservation.call_id),
        )
        over_budget = any(
            connection.execute(
                "SELECT used_micro+reserved_micro+uncertain_micro>limit_micro "
                "FROM budget_periods WHERE period_type=? AND period_key=?",
                (period_type, period_key),
            ).fetchone()[0]
            for period_type, period_key in (
                ("day", reservation.day_key),
                ("month", reservation.month_key),
            )
        )
        connection.commit()
        return over_budget
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def cancel_model_call(
    db_path: str | Path,
    reservation: Reservation,
    *,
    finished_at: datetime,
) -> bool:
    timestamp = _utc_text(finished_at)
    connection = open_database(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        call = connection.execute(
            "SELECT reserved_micro,status FROM model_calls WHERE id=?",
            (reservation.call_id,),
        ).fetchone()
        if call is None or call["status"] != "reserved":
            connection.rollback()
            return False
        reserved_micro = call["reserved_micro"]
        for period_type, period_key in (
            ("day", reservation.day_key),
            ("month", reservation.month_key),
        ):
            cursor = connection.execute(
                "UPDATE budget_periods SET reserved_micro=reserved_micro-? "
                "WHERE period_type=? AND period_key=? AND reserved_micro>=?",
                (reserved_micro, period_type, period_key, reserved_micro),
            )
            if cursor.rowcount != 1:
                raise InvalidReservation("budget reservation ledger is inconsistent")
        connection.execute(
            "UPDATE model_calls SET status='cancelled',finished_at=? "
            "WHERE id=? AND status='reserved'",
            (timestamp, reservation.call_id),
        )
        connection.commit()
        return True
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def mark_model_call_uncertain(
    db_path: str | Path,
    reservation: Reservation,
    *,
    finished_at: datetime,
) -> bool:
    timestamp = _utc_text(finished_at)
    connection = open_database(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        call = connection.execute(
            "SELECT reserved_micro,status FROM model_calls WHERE id=?",
            (reservation.call_id,),
        ).fetchone()
        if call is None or call["status"] != "reserved":
            connection.rollback()
            return False
        reserved_micro = call["reserved_micro"]
        for period_type, period_key in (
            ("day", reservation.day_key),
            ("month", reservation.month_key),
        ):
            cursor = connection.execute(
                "UPDATE budget_periods SET reserved_micro=reserved_micro-?, "
                "uncertain_micro=uncertain_micro+? WHERE period_type=? AND period_key=? "
                "AND reserved_micro>=?",
                (reserved_micro, reserved_micro, period_type, period_key, reserved_micro),
            )
            if cursor.rowcount != 1:
                raise InvalidReservation("budget reservation ledger is inconsistent")
        connection.execute(
            "UPDATE model_calls SET status='uncertain',finished_at=? "
            "WHERE id=? AND status='reserved'",
            (timestamp, reservation.call_id),
        )
        connection.commit()
        return True
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def settle_uncertain_model_call(
    db_path: str | Path,
    reservation: Reservation,
    *,
    actual_micro: int,
    usage: dict[str, object],
    finished_at: datetime,
) -> bool:
    if actual_micro < 0:
        raise ValueError("actual cost must be non-negative")
    timestamp = _utc_text(finished_at)
    usage_json = json.dumps(usage, ensure_ascii=False, separators=(",", ":"))
    connection = open_database(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        call = connection.execute(
            "SELECT reserved_micro,status FROM model_calls WHERE id=?",
            (reservation.call_id,),
        ).fetchone()
        if call is None or call["status"] != "uncertain":
            raise InvalidReservation("model call is not uncertain")
        reserved_micro = call["reserved_micro"]
        for period_type, period_key in (
            ("day", reservation.day_key),
            ("month", reservation.month_key),
        ):
            cursor = connection.execute(
                "UPDATE budget_periods SET uncertain_micro=uncertain_micro-?, "
                "used_micro=used_micro+? WHERE period_type=? AND period_key=? "
                "AND uncertain_micro>=?",
                (reserved_micro, actual_micro, period_type, period_key, reserved_micro),
            )
            if cursor.rowcount != 1:
                raise InvalidReservation("uncertain budget ledger is inconsistent")
        connection.execute(
            "UPDATE model_calls SET status='settled',actual_micro=?,usage_json=?,finished_at=? "
            "WHERE id=? AND status='uncertain'",
            (actual_micro, usage_json, timestamp, reservation.call_id),
        )
        over_budget = any(
            connection.execute(
                "SELECT used_micro+reserved_micro+uncertain_micro>limit_micro "
                "FROM budget_periods WHERE period_type=? AND period_key=?",
                (period_type, period_key),
            ).fetchone()[0]
            for period_type, period_key in (
                ("day", reservation.day_key),
                ("month", reservation.month_key),
            )
        )
        connection.commit()
        return over_budget
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
