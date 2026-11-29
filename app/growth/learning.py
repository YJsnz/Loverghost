from __future__ import annotations

import json
import sqlite3
from datetime import datetime, time, timedelta, timezone
from typing import Any, Callable
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.growth.idempotency import GrowthConflict, replay_request, save_request


class LearningTaskNotFound(LookupError):
    pass


def _utc_text(now: datetime) -> str:
    return now.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _row_record(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in (
        "id", "goal", "status", "attempts", "goal_value", "knowledge_gap",
        "loss_previous", "loss_recent", "estimated_cost_micro", "selected_score",
        "paused_reason", "created_at", "started_at",
    )}


def _load_task(connection: sqlite3.Connection, task_id: str) -> sqlite3.Row:
    row = connection.execute(
        "SELECT id,goal,status,attempts,goal_value,knowledge_gap,loss_previous,loss_recent,"
        "estimated_cost_micro,selected_score,paused_reason,created_at,started_at "
        "FROM learning_tasks WHERE id=?",
        (task_id,),
    ).fetchone()
    if row is None:
        raise LearningTaskNotFound(task_id)
    return row


def create_learning_task(
    connection: sqlite3.Connection,
    *,
    goal: str,
    goal_value: float,
    knowledge_gap: float,
    loss_previous: float,
    loss_recent: float,
    estimated_cost_micro: int,
    idempotency_key: str,
    now: datetime,
) -> dict[str, Any]:
    payload = {
        "goal": goal.strip(),
        "goal_value": goal_value,
        "knowledge_gap": knowledge_gap,
        "loss_previous": loss_previous,
        "loss_recent": loss_recent,
        "estimated_cost_micro": estimated_cost_micro,
    }
    if not payload["goal"]:
        raise ValueError("learning task goal is empty")
    now_text = _utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        replay = replay_request(
            connection, operation="learning.create", idempotency_key=idempotency_key, payload=payload
        )
        if replay is not None:
            connection.commit()
            return replay
        task_id = str(uuid4())
        connection.execute(
            "INSERT INTO learning_tasks(id,goal,status,attempts,evidence_json,created_at,updated_at,"
            "goal_value,knowledge_gap,loss_previous,loss_recent,estimated_cost_micro,paused_reason,selected_score,started_at) "
            "VALUES (?,?,'proposed',0,'[]',?,?,?,?,?,?,?,NULL,NULL,NULL)",
            (
                task_id, payload["goal"], now_text, now_text, goal_value, knowledge_gap,
                loss_previous, loss_recent, estimated_cost_micro,
            ),
        )
        result = _row_record(_load_task(connection, task_id))
        save_request(
            connection, operation="learning.create", idempotency_key=idempotency_key,
            payload=payload, result=result, now_text=now_text,
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid4()), "admin", "learning_task.created", "learning_task", task_id, str(uuid4()), "proposed", now_text),
        )
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


def list_learning_tasks(connection: sqlite3.Connection, limit: int = 50) -> list[dict[str, Any]]:
    rows = connection.execute(
        "SELECT id,goal,status,attempts,goal_value,knowledge_gap,loss_previous,loss_recent,"
        "estimated_cost_micro,selected_score,paused_reason,created_at,started_at "
        "FROM learning_tasks ORDER BY created_at DESC,id DESC LIMIT ?",
        (limit,),
    )
    return [_row_record(row) for row in rows]


def _task_score(row: sqlite3.Row, daily_budget_micro: int) -> float:
    learning_progress = max(0.0, row["loss_previous"] - row["loss_recent"])
    cost_ratio = min(1.0, row["estimated_cost_micro"] / max(daily_budget_micro, 1))
    return 0.4 * learning_progress + 0.3 * row["goal_value"] + 0.2 * row["knowledge_gap"] - 0.1 * cost_ratio


def _today_range(now: datetime, timezone_name: str) -> tuple[str, str]:
    zone = ZoneInfo(timezone_name)
    local = now.astimezone(zone)
    start = datetime.combine(local.date(), time.min, zone)
    end = start + timedelta(days=1)
    return start.astimezone(timezone.utc).isoformat(), end.astimezone(timezone.utc).isoformat()


def select_learning_task(
    connection: sqlite3.Connection,
    *,
    now: datetime,
    timezone_name: str,
    max_tasks_daily: int,
    daily_budget_micro: int,
) -> tuple[dict[str, Any] | None, int]:
    start, end = _today_range(now, timezone_name)
    started = connection.execute(
        "SELECT COUNT(*) FROM learning_tasks WHERE started_at>=? AND started_at<?",
        (start, end),
    ).fetchone()[0]
    period = now.astimezone(ZoneInfo(timezone_name)).date().isoformat()
    budget = connection.execute(
        "SELECT limit_micro,used_micro,reserved_micro,uncertain_micro FROM budget_periods "
        "WHERE period_type='day' AND period_key=?",
        (period,),
    ).fetchone()
    available = daily_budget_micro if budget is None else max(
        0, budget["limit_micro"] - budget["used_micro"] - budget["reserved_micro"] - budget["uncertain_micro"]
    )
    if started >= max_tasks_daily:
        return None, available
    rows = list(connection.execute(
        "SELECT id,goal,status,attempts,goal_value,knowledge_gap,loss_previous,loss_recent,"
        "estimated_cost_micro,selected_score,paused_reason,created_at,started_at "
        "FROM learning_tasks WHERE status='proposed' ORDER BY created_at,id"
    ))
    eligible = [row for row in rows if row["estimated_cost_micro"] <= available]
    if not eligible:
        return None, available
    chosen = max(eligible, key=lambda row: (_task_score(row, daily_budget_micro), row["created_at"], row["id"]))
    result = _row_record(chosen)
    result["selected_score"] = _task_score(chosen, daily_budget_micro)
    return result, available


def start_learning_task(
    connection: sqlite3.Connection,
    *,
    task_id: str,
    idempotency_key: str,
    enabled: bool,
    now: datetime,
    timezone_name: str,
    max_tasks_daily: int,
    daily_budget_micro: int,
    authorization_check: Callable[[sqlite3.Connection], bool] | None = None,
) -> dict[str, Any]:
    if not enabled:
        raise ValueError("learning is disabled")
    payload = {"task_id": task_id, "action": "start"}
    now_text = _utc_text(now)
    start, end = _today_range(now, timezone_name)
    connection.execute("BEGIN IMMEDIATE")
    try:
        replay = replay_request(
            connection, operation="learning.start", idempotency_key=idempotency_key, payload=payload
        )
        if replay is not None:
            connection.commit()
            return replay
        if authorization_check is not None and not authorization_check(connection):
            raise GrowthConflict("learning task authorization changed")
        task = _load_task(connection, task_id)
        if task["status"] != "proposed":
            raise GrowthConflict("only proposed learning tasks can be started")
        started = connection.execute(
            "SELECT COUNT(*) FROM learning_tasks WHERE started_at>=? AND started_at<?",
            (start, end),
        ).fetchone()[0]
        if started >= max_tasks_daily:
            raise GrowthConflict("daily learning task limit reached")
        period = now.astimezone(ZoneInfo(timezone_name)).date().isoformat()
        budget = connection.execute(
            "SELECT limit_micro,used_micro,reserved_micro,uncertain_micro FROM budget_periods "
            "WHERE period_type='day' AND period_key=?",
            (period,),
        ).fetchone()
        available = daily_budget_micro if budget is None else max(
            0, budget["limit_micro"] - budget["used_micro"] - budget["reserved_micro"] - budget["uncertain_micro"]
        )
        if task["estimated_cost_micro"] > available:
            raise GrowthConflict("learning task exceeds available daily budget")
        score = _task_score(task, daily_budget_micro)
        connection.execute(
            "UPDATE learning_tasks SET status='active',started_at=?,selected_score=?,updated_at=? WHERE id=?",
            (now_text, score, now_text, task_id),
        )
        result = _row_record(_load_task(connection, task_id))
        save_request(
            connection, operation="learning.start", idempotency_key=idempotency_key,
            payload=payload, result=result, now_text=now_text,
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid4()), "admin", "learning_task.started", "learning_task", task_id, str(uuid4()), "active", now_text),
        )
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


def transition_learning_task(
    connection: sqlite3.Connection,
    *,
    task_id: str,
    action: str,
    idempotency_key: str,
    enabled: bool,
    max_attempts: int,
    now: datetime,
) -> dict[str, Any]:
    if action not in {"pause", "resume"}:
        raise ValueError("invalid learning task transition")
    if action == "resume" and not enabled:
        raise ValueError("learning is disabled")
    payload = {"task_id": task_id, "action": action}
    operation = f"learning.{action}"
    now_text = _utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        replay = replay_request(
            connection, operation=operation, idempotency_key=idempotency_key, payload=payload
        )
        if replay is not None:
            connection.commit()
            return replay
        task = _load_task(connection, task_id)
        if action == "pause" and task["status"] in {"proposed", "active"}:
            status, paused_reason = "paused", "user_paused"
        elif (
            action == "resume"
            and task["status"] == "paused"
            and task["paused_reason"] == "user_paused"
            and (task["started_at"] is None or task["attempts"] < max_attempts)
        ):
            status = "active" if task["started_at"] is not None else "proposed"
            paused_reason = None
        else:
            raise GrowthConflict("learning task cannot make this transition")
        connection.execute(
            "UPDATE learning_tasks SET status=?,paused_reason=?,updated_at=? WHERE id=?",
            (status, paused_reason, now_text, task_id),
        )
        result = _row_record(_load_task(connection, task_id))
        save_request(
            connection,
            operation=operation,
            idempotency_key=idempotency_key,
            payload=payload,
            result=result,
            now_text=now_text,
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                str(uuid4()), "admin", f"learning_task.{action}", "learning_task", task_id,
                str(uuid4()), status, now_text,
            ),
        )
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise


def record_learning_attempt(
    connection: sqlite3.Connection,
    *,
    task_id: str,
    tool_run_id: str,
    idempotency_key: str,
    max_attempts: int,
    now: datetime,
) -> dict[str, Any]:
    payload = {"task_id": task_id, "tool_run_id": tool_run_id}
    now_text = _utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        replay = replay_request(
            connection, operation="learning.attempt", idempotency_key=idempotency_key, payload=payload
        )
        if replay is not None:
            connection.commit()
            return replay
        task = _load_task(connection, task_id)
        if task["status"] != "active":
            raise GrowthConflict("learning task is not active")
        if task["attempts"] >= max_attempts:
            raise GrowthConflict("learning task attempt limit reached")
        tool_run = connection.execute(
            "SELECT id,status,result_ref,evidence_json FROM tool_runs WHERE id=?", (tool_run_id,)
        ).fetchone()
        if tool_run is None or tool_run["status"] not in {"succeeded", "failed"}:
            raise GrowthConflict("attempt must cite a completed tool run")
        attempt_no = task["attempts"] + 1
        outcome = tool_run["status"]
        if outcome == "succeeded":
            result_ref = tool_run["result_ref"]
            try:
                run_evidence = json.loads(tool_run["evidence_json"])
            except (TypeError, json.JSONDecodeError):
                run_evidence = None
            has_evidence = isinstance(run_evidence, list) and any(
                isinstance(item, dict)
                and isinstance(item.get("kind"), str)
                and bool(item["kind"].strip())
                and isinstance(item.get("id"), str)
                and bool(item["id"].strip())
                for item in run_evidence
            )
            if not isinstance(result_ref, str) or not result_ref.strip() or not has_evidence:
                raise GrowthConflict("successful learning attempt requires a result reference and evidence")
        connection.execute(
            "INSERT INTO learning_task_attempts(id,task_id,attempt_no,tool_run_id,outcome,created_at) "
            "VALUES (?,?,?,?,?,?)",
            (str(uuid4()), task_id, attempt_no, tool_run_id, outcome, now_text),
        )
        evidence = json.loads(connection.execute(
            "SELECT evidence_json FROM learning_tasks WHERE id=?", (task_id,)
        ).fetchone()[0])
        evidence.append({"kind": "tool_run", "id": tool_run_id, "outcome": outcome})
        if outcome == "succeeded":
            status, paused_reason = "completed", None
        elif attempt_no >= max_attempts:
            status, paused_reason = "paused", "three_failed_attempts"
        else:
            status, paused_reason = "active", None
        connection.execute(
            "UPDATE learning_tasks SET attempts=?,status=?,paused_reason=?,evidence_json=?,updated_at=? WHERE id=?",
            (attempt_no, status, paused_reason, json.dumps(evidence, ensure_ascii=False), now_text, task_id),
        )
        connection.execute(
            "INSERT INTO experiences(id,features_json,outcome_json,training_allowed,created_at) VALUES (?,?,?,0,?)",
            (
                str(uuid4()), json.dumps({"learning_task_id": task_id}),
                json.dumps({"tool_run_id": tool_run_id, "outcome": outcome}), now_text,
            ),
        )
        result = _row_record(_load_task(connection, task_id))
        save_request(
            connection, operation="learning.attempt", idempotency_key=idempotency_key,
            payload=payload, result=result, now_text=now_text,
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid4()), "admin", "learning_attempt.recorded", "learning_task", task_id, tool_run_id, outcome, now_text),
        )
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise
