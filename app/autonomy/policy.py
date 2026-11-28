from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from zoneinfo import ZoneInfo


@dataclass(frozen=True)
class NotificationContext:
    autonomy_enabled: bool
    category_allowed: bool
    category_stopped: bool
    quiet_start: str
    quiet_end: str
    timezone: str
    daily_sent: int
    max_daily: int
    minutes_since_last: int | None
    minimum_interval_minutes: int
    budget_available_micro: int | None
    estimated_cost_micro: int | None
    expires_at: datetime | None = None


def is_quiet_time(now: datetime, *, timezone: str, quiet_start: str, quiet_end: str) -> bool:
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("quiet-hours checks require an aware timestamp")
    local_time = now.astimezone(ZoneInfo(timezone)).time().replace(tzinfo=None)
    start = time.fromisoformat(quiet_start)
    end = time.fromisoformat(quiet_end)
    if start == end:
        return False
    if start < end:
        return start <= local_time < end
    return local_time >= start or local_time < end


def notification_gate(now: datetime, context: NotificationContext) -> str:
    """Return a stable reason code; only `allowed` passes every deterministic gate."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("notification gates require an aware timestamp")
    if not context.autonomy_enabled:
        return "autonomy_disabled"
    if context.category_stopped:
        return "category_stopped_by_user"
    if not context.category_allowed:
        return "category_not_authorized"
    if context.expires_at is not None:
        if context.expires_at.tzinfo is None or context.expires_at.utcoffset() is None:
            raise ValueError("candidate expiry must be timezone-aware")
        if context.expires_at <= now:
            return "candidate_expired"
    if is_quiet_time(
        now,
        timezone=context.timezone,
        quiet_start=context.quiet_start,
        quiet_end=context.quiet_end,
    ):
        return "quiet_hours"
    if context.daily_sent >= context.max_daily:
        return "daily_limit"
    if (
        context.minutes_since_last is not None
        and context.minutes_since_last < context.minimum_interval_minutes
    ):
        return "minimum_interval"
    if context.budget_available_micro is None or context.estimated_cost_micro is None:
        return "budget_unknown"
    if context.estimated_cost_micro < 0 or context.estimated_cost_micro > context.budget_available_micro:
        return "budget_exhausted"
    return "allowed"
