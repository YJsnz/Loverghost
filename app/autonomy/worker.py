from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from app.autonomy.intentions import deliver_pending_web_outbox, deliver_pending_wechat_outbox, process_due_intentions
from app.cognition.policy import learn_explicit_feedback
from app.cognition.sharing import prepare_research_shares
from app.autonomy.motivation import refresh_motivated_intentions
from app.cognition.loop import cognitive_tick
from app.clock import Clock
from app.storage.db import open_database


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
        wechat_adapter=None,
        wechat_proactive_enabled: bool = False,
        share_channel: str | None = None,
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
        self.wechat_adapter = wechat_adapter
        self.wechat_proactive_enabled = wechat_proactive_enabled
        self.share_channel = share_channel

    def run_once(self) -> int:
        connection = open_database(self.db_path)
        try:
            policy = {
                "autonomy_enabled": self.enabled,
                "allowed_categories": self.allowed_categories,
                "timezone_name": self.timezone_name,
                "quiet_start": self.quiet_start,
                "quiet_end": self.quiet_end,
                "max_messages_daily": self.max_messages_daily,
                "minimum_interval_minutes": self.minimum_interval_minutes,
                "budget_available_micro": self.budget_available_micro,
                "notify_threshold": self.notify_threshold,
            }
            cognitive_tick(connection, now=self.clock.now(), enabled=self.enabled)
            refresh_motivated_intentions(
                connection, now=self.clock.now(), enabled=self.enabled,
                allowed_categories=self.allowed_categories,
            )
            learn_explicit_feedback(connection)
            delivered = deliver_pending_web_outbox(
                connection,
                now=self.clock.now(),
                limit=50,
                **policy,
            )
            due = process_due_intentions(
                connection,
                now=self.clock.now(),
                autonomy_enabled=self.enabled,
                allowed_categories=self.allowed_categories,
                timezone_name=self.timezone_name,
                quiet_start=self.quiet_start,
                quiet_end=self.quiet_end,
                max_messages_daily=self.max_messages_daily,
                minimum_interval_minutes=self.minimum_interval_minutes,
                budget_available_micro=self.budget_available_micro,
                notify_threshold=self.notify_threshold,
            )
            return delivered + due
        finally:
            connection.close()

    async def serve(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            with contextlib.suppress(Exception):
                self.run_once()
                if self.research_worker is not None:
                    await self.research_worker.run_once()
                    connection = open_database(self.db_path)
                    try:
                        prepare_research_shares(
                            connection, now=self.clock.now(), enabled=self.enabled,
                            allowed_categories=self.allowed_categories,
                            timezone_name=self.timezone_name, channel=self.share_channel,
                        )
                    finally:
                        connection.close()
                if self.wechat_adapter is not None and self.wechat_proactive_enabled:
                    connection = open_database(self.db_path)
                    try:
                        await deliver_pending_wechat_outbox(
                            connection, adapter=self.wechat_adapter, now=self.clock.now(),
                            autonomy_enabled=self.enabled, channel_enabled=True,
                            allowed_categories=self.allowed_categories,
                            timezone_name=self.timezone_name, quiet_start=self.quiet_start,
                            quiet_end=self.quiet_end, max_messages_daily=self.max_messages_daily,
                            minimum_interval_minutes=self.minimum_interval_minutes,
                            budget_available_micro=self.budget_available_micro,
                            notify_threshold=self.notify_threshold,
                        )
                    finally:
                        connection.close()
            try:
                await asyncio.wait_for(stop.wait(), timeout=self.tick_seconds)
            except TimeoutError:
                continue
