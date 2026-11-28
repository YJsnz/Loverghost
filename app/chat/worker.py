from __future__ import annotations

import asyncio
import json
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.clock import Clock
from app.providers.base import ChatMessage, ModelProvider, ModelRequest, ModelResult
from app.providers.mock import MockProvider
from app.storage.db import open_database


ASSISTANT_MESSAGE_NAMESPACE = UUID("0d2de167-2d46-4718-9f40-3c0c13e72364")
MODEL_CALL_NAMESPACE = UUID("3946274a-38d8-4ea2-9003-559ed773fdbb")


class ChatEventPayload(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    conversation_id: str = Field(min_length=1, max_length=80)
    sender_ref: str = Field(min_length=1, max_length=100)
    channel: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=16_000)


class ChatReply(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    text: str = Field(min_length=1, max_length=16_000)


@dataclass(frozen=True)
class ClaimedEvent:
    event_id: str
    lease_token: str
    attempts: int
    payload: dict[str, Any]


def _utc_text(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("worker timestamps must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


class ChatWorker:
    def __init__(
        self,
        db_path: str | Path,
        clock: Clock,
        provider: ModelProvider | None = None,
        *,
        timeout_seconds: int = 45,
        max_retries: int = 2,
        max_output_tokens: int = 600,
        lease_seconds: int = 60,
        poll_interval_seconds: float = 0.2,
    ) -> None:
        if timeout_seconds <= 0 or max_retries < 0 or lease_seconds <= timeout_seconds:
            raise ValueError("worker timeout and lease settings are invalid")
        self.db_path = str(db_path)
        self.clock = clock
        self.provider = provider or MockProvider()
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max_retries + 1
        self.max_output_tokens = max_output_tokens
        self.lease_seconds = lease_seconds
        self.poll_interval_seconds = poll_interval_seconds

    def _claim(self) -> ClaimedEvent | None:
        now = self.clock.now()
        now_text = _utc_text(now)
        lease_until = _utc_text(now + timedelta(seconds=self.lease_seconds))
        connection = open_database(self.db_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            has_events_table = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='events'"
            ).fetchone()
            if has_events_table is None:
                connection.commit()
                return None
            connection.execute(
                "UPDATE events SET status='dead',error_code='attempts_exhausted',"
                "lease_token=NULL,lease_until=NULL "
                "WHERE source='web' AND kind='message.received' AND attempts>=? AND ("
                "(status='pending' AND (next_run_at IS NULL OR next_run_at<=?)) OR "
                "(status='processing' AND lease_until<=?))",
                (self.max_attempts, now_text, now_text),
            )
            row = connection.execute(
                "SELECT id,payload_json,attempts FROM events "
                "WHERE source='web' AND kind='message.received' AND ("
                "(status='pending' AND (next_run_at IS NULL OR next_run_at<=?)) OR "
                "(status='processing' AND lease_until<=?)) AND attempts<? "
                "ORDER BY received_at,id LIMIT 1",
                (now_text, now_text, self.max_attempts),
            ).fetchone()
            if row is None:
                connection.commit()
                return None
            lease_token = secrets.token_urlsafe(24)
            attempts = row["attempts"] + 1
            connection.execute(
                "UPDATE events SET status='processing',attempts=?,next_run_at=NULL,"
                "lease_token=?,lease_until=? WHERE id=?",
                (attempts, lease_token, lease_until, row["id"]),
            )
            connection.commit()
            payload = json.loads(row["payload_json"])
            return ClaimedEvent(row["id"], lease_token, attempts, payload)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _fail(self, job: ClaimedEvent, error_code: str) -> None:
        now = self.clock.now()
        now_text = _utc_text(now)
        retry_delay = min(2 ** (job.attempts - 1), 60)
        next_run_at = _utc_text(now + timedelta(seconds=retry_delay))
        status = "dead" if job.attempts >= self.max_attempts else "pending"
        connection = open_database(self.db_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "UPDATE events SET status=?,error_code=?,next_run_at=?,"
                "lease_token=NULL,lease_until=NULL WHERE id=? AND status='processing' "
                "AND lease_token=? AND lease_until>?",
                (
                    status,
                    error_code,
                    None if status == "dead" else next_run_at,
                    job.event_id,
                    job.lease_token,
                    now_text,
                ),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _complete(
        self,
        job: ClaimedEvent,
        payload: ChatEventPayload,
        result: ModelResult,
        reply: ChatReply,
        started_at: datetime,
    ) -> bool:
        finished_at = self.clock.now()
        timestamp = _utc_text(finished_at)
        assistant_message_id = str(uuid5(ASSISTANT_MESSAGE_NAMESPACE, job.event_id))
        model_call_id = str(uuid5(MODEL_CALL_NAMESPACE, f"{job.event_id}:{job.attempts}"))
        day_key = started_at.astimezone(timezone.utc).date().isoformat()
        month_key = started_at.astimezone(timezone.utc).strftime("%Y-%m")
        usage_json = json.dumps(
            {**result.usage, "cost_micro": 0, "mode": "mock"},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        connection = open_database(self.db_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT status,lease_token,lease_until FROM events WHERE id=?",
                (job.event_id,),
            ).fetchone()
            if (
                current is None
                or current["status"] != "processing"
                or current["lease_token"] != job.lease_token
                or current["lease_until"] <= _utc_text(finished_at)
            ):
                connection.rollback()
                return False
            connection.execute(
                "INSERT OR IGNORE INTO messages(id,event_id,conversation_id,role,channel,"
                "content,created_at,delivery_status) "
                "VALUES (?, ?, ?, 'assistant', 'web', ?, ?, 'available')",
                (
                    assistant_message_id,
                    job.event_id,
                    payload.conversation_id,
                    reply.text,
                    timestamp,
                ),
            )
            connection.execute(
                "INSERT OR IGNORE INTO model_calls(id,event_id,provider,model,purpose,"
                "day_key,month_key,status,reserved_micro,actual_micro,usage_json,"
                "provider_request_id,price_version,started_at,finished_at) "
                "VALUES (?, ?, ?, ?, 'chat', ?, ?, 'settled', 0, 0, ?, ?, ?, ?, ?)",
                (
                    model_call_id,
                    job.event_id,
                    result.provider,
                    result.model,
                    day_key,
                    month_key,
                    usage_json,
                    result.provider_request_id,
                    "mock-v1" if result.provider == "mock" else "unpriced",
                    _utc_text(started_at),
                    timestamp,
                ),
            )
            cursor = connection.execute(
                "UPDATE events SET status='done',error_code=NULL,lease_token=NULL,"
                "lease_until=NULL WHERE id=? AND status='processing' AND lease_token=?",
                (job.event_id, job.lease_token),
            )
            if cursor.rowcount != 1:
                connection.rollback()
                return False
            connection.commit()
            return True
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    async def run_once(self) -> bool:
        job = self._claim()
        if job is None:
            return False
        started_at = self.clock.now()
        try:
            payload = ChatEventPayload.model_validate(job.payload)
            request = ModelRequest(
                request_id=UUID(job.event_id),
                purpose="chat",
                messages=[
                    ChatMessage(
                        role="system",
                        content="你是中文数字伙伴。请直接、诚实地回应用户，不声称未执行的现实操作。",
                    ),
                    ChatMessage(role="user", content=payload.text),
                ],
                max_output_tokens=self.max_output_tokens,
                deadline=started_at + timedelta(seconds=self.timeout_seconds),
            )
            raw_result = await asyncio.wait_for(
                self.provider.generate(request),
                timeout=self.timeout_seconds,
            )
            result = (
                raw_result
                if isinstance(raw_result, ModelResult)
                else ModelResult.model_validate(raw_result)
            )
            if result.status != "ok":
                self._fail(job, "provider_failed")
                return True
            if result.provider != "mock" or result.model != "mock-v1":
                self._fail(job, "provider_not_enabled")
                return True
            reply = ChatReply(text=result.text)
            self._complete(job, payload, result, reply, started_at)
        except asyncio.CancelledError:
            raise
        except TimeoutError:
            self._fail(job, "provider_timeout")
        except ValidationError:
            self._fail(job, "invalid_provider_result")
        except Exception:
            self._fail(job, "provider_error")
        return True

    async def serve(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                worked = await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                worked = False
            if worked:
                continue
            try:
                await asyncio.wait_for(stop.wait(), timeout=self.poll_interval_seconds)
            except TimeoutError:
                pass
