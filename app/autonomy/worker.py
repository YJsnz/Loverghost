from __future__ import annotations

import asyncio
import logging
import sqlite3
from datetime import timezone
from pathlib import Path

from app.autonomy.intentions import deliver_pending_web_outbox, deliver_pending_wechat_outbox, process_due_intentions
from app.cognition.policy import learn_explicit_feedback
from app.cognition.sharing import prepare_research_shares
from app.cognition.topics import prepare_explicit_profile_topic_shares
from app.autonomy.motivation import refresh_motivated_intentions
from app.cognition.loop import cognitive_tick
from app.autonomy.preferences import get_autonomy_profile
from app.autonomy.conversation_followup import (
    prepare_due_followups,
    schedule_after_delivered_question,
)
from app.autonomy.care_message import compose_pending_care_messages
from app.autonomy.topic_message import compose_pending_profile_topic_messages
from app.autonomy.health import (
    record_session_started,
    record_session_stopped,
    record_tick_failed,
    record_tick_started,
    record_tick_succeeded,
)
from app.life_planning.reminders import prepare_due_calendar_reminders
from app.providers.base import ModelProvider
from app.clock import Clock
from app.growth.learning import GrowthConflict, LearningTaskNotFound, start_learning_task
from app.growth.consolidation import consolidate_due_days
from app.settings import Settings
from app.storage.db import open_database


LOGGER = logging.getLogger(__name__)


def _safe_tick_error_code(error: Exception) -> str:
    if isinstance(error, sqlite3.Error):
        return "storage_error"
    if isinstance(error, TimeoutError):
        return "timeout"
    if isinstance(error, OSError):
        return "local_io_error"
    if error.__class__.__name__ in {
        "DeepSeekCallError",
        "PublicReadError",
        "WebSearchError",
        "WeixinError",
    }:
        return "upstream_error"
    if isinstance(error, ValueError):
        return "invalid_data"
    return "unexpected_error"


class AutonomyWorker:
    def __init__(
        self,
        db_path: str | Path,
        clock: Clock,
        *,
        enabled: bool,
        tick_seconds: int = 180,
        allowed_categories: tuple[str, ...] = (),
        timezone_name: str = "Asia/Shanghai",
        quiet_start: str = "22:30",
        quiet_end: str = "08:00",
        max_messages_daily: int = 2,
        minimum_interval_minutes: int = 120,
        budget_available_micro: int = 0,
        notify_threshold: float = 0.45,
        research_worker=None,
        weekly_digest_worker=None,
        wechat_adapter=None,
        wechat_proactive_enabled: bool = False,
        share_channel: str | None = None,
        provider: ModelProvider | None = None,
        model_ledger_db_path: str | Path | None = None,
        settings: Settings,
    ) -> None:
        if tick_seconds < 1:
            raise ValueError("autonomy tick interval must be positive")
        self.db_path = str(db_path)
        self.clock = clock
        self.enabled = enabled
        self.tick_seconds = tick_seconds
        self.allowed_categories = allowed_categories
        self.timezone_name = timezone_name
        self.quiet_start = quiet_start
        self.quiet_end = quiet_end
        self.max_messages_daily = max_messages_daily
        self.minimum_interval_minutes = minimum_interval_minutes
        self.budget_available_micro = budget_available_micro
        self.notify_threshold = notify_threshold
        self.research_worker = research_worker
        self.weekly_digest_worker = weekly_digest_worker
        self.wechat_adapter = wechat_adapter
        self.wechat_proactive_enabled = wechat_proactive_enabled
        self.share_channel = share_channel
        self.provider = provider or getattr(research_worker, "provider", None)
        self.model_ledger_db_path = str(model_ledger_db_path or db_path)
        self.settings = settings
        self._cognitive_choice = {"action": "wait", "reason_code": "not_run"}
        self._cognitive_choice_revision: int | None = None
        self.autonomy_last_error_code: str | None = None
        self.autonomy_last_error_at: str | None = None
        self.autonomy_consecutive_failures = 0
        self.autonomy_last_success_at: str | None = None
        self.autonomy_worker_started_at: str | None = None
        self.autonomy_worker_state = "stopped"
        self.autonomy_worker_start_count = 0
        self.autonomy_worker_total_ticks = 0

    def _persist_health(self, operation, **kwargs):
        connection = None
        try:
            connection = open_database(self.db_path)
            return operation(connection, now=self.clock.now(), **kwargs)
        except Exception as error:
            LOGGER.error(
                "autonomy_health_persist_failed",
                extra={"error_code": _safe_tick_error_code(error)},
            )
            return None
        finally:
            if connection is not None:
                connection.close()

    def _record_session_started(self) -> None:
        health = self._persist_health(record_session_started)
        if health is None:
            return
        self.autonomy_worker_state = health["state"]
        self.autonomy_worker_started_at = health["started_at"]
        self.autonomy_last_error_code = health["last_error_code"]
        self.autonomy_last_error_at = health["last_error_at"]
        self.autonomy_consecutive_failures = health["consecutive_failures"]
        self.autonomy_last_success_at = health["last_tick_succeeded_at"]
        self.autonomy_worker_start_count = health["start_count"]
        self.autonomy_worker_total_ticks = health["total_ticks"]

    def _record_tick_started(self) -> None:
        self.autonomy_worker_state = "running"
        self.autonomy_worker_total_ticks += 1
        self._persist_health(record_tick_started)

    def _record_session_stopped(self) -> None:
        self.autonomy_worker_state = "stopped"
        self._persist_health(record_session_stopped)

    def _record_tick_failure(self, error: Exception) -> None:
        self.autonomy_last_error_code = _safe_tick_error_code(error)
        self.autonomy_last_error_at = self.clock.now().astimezone(timezone.utc).isoformat(
            timespec="seconds"
        )
        self.autonomy_consecutive_failures += 1
        self.autonomy_worker_state = "degraded"
        self._persist_health(
            record_tick_failed,
            error_code=self.autonomy_last_error_code,
        )
        if self.autonomy_consecutive_failures == 1 or self.autonomy_consecutive_failures % 10 == 0:
            LOGGER.warning(
                "autonomy_tick_failed",
                extra={
                    "error_code": self.autonomy_last_error_code,
                    "consecutive_failures": self.autonomy_consecutive_failures,
                },
            )

    def _record_tick_success(self) -> None:
        self.autonomy_consecutive_failures = 0
        self.autonomy_last_success_at = self.clock.now().astimezone(timezone.utc).isoformat(
            timespec="seconds"
        )
        self.autonomy_worker_state = "running"
        self._persist_health(record_tick_succeeded)

    def _runtime_policy(self, connection) -> dict[str, object]:
        snapshot = get_autonomy_profile(
            connection,
            settings=self.settings,
            runtime_enabled=self.enabled,
        )
        effective = snapshot.effective
        return {
            "autonomy_enabled": effective.autonomy_enabled,
            "allowed_categories": tuple(effective.allowed_categories),
            "max_messages_daily": effective.max_nonessential_messages_daily,
            "minimum_interval_minutes": effective.minimum_interval_minutes,
            "quiet_start": effective.quiet_start,
            "quiet_end": effective.quiet_end,
            "max_research_tasks_daily": effective.max_research_tasks_daily,
            "max_learning_tasks_daily": (
                self.settings.learning.max_tasks_daily
                if "learning_practice" in effective.allowed_categories
                else 0
            ),
            "wechat_proactive_enabled": effective.wechat_proactive_enabled,
            "policy_revision": snapshot.revision,
        }

    async def flush_pending_wechat(self) -> int:
        """Deliver already-composed messages after a fresh owner inbound context arrives."""
        if self.wechat_adapter is None:
            return 0
        connection = open_database(self.db_path)
        try:
            runtime = self._runtime_policy(connection)
            if not runtime["autonomy_enabled"] or not runtime["wechat_proactive_enabled"]:
                return 0
            return await deliver_pending_wechat_outbox(
                connection,
                adapter=self.wechat_adapter,
                now=self.clock.now(),
                autonomy_enabled=bool(runtime["autonomy_enabled"]),
                channel_enabled=bool(runtime["wechat_proactive_enabled"]),
                allowed_categories=runtime["allowed_categories"],
                timezone_name=self.timezone_name,
                quiet_start=str(runtime["quiet_start"]),
                quiet_end=str(runtime["quiet_end"]),
                max_messages_daily=int(runtime["max_messages_daily"]),
                minimum_interval_minutes=int(runtime["minimum_interval_minutes"]),
                budget_available_micro=self.budget_available_micro,
                notify_threshold=self.notify_threshold,
                expected_profile_revision=int(runtime["policy_revision"]),
            )
        finally:
            connection.close()

    def note_chat_reply_delivered(self, message_id: str) -> bool:
        connection = open_database(self.db_path)
        try:
            return schedule_after_delivered_question(
                connection,
                message_id=message_id,
                now=self.clock.now(),
                settings=self.settings,
            )
        finally:
            connection.close()

    def run_once(self) -> int:
        connection = open_database(self.db_path)
        try:
            runtime = self._runtime_policy(connection)
            policy = {
                "autonomy_enabled": runtime["autonomy_enabled"],
                "allowed_categories": runtime["allowed_categories"],
                "timezone_name": self.timezone_name,
                "quiet_start": runtime["quiet_start"],
                "quiet_end": runtime["quiet_end"],
                "max_messages_daily": runtime["max_messages_daily"],
                "minimum_interval_minutes": runtime["minimum_interval_minutes"],
                "budget_available_micro": self.budget_available_micro,
                "notify_threshold": self.notify_threshold,
                "expected_profile_revision": runtime["policy_revision"],
            }
            research_allowed = (
                bool(runtime["autonomy_enabled"])
                and self.research_worker is not None
                and self.settings.learning.enabled
                and self.settings.web_read.enabled
                and int(runtime["max_research_tasks_daily"]) > 0
                and "cognitive_research" in runtime["allowed_categories"]
            )
            research_discovery_allowed = (
                research_allowed
                and self.settings.web_search.enabled
                and getattr(self.research_worker, "search_provider", None) is not None
            )
            world_followup_allowed = (
                bool(runtime["autonomy_enabled"])
                and {"world_followup", "intention_reminder"}.issubset(
                    runtime["allowed_categories"]
                )
            )
            topic_share_allowed = (
                bool(runtime["autonomy_enabled"])
                and bool(runtime["wechat_proactive_enabled"])
                and self.wechat_adapter is not None
                and self.share_channel == "personal_wechat"
                and "cognitive_share" in runtime["allowed_categories"]
            )
            self._cognitive_choice_revision = int(runtime["policy_revision"])
            refresh_motivated_intentions(
                connection,
                now=self.clock.now(),
                enabled=bool(runtime["autonomy_enabled"]),
                allowed_categories=runtime["allowed_categories"],
                expected_profile_revision=int(runtime["policy_revision"]),
            )
            self._cognitive_choice = cognitive_tick(
                connection,
                now=self.clock.now(),
                enabled=bool(runtime["autonomy_enabled"]),
                expected_profile_revision=int(runtime["policy_revision"]),
                research_allowed=research_allowed,
                research_discovery_allowed=research_discovery_allowed,
                research_max_tasks_daily=int(runtime["max_research_tasks_daily"]),
                learning_allowed=(
                    bool(runtime["autonomy_enabled"])
                    and self.settings.learning.enabled
                    and int(runtime["max_learning_tasks_daily"]) > 0
                    and "learning_practice" in runtime["allowed_categories"]
                ),
                learning_max_tasks_daily=int(runtime["max_learning_tasks_daily"]),
                learning_budget_micro=self.settings.budget.daily_micro,
                world_followup_allowed=world_followup_allowed,
                topic_share_allowed=topic_share_allowed,
                timezone_name=self.timezone_name,
            )
            consolidate_due_days(
                connection,
                now=self.clock.now(),
                timezone_name=self.timezone_name,
                local_time=self.settings.learning.consolidation_local_time,
                enabled=(
                    bool(runtime["autonomy_enabled"])
                    and "memory_consolidation" in runtime["allowed_categories"]
                ),
            )
            if self._cognitive_choice.get("action") == "learning_practice":
                current_policy = get_autonomy_profile(
                    connection,
                    settings=self.settings,
                    runtime_enabled=self.enabled,
                )
                learning_authorized = (
                    current_policy.revision == self._cognitive_choice_revision
                    and current_policy.effective.autonomy_enabled
                    and self.settings.learning.enabled
                    and "learning_practice" in current_policy.effective.allowed_categories
                )
                if learning_authorized:
                    def recheck_learning_authorization(current_connection) -> bool:
                        latest_policy = get_autonomy_profile(
                            current_connection,
                            settings=self.settings,
                            runtime_enabled=self.enabled,
                        )
                        return (
                            latest_policy.revision == self._cognitive_choice_revision
                            and latest_policy.effective.autonomy_enabled
                            and self.settings.learning.enabled
                            and "learning_practice" in latest_policy.effective.allowed_categories
                        )

                    try:
                        start_learning_task(
                            connection,
                            task_id=str(self._cognitive_choice["learning_task_id"]),
                            idempotency_key=(
                                f"autonomy-learning-start:{self._cognitive_choice['learning_task_id']}"
                            ),
                            enabled=self.settings.learning.enabled,
                            now=self.clock.now(),
                            timezone_name=self.timezone_name,
                            max_tasks_daily=int(runtime["max_learning_tasks_daily"]),
                            daily_budget_micro=self.settings.budget.daily_micro,
                            authorization_check=recheck_learning_authorization,
                        )
                    except (GrowthConflict, LearningTaskNotFound):
                        self._cognitive_choice = {
                            "action": "wait",
                            "reason_code": "learning_task_start_blocked",
                        }
                else:
                    self._cognitive_choice = {
                        "action": "wait",
                        "reason_code": "autonomy_policy_changed",
                    }
            learn_explicit_feedback(connection)
            prepare_due_followups(connection, now=self.clock.now(), settings=self.settings)
            delivered = deliver_pending_web_outbox(
                connection,
                now=self.clock.now(),
                limit=50,
                **policy,
            )
            due = process_due_intentions(
                connection,
                now=self.clock.now(),
                autonomy_enabled=bool(runtime["autonomy_enabled"]),
                allowed_categories=runtime["allowed_categories"],
                timezone_name=self.timezone_name,
                quiet_start=str(runtime["quiet_start"]),
                quiet_end=str(runtime["quiet_end"]),
                max_messages_daily=int(runtime["max_messages_daily"]),
                minimum_interval_minutes=int(runtime["minimum_interval_minutes"]),
                budget_available_micro=self.budget_available_micro,
                notify_threshold=self.notify_threshold,
                expected_profile_revision=int(runtime["policy_revision"]),
                selected_intention_id=(
                    self._cognitive_choice.get("intention_id")
                    if self._cognitive_choice.get("action") in {"intention_reminder", "world_followup"}
                    else ""
                ),
                wechat_proactive_enabled=bool(runtime["wechat_proactive_enabled"]),
            )
            calendar_reminders = prepare_due_calendar_reminders(
                connection,
                now=self.clock.now(),
                autonomy_enabled=bool(runtime["autonomy_enabled"]),
                allowed_categories=runtime["allowed_categories"],
                wechat_proactive_enabled=bool(runtime["wechat_proactive_enabled"]),
                timezone_name=self.timezone_name,
                quiet_start=str(runtime["quiet_start"]),
                quiet_end=str(runtime["quiet_end"]),
                max_messages_daily=int(runtime["max_messages_daily"]),
                minimum_interval_minutes=int(runtime["minimum_interval_minutes"]),
                expected_profile_revision=int(runtime["policy_revision"]),
            )
            return delivered + due + calendar_reminders
        finally:
            connection.close()

    async def serve(self, stop: asyncio.Event) -> None:
        self._record_session_started()
        try:
            while not stop.is_set():
                self._record_tick_started()
                try:
                    self.run_once()
                    if self.weekly_digest_worker is not None:
                        await self.weekly_digest_worker.run_due_once()
                    connection = open_database(self.db_path)
                    try:
                        runtime = self._runtime_policy(connection)
                    finally:
                        connection.close()
                    if (
                        self.research_worker is not None
                        and self._cognitive_choice.get("action") == "research"
                        and self._cognitive_choice.get("research_id") is not None
                        and self._cognitive_choice_revision is not None
                        and int(runtime["policy_revision"]) == self._cognitive_choice_revision
                        and runtime["autonomy_enabled"]
                        and int(runtime["max_research_tasks_daily"]) > 0
                        and "cognitive_research" in runtime["allowed_categories"]
                    ):
                        await self.research_worker.run_once(
                            expected_profile_revision=self._cognitive_choice_revision,
                            research_id=self._cognitive_choice.get("research_id"),
                        )
                    connection = open_database(self.db_path)
                    try:
                        runtime = self._runtime_policy(connection)
                        if runtime["autonomy_enabled"]:
                            prepare_research_shares(
                                connection,
                                now=self.clock.now(),
                                enabled=True,
                                allowed_categories=runtime["allowed_categories"],
                                timezone_name=self.timezone_name,
                                channel=(
                                    self.share_channel
                                    if runtime["wechat_proactive_enabled"]
                                    else None
                                ),
                                research_id=(
                                    self._cognitive_choice.get("research_id")
                                    if (
                                        self._cognitive_choice.get("action") == "share"
                                        and self._cognitive_choice_revision == int(runtime["policy_revision"])
                                    )
                                    else None
                                ),
                                expected_profile_revision=int(runtime["policy_revision"]),
                            )
                        prepare_explicit_profile_topic_shares(
                            connection,
                            now=self.clock.now(),
                            enabled=bool(runtime["autonomy_enabled"]),
                            allowed_categories=runtime["allowed_categories"],
                            channel=(
                                self.share_channel
                                if runtime["wechat_proactive_enabled"]
                                else None
                            ),
                            timezone_name=self.timezone_name,
                            expected_profile_revision=int(runtime["policy_revision"]),
                        )
                    finally:
                        connection.close()
                    connection = open_database(self.db_path)
                    try:
                        runtime = self._runtime_policy(connection)
                        policy_revision = int(runtime["policy_revision"])
                        if (
                            self.wechat_adapter is not None
                            and runtime["wechat_proactive_enabled"]
                            and runtime["autonomy_enabled"]
                        ):
                            await compose_pending_care_messages(
                                self.db_path,
                                ledger_db_path=self.model_ledger_db_path,
                                provider=self.provider,
                                settings=self.settings,
                                clock=self.clock,
                                expected_profile_revision=policy_revision,
                            )
                            await compose_pending_profile_topic_messages(
                                self.db_path,
                                ledger_db_path=self.model_ledger_db_path,
                                provider=self.provider,
                                settings=self.settings,
                                clock=self.clock,
                                expected_profile_revision=policy_revision,
                            )
                    finally:
                        connection.close()
                    connection = open_database(self.db_path)
                    try:
                        runtime = self._runtime_policy(connection)
                        if self.wechat_adapter is not None and runtime["wechat_proactive_enabled"]:
                            await deliver_pending_wechat_outbox(
                                connection,
                                adapter=self.wechat_adapter,
                                now=self.clock.now(),
                                autonomy_enabled=bool(runtime["autonomy_enabled"]),
                                channel_enabled=bool(runtime["wechat_proactive_enabled"]),
                                allowed_categories=runtime["allowed_categories"],
                                timezone_name=self.timezone_name,
                                quiet_start=str(runtime["quiet_start"]),
                                quiet_end=str(runtime["quiet_end"]),
                                max_messages_daily=int(runtime["max_messages_daily"]),
                                minimum_interval_minutes=int(runtime["minimum_interval_minutes"]),
                                budget_available_micro=self.budget_available_micro,
                                notify_threshold=self.notify_threshold,
                                expected_profile_revision=int(runtime["policy_revision"]),
                            )
                    finally:
                        connection.close()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self._record_tick_failure(exc)
                else:
                    self._record_tick_success()
                try:
                    await asyncio.wait_for(stop.wait(), timeout=self.tick_seconds)
                except TimeoutError:
                    continue
        finally:
            self._record_session_stopped()
