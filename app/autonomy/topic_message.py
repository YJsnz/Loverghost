from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.autonomy.care_message import _background_spend, _remaining_model_budget
from app.autonomy.intentions import _notification_usage, _time_segment, feedback_score_adjustment
from app.autonomy.policy import NotificationContext, notification_gate
from app.autonomy.preferences import get_autonomy_profile
from app.budget.service import (
    BudgetExceeded,
    BudgetPolicyChanged,
    Reservation,
    cancel_model_call,
    mark_model_call_uncertain,
    reserve_model_call,
    settle_model_call,
)
from app.clock import Clock
from app.cognition.topic_rules import explicit_profile_topic
from app.emotion.continuity import get_affective_state, tone_guidance
from app.memory.store import _search_tokens, utc_text
from app.providers.base import ChatMessage, ModelProvider, ModelRequest
from app.providers.deepseek import DeepSeekCallError
from app.settings import Settings
from app.storage.db import open_database


_NAMESPACE = NAMESPACE_URL
_MAX_PROMPT_BYTES = 1_400
_MAX_OUTPUT_TOKENS = 512
_MAX_CALL_COST_MICRO = 50_000
_UNSUPPORTED_CLAIMS = (
    "你肯定", "你一定", "我知道你", "我一直在想你", "我一直担心你",
    "别不理我", "怎么还没", "是不是不在乎", "我担心死了",
)


class TopicShareMessage(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    text: str = Field(min_length=12, max_length=120)

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        if value != value.strip() or any(ord(character) < 32 for character in value):
            raise ValueError("topic message contains invalid whitespace")
        if value.count("？") + value.count("?") != 1:
            raise ValueError("topic message must contain one gentle question")
        if any(marker in value for marker in _UNSUPPORTED_CLAIMS):
            raise ValueError("topic message contains pressure or unsupported claims")
        if "http://" in value.lower() or "https://" in value.lower() or "```" in value:
            raise ValueError("topic message contains unsupported markup")
        return value


def _call_id(outbox_id: str) -> str:
    return str(uuid5(_NAMESPACE, f"loverghost:profile-topic-message:{outbox_id}"))


def _prompt(topic: str, *, style_guidance: str) -> tuple[list[ChatMessage], int]:
    system = (
        "你是 LoverGhost：俏皮风趣但不轻浮，温暖认真，像熟悉的朋友自然聊天。"
        "根据用户明确记录过的一个兴趣，写一条可以直接发给用户的中文消息，轻松开启讨论。"
        "语气可以在简短分享、自然联想或开放问题之间变化，不要像客服模板；每次避免重复固定开头。"
        "只根据给定兴趣，不推断用户近况、情绪或生活细节，不编造事实，不声称刚查过资料或做过未做的事。"
        "不催回复、不制造内疚、不宣称想念或担心，不提内部状态或思维过程。"
        "写一到两句，最多 120 字，恰好包含一个轻松的问题；只输出消息正文，不要引号、标题或解释。"
        + ("\n" + style_guidance if style_guidance else "")
    )
    user = json.dumps({"explicit_user_interest": topic}, ensure_ascii=False, separators=(",", ":"))
    messages = [ChatMessage(role="system", content=system), ChatMessage(role="user", content=user)]
    prompt_bytes = sum(len(message.content.encode("utf-8")) + 16 for message in messages)
    return messages, prompt_bytes


def _topic_source(connection: sqlite3.Connection, action_json: str, *, now: datetime):
    try:
        decision = json.loads(action_json)
    except (TypeError, ValueError):
        return None, None
    memory_id = decision.get("source_memory_id") if isinstance(decision, dict) else None
    revision = decision.get("source_memory_revision") if isinstance(decision, dict) else None
    if not isinstance(memory_id, str) or type(revision) is not int:
        return None, None
    memory = connection.execute(
        "SELECT id,type,predicate,object_json,explicit,sensitivity,status,revision,valid_from,expires_at,valid_to "
        "FROM memories WHERE id=? AND revision=?", (memory_id, revision)
    ).fetchone()
    topic = explicit_profile_topic(memory, now=now)
    return (memory, topic) if topic is not None else (None, None)


def _mark_terminal(
    connection: sqlite3.Connection,
    *,
    outbox_id: str,
    status: str,
    reason: str,
    now: datetime,
) -> None:
    if status not in {"failed", "unknown", "cancelled"}:
        raise ValueError("invalid topic draft terminal state")
    timestamp = utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        row = connection.execute(
            "SELECT action_id,status FROM outbox WHERE id=?", (outbox_id,)
        ).fetchone()
        if row is None:
            connection.rollback()
            return
        if row["status"] == "pending":
            connection.execute(
                "UPDATE outbox SET status=?,updated_at=? WHERE id=? AND status='pending'",
                ("cancelled" if status == "cancelled" else "failed", timestamp, outbox_id),
            )
        connection.execute(
            "UPDATE proactive_message_drafts SET status=?,error_code=?,updated_at=? "
            "WHERE outbox_id=? AND status IN ('queued','generating')",
            (status, reason, timestamp, outbox_id),
        )
        action_status = "cancelled" if status == "cancelled" else "failed" if status == "failed" else "unknown"
        connection.execute(
            "UPDATE actions SET status=?,reason_code=?,decision_json=json_set(decision_json,"
            "'$.outcome',?,'$.message_sent',false) WHERE id=? AND status IN ('pending','prepared','sending')",
            (action_status, reason, f"topic_message_{status}", row["action_id"]),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid5(_NAMESPACE, f"topic-audit:{outbox_id}:{status}:{reason}")), "scheduler",
             "proactive_topic.draft", "outbox", outbox_id, outbox_id, reason, timestamp),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def _save_generated(
    connection: sqlite3.Connection,
    *,
    outbox_id: str,
    message: TopicShareMessage,
    memory_id: str,
    memory_revision: int,
    provider_name: str,
    model_name: str,
    expected_profile_revision: int,
    settings: Settings,
    now: datetime,
) -> bool:
    timestamp = utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        profile = get_autonomy_profile(connection, settings=settings)
        pending = connection.execute(
            "SELECT o.action_id,o.payload_json,o.status,a.reason_code,a.decision_json "
            "FROM outbox o JOIN actions a ON a.id=o.action_id WHERE o.id=?",
            (outbox_id,),
        ).fetchone()
        current_memory, topic = _topic_source(connection, pending["decision_json"], now=now) if pending else (None, None)
        if (
            pending is None or pending["status"] != "pending"
            or pending["reason_code"] != "explicit_profile_topic"
            or profile.revision != expected_profile_revision
            or not profile.effective.autonomy_enabled
            or not profile.effective.wechat_proactive_enabled
            or "cognitive_share" not in profile.effective.allowed_categories
            or current_memory is None or current_memory["id"] != memory_id
            or current_memory["revision"] != memory_revision or topic is None
        ):
            connection.execute(
                "UPDATE proactive_message_drafts SET status='cancelled',error_code='policy_or_source_changed',updated_at=? "
                "WHERE outbox_id=? AND status='generating'", (timestamp, outbox_id)
            )
            connection.execute("UPDATE outbox SET status='cancelled',updated_at=? WHERE id=? AND status='pending'",
                               (timestamp, outbox_id))
            if pending is not None:
                connection.execute("UPDATE actions SET status='cancelled',reason_code='policy_or_source_changed' "
                                   "WHERE id=? AND status='pending'", (pending["action_id"],))
            connection.commit()
            return False
        tokens = [token for token in _search_tokens(topic) if len(token) > 1]
        if not tokens or not any(token in message.text for token in tokens):
            raise ValueError("topic_message_not_grounded")
        payload = json.loads(pending["payload_json"])
        payload.update({
            "text": message.text,
            "generated_by": provider_name,
            "model": model_name,
            "source_memory_id": memory_id,
            "source_memory_revision": memory_revision,
        })
        connection.execute(
            "UPDATE outbox SET payload_json=?,updated_at=? WHERE id=? AND status='pending'",
            (json.dumps(payload, ensure_ascii=False, separators=(",", ":")), timestamp, outbox_id),
        )
        connection.execute(
            "UPDATE proactive_message_drafts SET status='generated',error_code=NULL,updated_at=? "
            "WHERE outbox_id=? AND status='generating'", (timestamp, outbox_id)
        )
        connection.execute(
            "UPDATE actions SET evidence_json=?,decision_json=json_set(decision_json,"
            "'$.message_generated',true,'$.message_sent',false,'$.model_provider',?,'$.model',?) "
            "WHERE id=? AND status='pending'",
            (json.dumps([memory_id]), provider_name, model_name, pending["action_id"]),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid5(_NAMESPACE, f"topic-audit:{outbox_id}:generated")), "scheduler",
             "proactive_topic.generated", "outbox", outbox_id, outbox_id, "success", timestamp),
        )
        connection.commit()
        return True
    except Exception:
        connection.rollback()
        raise


async def compose_pending_profile_topic_messages(
    db_path: str | Path,
    *,
    ledger_db_path: str | Path | None = None,
    provider: ModelProvider | None,
    settings: Settings,
    clock: Clock,
    expected_profile_revision: int,
    limit: int = 1,
) -> int:
    """Generate a budgeted, source-grounded owner message; never authorizes delivery."""
    if not 1 <= limit <= 4:
        raise ValueError("topic draft limit is outside supported bounds")
    connection = open_database(db_path)
    ledger_path = Path(ledger_db_path or db_path)
    same_ledger = Path(db_path).resolve() == ledger_path.resolve()
    ledger_connection = connection if same_ledger else open_database(ledger_path)
    try:
        candidates = list(connection.execute(
            "SELECT o.id,o.action_id,o.target_ref,o.expires_at,d.status AS draft_status,"
            "a.reason_code,a.decision_json FROM outbox o "
            "JOIN proactive_message_drafts d ON d.outbox_id=o.id "
            "JOIN actions a ON a.id=o.action_id "
            "WHERE o.channel='personal_wechat' AND o.status='pending' AND d.status='queued' "
            "AND a.reason_code='explicit_profile_topic' "
            "ORDER BY o.created_at,o.id LIMIT ?", (limit,)
        ))
        for candidate in candidates:
            now = clock.now()
            snapshot = get_autonomy_profile(connection, settings=settings)
            if (
                snapshot.revision != expected_profile_revision
                or not snapshot.effective.autonomy_enabled
                or not snapshot.effective.wechat_proactive_enabled
                or "cognitive_share" not in snapshot.effective.allowed_categories
                or not settings.channels.wechat_enabled
                or not settings.channels.wechat_proactive_enabled
                or candidate["target_ref"] != "owner"
            ):
                _mark_terminal(connection, outbox_id=candidate["id"], status="cancelled",
                               reason="authorization_unavailable", now=now)
                continue
            memory, topic = _topic_source(connection, candidate["decision_json"], now=now)
            if memory is None or topic is None:
                _mark_terminal(connection, outbox_id=candidate["id"], status="cancelled",
                               reason="topic_source_changed", now=now)
                continue
            if provider is None or getattr(provider, "provider", "mock") != "deepseek":
                _mark_terminal(connection, outbox_id=candidate["id"], status="failed",
                               reason="deepseek_required_for_external_message", now=now)
                continue
            affect = get_affective_state(connection, now=now)
            messages, prompt_bytes = _prompt(topic, style_guidance=tone_guidance(affect))
            max_input_tokens = min(settings.model.max_input_tokens, _MAX_PROMPT_BYTES)
            max_output_tokens = min(settings.model.max_output_tokens, _MAX_OUTPUT_TOKENS)
            if prompt_bytes > max_input_tokens:
                _mark_terminal(connection, outbox_id=candidate["id"], status="failed",
                               reason="topic_prompt_too_large", now=now)
                continue
            estimate = provider.estimate_cost_micro(max_input_tokens, max_output_tokens)
            if estimate <= 0 or estimate > _MAX_CALL_COST_MICRO:
                _mark_terminal(connection, outbox_id=candidate["id"], status="failed",
                               reason="topic_message_cost_cap", now=now)
                continue
            effective = snapshot.effective
            remaining_budget = _remaining_model_budget(
                ledger_connection, now=now, timezone_name=settings.identity.timezone,
                daily_limit_micro=effective.daily_model_budget_micro,
                monthly_limit_micro=effective.monthly_model_budget_micro,
            )
            daily_background_limit = int(effective.daily_model_budget_micro * settings.budget.background_fraction)
            monthly_background_limit = int(effective.monthly_model_budget_micro * settings.budget.background_fraction)
            if (
                remaining_budget < estimate
                or _background_spend(ledger_connection, now=now, timezone_name=settings.identity.timezone,
                                     period_type="day") + estimate > daily_background_limit
                or _background_spend(ledger_connection, now=now, timezone_name=settings.identity.timezone,
                                     period_type="month") + estimate > monthly_background_limit
            ):
                _mark_terminal(connection, outbox_id=candidate["id"], status="failed",
                               reason="background_budget_exhausted", now=now)
                continue
            daily_sent, minutes_since_last = _notification_usage(
                connection, now=now, timezone_name=settings.identity.timezone,
                include_pending=True, channel="personal_wechat", exclude_outbox_id=candidate["id"],
            )
            stopped = connection.execute(
                "SELECT 1 FROM autonomy_category_blocks WHERE category='cognitive_share'"
            ).fetchone() is not None
            gate_reason = notification_gate(now, NotificationContext(
                autonomy_enabled=True, category_allowed=True, category_stopped=stopped,
                quiet_start=effective.quiet_start, quiet_end=effective.quiet_end,
                timezone=settings.identity.timezone, daily_sent=daily_sent,
                max_daily=effective.max_nonessential_messages_daily,
                minutes_since_last=minutes_since_last,
                minimum_interval_minutes=effective.minimum_interval_minutes,
                budget_available_micro=remaining_budget, estimated_cost_micro=estimate,
                expires_at=datetime.fromisoformat(candidate["expires_at"]) if candidate["expires_at"] else None,
            ))
            adjustment = feedback_score_adjustment(
                connection, category="cognitive_share", time_segment=_time_segment(now, settings.identity.timezone)
            )
            if gate_reason == "allowed" and max(0.0, min(1.0, 0.5 + adjustment)) < settings.autonomy.notify_threshold:
                gate_reason = "score_below_threshold"
            if gate_reason != "allowed":
                _mark_terminal(connection, outbox_id=candidate["id"], status="cancelled",
                               reason=gate_reason, now=now)
                continue

            connection.execute("BEGIN IMMEDIATE")
            try:
                current_profile = get_autonomy_profile(connection, settings=settings)
                current = connection.execute(
                    "SELECT status FROM proactive_message_drafts WHERE outbox_id=?", (candidate["id"],)
                ).fetchone()
                if current is None or current["status"] != "queued" or current_profile.revision != expected_profile_revision:
                    connection.rollback()
                    continue
                connection.execute(
                    "UPDATE proactive_message_drafts SET status='generating',error_code=NULL,updated_at=? "
                    "WHERE outbox_id=? AND status='queued'", (utc_text(now), candidate["id"])
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

            call_id = _call_id(candidate["id"])
            reservation: Reservation | None = None
            call_started = False
            call_outcome_known = False
            try:
                reservation = reserve_model_call(
                    ledger_path, call_id=call_id, event_id=None, provider="deepseek",
                    model=str(getattr(provider, "model_id", settings.model.model_id or "deepseek")),
                    purpose="autonomy_message", now=now, estimate_micro=estimate,
                    daily_limit_micro=effective.daily_model_budget_micro,
                    monthly_limit_micro=effective.monthly_model_budget_micro,
                    timezone_name=settings.identity.timezone,
                    price_version=str(getattr(provider, "price_version", "unknown")),
                    expected_profile_revision=expected_profile_revision if same_ledger else None,
                )
                connection.execute("BEGIN IMMEDIATE")
                try:
                    connection.execute(
                        "UPDATE proactive_message_drafts SET model_call_id=?,updated_at=? "
                        "WHERE outbox_id=? AND status='generating'", (call_id, utc_text(now), candidate["id"])
                    )
                    connection.commit()
                except Exception:
                    connection.rollback()
                    raise
                request = ModelRequest(
                    request_id=UUID(call_id), purpose="autonomy_message", messages=messages,
                    max_output_tokens=max_output_tokens, deadline=now + timedelta(seconds=settings.model.timeout_seconds),
                )
                call_started = True
                result = await asyncio.wait_for(provider.generate(request), timeout=settings.model.timeout_seconds)
                if result.status != "ok" or result.provider != "deepseek" or result.model != getattr(provider, "model_id", None):
                    raise ValueError("topic_provider_result_invalid")
                actual_cost = provider.cost_for_usage_micro(result.usage)
                over_budget = settle_model_call(
                    ledger_path, reservation, actual_micro=actual_cost, usage=result.usage,
                    provider_request_id=result.provider_request_id, finished_at=clock.now(),
                )
                reservation = None
                call_outcome_known = True
                if over_budget:
                    raise ValueError("topic_actual_cost_over_budget")
                draft = TopicShareMessage(text=result.text.strip())
                if _save_generated(
                    connection, outbox_id=candidate["id"], message=draft,
                    memory_id=memory["id"], memory_revision=memory["revision"],
                    provider_name=result.provider, model_name=result.model,
                    expected_profile_revision=expected_profile_revision, settings=settings, now=clock.now(),
                ):
                    return 1
                _mark_terminal(connection, outbox_id=candidate["id"], status="cancelled",
                               reason="policy_or_source_changed", now=clock.now())
            except BudgetPolicyChanged:
                if reservation is not None:
                    cancel_model_call(ledger_path, reservation, finished_at=clock.now())
                _mark_terminal(connection, outbox_id=candidate["id"], status="cancelled",
                               reason="autonomy_policy_changed", now=clock.now())
            except BudgetExceeded:
                if reservation is not None:
                    cancel_model_call(ledger_path, reservation, finished_at=clock.now())
                _mark_terminal(connection, outbox_id=candidate["id"], status="failed",
                               reason="model_budget_exhausted", now=clock.now())
            except Exception as exc:
                settled_error_cost = False
                if (
                    reservation is not None
                    and isinstance(exc, DeepSeekCallError)
                    and exc.usage is not None
                ):
                    try:
                        actual_cost = provider.cost_for_usage_micro(exc.usage)
                        over_budget = settle_model_call(
                            ledger_path, reservation, actual_micro=actual_cost,
                            usage={
                                **exc.usage,
                                "cost_micro": actual_cost,
                                "mode": "external",
                                "cost_basis": "configured_price_ceiling",
                            },
                            provider_request_id=exc.provider_request_id,
                            finished_at=clock.now(),
                        )
                        reservation = None
                        call_outcome_known = True
                        settled_error_cost = True
                    except Exception:
                        pass
                if reservation is not None:
                    uncertain = call_started and getattr(exc, "uncertain", True)
                    (mark_model_call_uncertain if uncertain else cancel_model_call)(
                        ledger_path, reservation, finished_at=clock.now()
                    )
                if settled_error_cost and over_budget:
                    reason = "topic_actual_cost_over_budget"
                else:
                    reason = (
                        exc.code if isinstance(exc, DeepSeekCallError)
                        else str(exc) if str(exc) in {
                            "topic_provider_result_invalid", "topic_actual_cost_over_budget",
                            "topic_message_not_grounded",
                        }
                        else "topic_model_outcome_unknown" if call_started and not call_outcome_known
                        and getattr(exc, "uncertain", True) else "topic_message_generation_failed"
                    )
                status = "unknown" if call_started and not call_outcome_known and getattr(exc, "uncertain", True) else "failed"
                _mark_terminal(connection, outbox_id=candidate["id"], status=status, reason=reason, now=clock.now())
        return 0
    finally:
        if not same_ledger:
            ledger_connection.close()
        connection.close()
