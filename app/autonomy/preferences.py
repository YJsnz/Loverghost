from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.memory.store import utc_text
from app.settings import Settings


PROFILE_KEY = "autonomy.user_profile.v1"
MAX_USER_DAILY_MESSAGES = 20
MAX_USER_INTERVAL_MINUTES = 10_080


class _StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")


class AutonomyProfile(_StrictModel):
    autonomy_enabled: bool = False
    allowed_categories: list[str] = Field(default_factory=list, max_length=32)
    max_nonessential_messages_daily: int = Field(ge=0, le=MAX_USER_DAILY_MESSAGES)
    minimum_interval_minutes: int = Field(ge=0, le=MAX_USER_INTERVAL_MINUTES)
    quiet_start: str = Field(default="22:30", pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    quiet_end: str = Field(default="08:00", pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    max_research_tasks_daily: int | None = Field(default=None, ge=0)
    wechat_proactive_enabled: bool = False
    daily_model_budget_micro: int | None = Field(default=None, ge=0)
    monthly_model_budget_micro: int | None = Field(default=None, ge=0)

    @field_validator("allowed_categories")
    @classmethod
    def validate_categories(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values) or any(
            re.fullmatch(r"[a-z][a-z0-9_.-]{0,79}", value) is None for value in values
        ):
            raise ValueError("autonomy categories must be unique safe identifiers")
        return values

    @model_validator(mode="after")
    def validate_message_gate(self) -> "AutonomyProfile":
        if self.wechat_proactive_enabled and not self.autonomy_enabled:
            raise ValueError("WeChat proactive delivery requires the autonomy loop")
        if self.wechat_proactive_enabled and not (
            "cognitive_share" in self.allowed_categories
            or "conversation_followup" in self.allowed_categories
            or "calendar_reminder" in self.allowed_categories
            or "weekly_digest" in self.allowed_categories
            or {"world_followup", "intention_reminder"}.issubset(self.allowed_categories)
        ):
            raise ValueError(
                "WeChat proactive delivery requires research sharing or both care follow-up categories"
            )
        return self


class AutonomyProfileUpdate(_StrictModel):
    revision: int = Field(ge=0)
    ceiling_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    profile: AutonomyProfile


class AutonomyProfileLimits(_StrictModel):
    autonomy_ceiling_enabled: bool
    restore_quarantined: bool
    allowed_categories: list[str]
    quiet_start: str
    quiet_end: str
    max_research_tasks_daily: int = Field(ge=0)
    max_nonessential_messages_daily: int = Field(ge=0, le=MAX_USER_DAILY_MESSAGES)
    minimum_interval_floor: int = Field(ge=0, le=MAX_USER_INTERVAL_MINUTES)
    daily_model_budget_micro: int = Field(ge=0)
    monthly_model_budget_micro: int = Field(ge=0)
    wechat_proactive_available: bool


class AutonomyProfileSnapshot(_StrictModel):
    revision: int = Field(ge=0)
    ceiling_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    state: Literal["default", "configured", "review_required", "invalid"]
    profile: AutonomyProfile
    effective: AutonomyProfile
    limits: AutonomyProfileLimits
    cancelled_pending_count: int = Field(default=0, ge=0)


class _StoredProfile(_StrictModel):
    version: Literal[1]
    ceiling_fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    profile: AutonomyProfile


class AutonomyProfileConflict(RuntimeError):
    pass


class AutonomyProfileViolation(ValueError):
    def __init__(self, code: str, message: str, *, status_code: int = 409) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _quiet_minutes(start: str, end: str) -> frozenset[int]:
    start_hour, start_minute = (int(part) for part in start.split(":"))
    end_hour, end_minute = (int(part) for part in end.split(":"))
    start_value = start_hour * 60 + start_minute
    end_value = end_hour * 60 + end_minute
    duration = (end_value - start_value) % (24 * 60)
    return frozenset((start_value + offset) % (24 * 60) for offset in range(duration))


def _quiet_profile_covers(server_start: str, server_end: str, profile: AutonomyProfile) -> bool:
    return _quiet_minutes(server_start, server_end).issubset(
        _quiet_minutes(profile.quiet_start, profile.quiet_end)
    )


def _ceiling_values(settings: Settings) -> dict[str, object]:
    return {
        "autonomy": {
            "enabled": settings.autonomy.enabled,
            "allowed_categories": sorted(settings.autonomy.allowed_categories),
            "quiet_start": settings.autonomy.quiet_start,
            "quiet_end": settings.autonomy.quiet_end,
            "max_nonessential_messages_daily": settings.autonomy.max_nonessential_messages_daily,
            "min_message_interval_minutes": settings.autonomy.min_message_interval_minutes,
            "notify_threshold": settings.autonomy.notify_threshold,
        },
        "channels": {
            "wechat_enabled": settings.channels.wechat_enabled,
            "wechat_proactive_enabled": settings.channels.wechat_proactive_enabled,
        },
        "learning": {
            "enabled": settings.learning.enabled,
            "max_tasks_daily": settings.learning.max_tasks_daily,
        },
        "web_read": {
            "enabled": settings.web_read.enabled,
            "max_reads_daily": settings.web_read.max_reads_daily,
        },
        "web_search": {
            "enabled": settings.web_search.enabled,
            "max_queries_daily": settings.web_search.max_queries_daily,
            "max_queries_monthly": settings.web_search.max_queries_monthly,
            "estimated_cost_micro_cny_per_query": settings.web_search.estimated_cost_micro_cny_per_query,
        },
        "budget": {
            "daily_micro": settings.budget.daily_micro,
            "monthly_micro": settings.budget.monthly_micro,
            "background_fraction": settings.budget.background_fraction,
        },
        "model": {
            "provider": settings.model.provider,
            "model_id": settings.model.model_id,
            "max_input_tokens": settings.model.max_input_tokens,
            "max_output_tokens": settings.model.max_output_tokens,
            "prices_verified": settings.model.prices_verified,
            "input_price_micro_cny_per_million_tokens": settings.model.input_price_micro_cny_per_million_tokens,
            "output_price_micro_cny_per_million_tokens": settings.model.output_price_micro_cny_per_million_tokens,
        },
        "timezone": settings.identity.timezone,
    }


def _ceiling_fingerprint(settings: Settings) -> str:
    encoded = json.dumps(
        _ceiling_values(settings), ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _limits(settings: Settings, *, restore_quarantined: bool) -> AutonomyProfileLimits:
    allowed_categories = list(settings.autonomy.allowed_categories)
    if not settings.learning.enabled:
        allowed_categories = [
            category for category in allowed_categories if category != "learning_practice"
        ]
    if not settings.learning.enabled or not settings.web_read.enabled:
        allowed_categories = [
            category for category in allowed_categories if category != "cognitive_research"
        ]
    if not settings.web_read.enabled or not settings.web_search.enabled:
        allowed_categories = [
            category for category in allowed_categories if category != "weekly_digest"
        ]
    return AutonomyProfileLimits(
        autonomy_ceiling_enabled=settings.autonomy.enabled,
        restore_quarantined=restore_quarantined,
        allowed_categories=allowed_categories,
        quiet_start=settings.autonomy.quiet_start,
        quiet_end=settings.autonomy.quiet_end,
        max_research_tasks_daily=(
            settings.learning.max_tasks_daily if "cognitive_research" in allowed_categories else 0
        ),
        max_nonessential_messages_daily=settings.autonomy.max_nonessential_messages_daily,
        minimum_interval_floor=settings.autonomy.min_message_interval_minutes,
        daily_model_budget_micro=settings.budget.daily_micro,
        monthly_model_budget_micro=settings.budget.monthly_micro,
        wechat_proactive_available=(
            settings.channels.wechat_enabled
            and settings.channels.wechat_proactive_enabled
            and (
                "cognitive_share" in settings.autonomy.allowed_categories
                or "conversation_followup" in settings.autonomy.allowed_categories
                or "calendar_reminder" in settings.autonomy.allowed_categories
                or "weekly_digest" in settings.autonomy.allowed_categories
                or {"world_followup", "intention_reminder"}.issubset(
                    settings.autonomy.allowed_categories
                )
            )
        ),
    )


def _default_profile(settings: Settings) -> AutonomyProfile:
    return AutonomyProfile(
        autonomy_enabled=False,
        allowed_categories=[],
        max_nonessential_messages_daily=0,
        minimum_interval_minutes=settings.autonomy.min_message_interval_minutes,
        quiet_start=settings.autonomy.quiet_start,
        quiet_end=settings.autonomy.quiet_end,
        wechat_proactive_enabled=False,
        daily_model_budget_micro=settings.budget.daily_micro,
        monthly_model_budget_micro=settings.budget.monthly_micro,
    )


def _profile_within_limits(profile: AutonomyProfile, limits: AutonomyProfileLimits) -> bool:
    return (
        set(profile.allowed_categories).issubset(limits.allowed_categories)
        and profile.max_nonessential_messages_daily <= limits.max_nonessential_messages_daily
        and profile.minimum_interval_minutes >= limits.minimum_interval_floor
        and profile.minimum_interval_minutes <= MAX_USER_INTERVAL_MINUTES
        and _quiet_profile_covers(limits.quiet_start, limits.quiet_end, profile)
        and (
            profile.max_research_tasks_daily is None
            or profile.max_research_tasks_daily <= limits.max_research_tasks_daily
        )
        and profile.max_nonessential_messages_daily <= MAX_USER_DAILY_MESSAGES
        and (
            profile.daily_model_budget_micro is None
            or profile.daily_model_budget_micro <= limits.daily_model_budget_micro
        )
        and (
            profile.monthly_model_budget_micro is None
            or profile.monthly_model_budget_micro <= limits.monthly_model_budget_micro
        )
        and (not profile.wechat_proactive_enabled or limits.wechat_proactive_available)
    )


def _effective_profile(
    profile: AutonomyProfile,
    limits: AutonomyProfileLimits,
    *,
    runtime_enabled: bool,
) -> AutonomyProfile:
    enabled = profile.autonomy_enabled and limits.autonomy_ceiling_enabled and runtime_enabled
    categories = [
        category for category in limits.allowed_categories if category in profile.allowed_categories
    ]
    return AutonomyProfile(
        autonomy_enabled=enabled,
        allowed_categories=categories,
        max_nonessential_messages_daily=min(
            profile.max_nonessential_messages_daily,
            limits.max_nonessential_messages_daily,
        ),
        minimum_interval_minutes=max(
            profile.minimum_interval_minutes, limits.minimum_interval_floor
        ),
        quiet_start=profile.quiet_start,
        quiet_end=profile.quiet_end,
        max_research_tasks_daily=min(
            limits.max_research_tasks_daily
            if profile.max_research_tasks_daily is None
            else profile.max_research_tasks_daily,
            limits.max_research_tasks_daily,
        ),
        daily_model_budget_micro=min(
            limits.daily_model_budget_micro
            if profile.daily_model_budget_micro is None
            else profile.daily_model_budget_micro,
            limits.daily_model_budget_micro,
        ),
        monthly_model_budget_micro=min(
            limits.monthly_model_budget_micro
            if profile.monthly_model_budget_micro is None
            else profile.monthly_model_budget_micro,
            limits.monthly_model_budget_micro,
        ),
        wechat_proactive_enabled=(
            enabled
            and profile.wechat_proactive_enabled
            and limits.wechat_proactive_available
            and (
                "cognitive_share" in categories
                or "conversation_followup" in categories
                or "weekly_digest" in categories
                or {"world_followup", "intention_reminder"}.issubset(categories)
            )
        ),
    )


def _read_row(connection: sqlite3.Connection) -> tuple[int, str | None]:
    row = connection.execute(
        "SELECT revision,value_json FROM settings WHERE key=?", (PROFILE_KEY,)
    ).fetchone()
    return (int(row["revision"]), row["value_json"]) if row else (0, None)


def get_autonomy_profile(
    connection: sqlite3.Connection,
    *,
    settings: Settings,
    restore_quarantined: bool = False,
    runtime_enabled: bool | None = None,
) -> AutonomyProfileSnapshot:
    revision, raw_value = _read_row(connection)
    limits = _limits(settings, restore_quarantined=restore_quarantined)
    default = _default_profile(settings)
    state: Literal["default", "configured", "review_required", "invalid"] = "default"
    profile = default
    if raw_value is not None:
        try:
            payload = json.loads(raw_value)
            if isinstance(payload, dict):
                stored_profile = payload.get("profile")
                if isinstance(stored_profile, dict):
                    stored_profile.setdefault("quiet_start", settings.autonomy.quiet_start)
                    stored_profile.setdefault("quiet_end", settings.autonomy.quiet_end)
            stored = _StoredProfile.model_validate(payload)
            if stored.ceiling_fingerprint != _ceiling_fingerprint(settings):
                state = "review_required"
            elif not _profile_within_limits(stored.profile, limits):
                state = "invalid"
            else:
                state = "configured"
                profile = stored.profile
        except (ValueError, TypeError):
            state = "invalid"
    operational = settings.autonomy.enabled and not restore_quarantined
    if runtime_enabled is not None:
        operational = operational and runtime_enabled
    effective = (
        _effective_profile(profile, limits, runtime_enabled=operational)
        if state in {"default", "configured"}
        else default
    )
    return AutonomyProfileSnapshot(
        revision=revision,
        ceiling_fingerprint=_ceiling_fingerprint(settings),
        state=state,
        profile=profile,
        effective=effective,
        limits=limits,
    )


def _validate_update(
    profile: AutonomyProfile,
    *,
    settings: Settings,
    restore_quarantined: bool,
) -> AutonomyProfileLimits:
    limits = _limits(settings, restore_quarantined=restore_quarantined)
    if not set(profile.allowed_categories).issubset(limits.allowed_categories):
        raise AutonomyProfileViolation(
            "category_not_server_allowed", "行为类别超出服务器允许范围。", status_code=400
        )
    if profile.max_nonessential_messages_daily > limits.max_nonessential_messages_daily:
        raise AutonomyProfileViolation(
            "daily_limit_exceeds_server_cap", "每日主动消息上限不能超过服务器上限。", status_code=400
        )
    if profile.minimum_interval_minutes < limits.minimum_interval_floor:
        raise AutonomyProfileViolation(
            "message_interval_below_server_floor", "主动消息间隔不能短于服务器下限。", status_code=400
        )
    if not _quiet_profile_covers(limits.quiet_start, limits.quiet_end, profile):
        raise AutonomyProfileViolation(
            "quiet_hours_below_server_floor",
            "个人静默时段必须完整覆盖服务器静默时段，只能延长、不能缩短。",
            status_code=400,
        )
    if (
        profile.max_research_tasks_daily is not None
        and profile.max_research_tasks_daily > limits.max_research_tasks_daily
    ):
        raise AutonomyProfileViolation(
            "research_daily_limit_exceeds_server_cap",
            "每日后台研究次数不能超过服务器上限。",
            status_code=400,
        )
    if (
        profile.daily_model_budget_micro is not None
        and profile.daily_model_budget_micro > limits.daily_model_budget_micro
    ):
        raise AutonomyProfileViolation(
            "daily_budget_exceeds_server_cap", "每日模型费用上限不能超过服务器上限。", status_code=400
        )
    if (
        profile.monthly_model_budget_micro is not None
        and profile.monthly_model_budget_micro > limits.monthly_model_budget_micro
    ):
        raise AutonomyProfileViolation(
            "monthly_budget_exceeds_server_cap", "每月模型费用上限不能超过服务器上限。", status_code=400
        )
    if profile.autonomy_enabled and not limits.autonomy_ceiling_enabled:
        raise AutonomyProfileViolation(
            "autonomy_disabled_by_server", "服务器尚未开放自主行为总开关。"
        )
    if profile.autonomy_enabled and restore_quarantined:
        raise AutonomyProfileViolation(
            "autonomy_restore_quarantined", "恢复隔离期间不能开启自主行为。"
        )
    if profile.wechat_proactive_enabled and not limits.wechat_proactive_available:
        raise AutonomyProfileViolation(
            "wechat_proactive_disabled_by_server", "服务器尚未开放主动微信发送。"
        )
    return limits


def _cancel_withdrawn_outbox(
    connection: sqlite3.Connection,
    *,
    previous: AutonomyProfile,
    updated: AutonomyProfile,
    now: str,
    cancel_all: bool = False,
) -> int:
    permissions_tightened = (
        cancel_all
        or (previous.autonomy_enabled and not updated.autonomy_enabled)
        or not set(previous.allowed_categories).issubset(updated.allowed_categories)
        or updated.max_nonessential_messages_daily < previous.max_nonessential_messages_daily
        or updated.minimum_interval_minutes > previous.minimum_interval_minutes
        or not _quiet_minutes(previous.quiet_start, previous.quiet_end).issubset(
            _quiet_minutes(updated.quiet_start, updated.quiet_end)
        )
        or (
            updated.daily_model_budget_micro is not None
            and previous.daily_model_budget_micro is not None
            and updated.daily_model_budget_micro < previous.daily_model_budget_micro
        )
        or (
            updated.monthly_model_budget_micro is not None
            and previous.monthly_model_budget_micro is not None
            and updated.monthly_model_budget_micro < previous.monthly_model_budget_micro
        )
        or (previous.wechat_proactive_enabled and not updated.wechat_proactive_enabled)
    )
    rows = connection.execute(
        "SELECT id,action_id,message_id FROM outbox WHERE status='pending'"
    ).fetchall()
    cancelled = 0
    for row in rows:
        if not permissions_tightened:
            continue
        connection.execute(
            "UPDATE outbox SET status='cancelled',updated_at=? WHERE id=? AND status='pending'",
            (now, row["id"]),
        )
        connection.execute(
            "UPDATE actions SET status='cancelled' WHERE id=? AND status IN ('pending','prepared')",
            (row["action_id"],),
        )
        if row["message_id"]:
            connection.execute(
        "UPDATE messages SET delivery_status='cancelled' WHERE id=? AND delivery_status='available'",
                (row["message_id"],),
            )
        cancelled += 1
    if permissions_tightened:
        connection.execute(
            "UPDATE conversation_followups SET status='cancelled',"
            "cancel_reason='authorization_withdrawn',updated_at=? "
            "WHERE status IN ('scheduled','queued','sending')",
            (now,),
        )
    return cancelled


def update_autonomy_profile(
    connection: sqlite3.Connection,
    *,
    update: AutonomyProfileUpdate,
    settings: Settings,
    now: datetime,
    restore_quarantined: bool = False,
) -> AutonomyProfileSnapshot:
    connection.execute("BEGIN IMMEDIATE")
    try:
        revision, raw_value = _read_row(connection)
        if update.revision != revision:
            raise AutonomyProfileConflict("profile revision changed")
        signature = _ceiling_fingerprint(settings)
        if update.ceiling_fingerprint != signature:
            raise AutonomyProfileViolation(
                "server_policy_changed",
                "服务器硬上限已变化，请刷新页面并重新检查权限。",
            )
        limits = _validate_update(
            update.profile, settings=settings, restore_quarantined=restore_quarantined
        )
        current = get_autonomy_profile(
            connection,
            settings=settings,
            restore_quarantined=restore_quarantined,
        )
        timestamp = utc_text(now)
        if current.state == "configured" and current.profile == update.profile:
            connection.commit()
            return current
        next_revision = revision + 1
        envelope = _StoredProfile(
            version=1,
            ceiling_fingerprint=signature,
            profile=update.profile,
        )
        connection.execute(
            "INSERT INTO settings(key,value_json,revision,updated_at) VALUES (?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,"
            "revision=excluded.revision,updated_at=excluded.updated_at",
            (
                PROFILE_KEY,
                envelope.model_dump_json(),
                next_revision,
                timestamp,
            ),
        )
        previous_effective = current.effective
        updated_effective = _effective_profile(
            update.profile,
            limits,
            runtime_enabled=settings.autonomy.enabled and not restore_quarantined,
        )
        cancelled_count = _cancel_withdrawn_outbox(
            connection,
            previous=previous_effective,
            updated=updated_effective,
            now=timestamp,
            cancel_all=(current.state in {"review_required", "invalid"} or revision == 0),
        )
        correlation_id = str(uuid4())
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid4()),
                "admin",
                "autonomy.profile.updated",
                "autonomy_profile",
                PROFILE_KEY,
                correlation_id,
                "success",
                timestamp,
            ),
        )
        connection.commit()
        return AutonomyProfileSnapshot(
            revision=next_revision,
            ceiling_fingerprint=signature,
            state="configured",
            profile=update.profile,
            effective=updated_effective,
            limits=limits,
            cancelled_pending_count=cancelled_count,
        )
    except Exception:
        connection.rollback()
        raise


def current_profile_revision(connection: sqlite3.Connection) -> int:
    return _read_row(connection)[0]
