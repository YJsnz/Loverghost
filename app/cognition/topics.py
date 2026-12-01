from __future__ import annotations

import json
from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from app.autonomy.intentions import _time_segment
from app.autonomy.preferences import current_profile_revision
from app.cognition.topic_rules import explicit_profile_topic
from app.memory.store import utc_text


def profile_topic_for_thought(connection, *, thought: dict, now: datetime) -> dict | None:
    memory_id = thought.get("source_memory_id")
    if not isinstance(memory_id, str):
        return None
    memory = connection.execute(
        "SELECT id,type,predicate,object_json,explicit,sensitivity,status,revision,valid_from,expires_at,valid_to "
        "FROM memories WHERE id=? AND revision=?",
        (memory_id, thought["source_revision"]),
    ).fetchone()
    topic = explicit_profile_topic(memory, now=now)
    if topic is None:
        return None
    return {
        "memory_id": memory_id,
        "memory_revision": memory["revision"],
        "thought_id": thought["id"],
        "priority": thought["priority"],
        "topic": topic,
    }


def prepare_explicit_profile_topic_shares(
    connection,
    *,
    now: datetime,
    enabled: bool,
    allowed_categories: tuple[str, ...],
    channel: str | None,
    timezone_name: str,
    expected_profile_revision: int | None = None,
) -> int:
    """Create idempotent owner-only messages for selected, confirmed profile topics."""
    if not enabled or "cognitive_share" not in allowed_categories or channel != "personal_wechat":
        return 0
    timestamp = utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        if (
            expected_profile_revision is not None
            and current_profile_revision(connection) != expected_profile_revision
        ):
            connection.rollback()
            return 0
        decisions = list(connection.execute(
            "SELECT d.id AS decision_id,d.thought_id,t.source_memory_id,t.source_revision,t.priority "
            "FROM cognitive_decisions d JOIN thought_pool t ON t.id=d.thought_id "
            "WHERE d.action='share' AND d.reason_code='explicit_profile_topic_selected' "
            "AND t.status IN ('open','prepared') ORDER BY d.created_at,d.id LIMIT 16"
        ))
        created = 0
        expiry = utc_text(now + timedelta(days=1))
        for decision in decisions:
            memory = connection.execute(
                "SELECT id,type,predicate,object_json,explicit,sensitivity,status,revision,valid_from,expires_at,valid_to "
                "FROM memories WHERE id=? AND revision=?",
                (decision["source_memory_id"], decision["source_revision"]),
            ).fetchone()
            topic = explicit_profile_topic(memory, now=now)
            if topic is None:
                continue
            decision_id = decision["decision_id"]
            action_id = str(uuid5(NAMESPACE_URL, f"loverghost:profile-topic-action:{decision_id}"))
            outbox_id = str(uuid5(NAMESPACE_URL, f"loverghost:profile-topic-outbox:{decision_id}:{channel}"))
            if connection.execute("SELECT 1 FROM outbox WHERE id=?", (outbox_id,)).fetchone():
                continue
            decision_data = {
                "category": "cognitive_share",
                "time_segment": _time_segment(now, timezone_name),
                "goal_executed": False,
                "message_sent": False,
                "outcome": "queued_for_policy_review",
                "cognitive_decision_id": decision_id,
                "source_memory_id": decision["source_memory_id"],
                "source_memory_revision": decision["source_revision"],
            }
            connection.execute(
                "INSERT OR IGNORE INTO actions(id,kind,score,reason_code,evidence_json,"
                "decision_json,status,expires_at,created_at) VALUES (?, 'notify',?,?,?,?, 'pending',?,?)",
                (
                    action_id, 0.5, "explicit_profile_topic",
                    json.dumps([decision["source_memory_id"]]),
                    json.dumps(decision_data, ensure_ascii=False, separators=(",", ":")),
                    expiry, timestamp,
                ),
            )
            cursor = connection.execute(
                "INSERT OR IGNORE INTO outbox(id,action_id,channel,target_ref,payload_json,status,"
                "expires_at,created_at,updated_at) VALUES (?,?,?,?,?,'pending',?,?,?)",
                (
                    outbox_id, action_id, channel, "owner",
                    json.dumps({"category": "cognitive_share"},
                               ensure_ascii=False, separators=(",", ":")),
                    expiry, timestamp, timestamp,
                ),
            )
            if cursor.rowcount:
                created += 1
                connection.execute(
                    "INSERT OR IGNORE INTO proactive_message_drafts"
                    "(outbox_id,status,created_at,updated_at) VALUES (?,'queued',?,?)",
                    (outbox_id, timestamp, timestamp),
                )
                connection.execute(
                    "INSERT OR IGNORE INTO audit_log(id,actor,operation,object_type,object_id,"
                    "correlation_id,result,created_at) VALUES (?,?,?,?,?,?,?,?)",
                    (
                        str(uuid5(NAMESPACE_URL, f"loverghost:profile-topic-audit:{decision_id}")),
                        "scheduler", "proactive_topic.queued", "outbox", outbox_id,
                        decision_id, "success", timestamp,
                    ),
                )
        connection.commit()
        return created
    except Exception:
        connection.rollback()
        raise
