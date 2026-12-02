from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from app.growth.web_read import PublicReadError, read_public_url
from app.storage.deletion_journal import (
    append_record,
    journal_path_for_connection,
    make_record,
)


class SourceRequestConflict(RuntimeError):
    pass


class SourceNotFound(LookupError):
    pass


def _utc_text(now: datetime) -> str:
    return now.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _source_record(row: sqlite3.Row) -> dict[str, str | None]:
    return {
        "id": row["id"],
        "url": row["source_url"],
        "title": row["title"],
        "excerpt": row["excerpt"],
        "sha256": row["content_sha256"],
        "fetched_at": row["fetched_at"],
        "evidence_id": row["tool_run_id"],
        "published_date": row["published_date"],
    }


def read_and_record_source(
    connection: sqlite3.Connection,
    *,
    url: str,
    idempotency_key: str,
    now: datetime,
    timeout_seconds: int,
    max_response_bytes: int,
    max_redirects: int,
    max_reads_daily: int = 20,
    timezone_name: str = "Asia/Shanghai",
) -> dict[str, str]:
    if not idempotency_key or len(idempotency_key) > 128:
        raise ValueError("invalid idempotency key")
    key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).digest()
    request_hash = hashlib.sha256(url.encode("utf-8")).hexdigest()
    now_text = _utc_text(now)
    connection.execute("BEGIN IMMEDIATE")
    try:
        prior = connection.execute(
            "SELECT request_hash,tool_run_id,source_id,status,error_code FROM growth_requests "
            "WHERE idempotency_key_hash=?",
            (key_hash,),
        ).fetchone()
        if prior is not None:
            if prior["request_hash"] != request_hash:
                raise SourceRequestConflict("idempotency key reused with another source")
            if prior["status"] == "pending":
                created = connection.execute(
                    "SELECT created_at FROM growth_requests WHERE idempotency_key_hash=?", (key_hash,)
                ).fetchone()["created_at"]
                if datetime.fromisoformat(created) <= now - timedelta(seconds=timeout_seconds + 30):
                    connection.execute(
                        "UPDATE growth_requests SET status='unknown',error_code='read_outcome_unknown',updated_at=? "
                        "WHERE idempotency_key_hash=? AND status='pending'",
                        (now_text, key_hash),
                    )
                    connection.execute(
                        "UPDATE tool_runs SET status='unknown',error_code='read_outcome_unknown',finished_at=? "
                        "WHERE id=? AND status='running'",
                        (now_text, prior["tool_run_id"]),
                    )
                    connection.commit()
                    raise SourceRequestConflict("read outcome is unknown; refusing to repeat the network request")
                raise SourceRequestConflict("previous read outcome is unresolved; refusing to repeat it")
            if prior["status"] == "unknown":
                raise SourceRequestConflict("read outcome is unknown; refusing to repeat the network request")
            if prior["status"] == "failed":
                raise PublicReadError(prior["error_code"] or "previous_read_failed")
            row = connection.execute(
                "SELECT * FROM public_sources WHERE id=?", (prior["source_id"],)
            ).fetchone()
            if row is None:
                raise SourceRequestConflict("source was deleted; refusing to repeat the read")
            connection.commit()
            return _source_record(row)

        if max_reads_daily < 1:
            raise PublicReadError("daily_read_limit")
        local = now.astimezone(ZoneInfo(timezone_name))
        day_start = datetime.combine(local.date(), time.min, local.tzinfo).astimezone(timezone.utc).isoformat()
        day_end = (datetime.combine(local.date(), time.min, local.tzinfo) + timedelta(days=1)).astimezone(timezone.utc).isoformat()
        read_count = connection.execute(
            "SELECT COUNT(*) FROM tool_runs WHERE tool_name='public_https_read' AND started_at>=? AND started_at<?",
            (day_start, day_end),
        ).fetchone()[0]
        if read_count >= max_reads_daily:
            raise PublicReadError("daily_read_limit")

        tool_run_id = str(uuid4())
        connection.execute(
            "INSERT INTO tool_runs(id,tool_name,tool_version,args_hash,status,result_ref,evidence_json,"
            "started_at,finished_at) VALUES (?,'public_https_read','1',?,'running',NULL,'[]',?,NULL)",
            (tool_run_id, request_hash, now_text),
        )
        connection.execute(
            "INSERT INTO growth_requests(idempotency_key_hash,request_hash,tool_run_id,status,created_at,updated_at) "
            "VALUES (?,?,?,'pending',?,?)",
            (key_hash, request_hash, tool_run_id, now_text, now_text),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise

    try:
        result = read_public_url(
            url,
            timeout_seconds=timeout_seconds,
            max_response_bytes=max_response_bytes,
            max_redirects=max_redirects,
        )
    except PublicReadError as exc:
        denied = exc.code in {
            "invalid_url", "https_required", "invalid_host_or_port", "invalid_host",
            "non_public_host", "non_public_address", "credential_query_rejected",
            "invalid_query", "ipv6_literal_rejected", "redirect_limit", "invalid_reader_limits",
        }
        _finish_failed_read(connection, tool_run_id, key_hash, exc.code, "denied" if denied else "failed", now_text)
        raise
    except Exception:
        _finish_failed_read(connection, tool_run_id, key_hash, "internal_error", "failed", now_text)
        raise

    source_id = str(uuid4())
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "INSERT INTO public_sources(id,source_url,title,excerpt,content_sha256,tool_run_id,fetched_at,published_date) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (source_id, result.url, result.title, result.excerpt, result.content_sha256,
             tool_run_id, now_text, result.published_date),
        )
        evidence = [{"kind": "public_source", "id": source_id, "sha256": result.content_sha256}]
        connection.execute(
            "UPDATE tool_runs SET status='succeeded',result_ref=?,evidence_json=?,finished_at=? WHERE id=?",
            (f"public_source:{source_id}", _json(evidence), now_text, tool_run_id),
        )
        connection.execute(
            "UPDATE growth_requests SET source_id=?,status='done',updated_at=? WHERE idempotency_key_hash=?",
            (source_id, now_text, key_hash),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid4()), "admin", "public_source.read", "public_source", source_id, tool_run_id, "success", now_text),
        )
        row = connection.execute("SELECT * FROM public_sources WHERE id=?", (source_id,)).fetchone()
        connection.commit()
        return _source_record(row)
    except Exception:
        connection.rollback()
        raise


def _finish_failed_read(
    connection: sqlite3.Connection,
    tool_run_id: str,
    key_hash: bytes,
    error_code: str,
    status: str,
    now_text: str,
) -> None:
    connection.execute("BEGIN IMMEDIATE")
    try:
        connection.execute(
            "UPDATE tool_runs SET status=?,error_code=?,finished_at=? WHERE id=?",
            (status, error_code, now_text, tool_run_id),
        )
        connection.execute(
            "UPDATE growth_requests SET status='failed',error_code=?,updated_at=? WHERE idempotency_key_hash=?",
            (error_code, now_text, key_hash),
        )
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid4()), "admin", "public_source.read", "tool_run", tool_run_id, tool_run_id, status, now_text),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def list_public_sources(
    connection: sqlite3.Connection, limit: int = 30, query: str | None = None
) -> list[dict[str, str | None]]:
    if query:
        escaped = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        rows = connection.execute(
            "SELECT * FROM public_sources WHERE title LIKE ? ESCAPE '\\' OR excerpt LIKE ? ESCAPE '\\' "
            "ORDER BY fetched_at DESC,id DESC LIMIT ?",
            (f"%{escaped}%", f"%{escaped}%", limit),
        )
    else:
        rows = connection.execute(
            "SELECT * FROM public_sources ORDER BY fetched_at DESC,id DESC LIMIT ?", (limit,)
        )
    return [_source_record(row) for row in rows]


def delete_public_source(
    connection: sqlite3.Connection,
    *,
    source_id: str,
    now: datetime,
    journal_path: str | Path | None = None,
) -> None:
    now_text = _utc_text(now)
    effective_journal_path = journal_path or journal_path_for_connection(connection)
    connection.execute("BEGIN IMMEDIATE")
    try:
        row = connection.execute(
            "SELECT id,tool_run_id FROM public_sources WHERE id=?", (source_id,)
        ).fetchone()
        if row is None:
            raise SourceNotFound(source_id)
        affected_digests = [item[0] for item in connection.execute(
            "SELECT run_id FROM weekly_digest_run_sources WHERE source_id=?", (source_id,)
        ).fetchall()]
        if affected_digests:
            connection.execute(
                "UPDATE outbox SET status='cancelled',updated_at=? WHERE status='pending' "
                "AND id IN (SELECT outbox_id FROM weekly_digest_runs WHERE id IN "
                "(SELECT run_id FROM weekly_digest_run_sources WHERE source_id=?))",
                (now_text, source_id),
            )
            connection.execute(
                "UPDATE actions SET status='cancelled' WHERE id IN "
                "(SELECT action_id FROM outbox WHERE status='cancelled' AND id IN "
                "(SELECT outbox_id FROM weekly_digest_runs WHERE id IN "
                "(SELECT run_id FROM weekly_digest_run_sources WHERE source_id=?)))",
                (source_id,),
            )
            connection.execute(
                "UPDATE weekly_digest_runs SET status='invalidated',report_json=NULL,"
                "error_code='source_deleted',updated_at=? WHERE id IN "
                "(SELECT run_id FROM weekly_digest_run_sources WHERE source_id=?)",
                (now_text, source_id),
            )
        connection.execute("DELETE FROM public_sources WHERE id=?", (source_id,))
        connection.execute(
            "UPDATE tool_runs SET status='redacted',result_ref=NULL,evidence_json='[]',error_code='source_deleted' "
            "WHERE id=?",
            (row["tool_run_id"],),
        )
        dependent_tasks = connection.execute(
            "SELECT DISTINCT task.id,task.evidence_json FROM learning_tasks AS task "
            "JOIN learning_task_attempts AS attempt ON attempt.task_id=task.id "
            "WHERE attempt.tool_run_id=? AND attempt.outcome='succeeded' AND task.status='completed'",
            (row["tool_run_id"],),
        ).fetchall()
        for task in dependent_tasks:
            try:
                evidence = json.loads(task["evidence_json"])
            except (TypeError, json.JSONDecodeError):
                evidence = []
            if not isinstance(evidence, list):
                evidence = []
            retained = [
                item for item in evidence
                if not (isinstance(item, dict) and item.get("id") == row["tool_run_id"])
            ]
            connection.execute(
                "UPDATE learning_tasks SET status='paused',paused_reason='source_evidence_deleted',"
                "evidence_json=?,updated_at=? WHERE id=? AND status='completed'",
                (_json(retained), now_text, task["id"]),
            )
            connection.execute(
                "DELETE FROM experiences WHERE json_extract(features_json,'$.learning_task_id')=? "
                "AND json_extract(outcome_json,'$.tool_run_id')=?",
                (task["id"], row["tool_run_id"]),
            )
            connection.execute(
                "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    str(uuid4()), "system", "learning.evidence_invalidated", "learning_task",
                    task["id"], row["tool_run_id"], "paused_source_deleted", now_text,
                ),
            )
        affected_experiences = connection.execute(
            "SELECT 1 FROM experiences WHERE json_extract(outcome_json,'$.tool_run_id')=? LIMIT 1",
            (row["tool_run_id"],),
        ).fetchone()
        connection.execute(
            "DELETE FROM experiences WHERE json_extract(outcome_json,'$.tool_run_id')=?",
            (row["tool_run_id"],),
        )
        if dependent_tasks or affected_experiences:
            from app.growth.consolidation import invalidate_consolidations

            invalidate_consolidations(connection, tool_run_id=row["tool_run_id"])
        connection.execute(
            "INSERT INTO audit_log(id,actor,operation,object_type,object_id,correlation_id,result,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (str(uuid4()), "admin", "public_source.deleted", "public_source", source_id, str(uuid4()), "success", now_text),
        )
        if effective_journal_path is not None:
            deletion_id = str(uuid4())
            connection.execute(
                "INSERT INTO deletion_log(id,scope_hash,object_refs_json,created_at) VALUES (?,?,?,?)",
                (
                    deletion_id,
                    hashlib.sha256(source_id.encode("utf-8")).hexdigest(),
                    _json({"source_ids": [source_id], "tool_run_ids": [row["tool_run_id"]]}),
                    now_text,
                ),
            )
            append_record(
                effective_journal_path,
                make_record(
                    deletion_id=deletion_id,
                    created_at=now_text,
                    source_ids=[source_id],
                    tool_run_ids=[row["tool_run_id"]],
                ),
            )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
