from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any


class GrowthConflict(RuntimeError):
    pass


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def replay_request(
    connection: sqlite3.Connection,
    *,
    operation: str,
    idempotency_key: str,
    payload: Any,
) -> dict[str, Any] | None:
    if not idempotency_key or len(idempotency_key) > 128:
        raise ValueError("invalid idempotency key")
    key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).digest()
    request_hash = hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()
    row = connection.execute(
        "SELECT operation,request_hash,result_json FROM growth_mutation_requests "
        "WHERE idempotency_key_hash=?",
        (key_hash,),
    ).fetchone()
    if row is None:
        return None
    if row["operation"] != operation or row["request_hash"] != request_hash:
        raise GrowthConflict("idempotency key reused with different request")
    return json.loads(row["result_json"])


def save_request(
    connection: sqlite3.Connection,
    *,
    operation: str,
    idempotency_key: str,
    payload: Any,
    result: dict[str, Any],
    now_text: str,
) -> None:
    key_hash = hashlib.sha256(idempotency_key.encode("utf-8")).digest()
    request_hash = hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()
    connection.execute(
        "INSERT INTO growth_mutation_requests(idempotency_key_hash,operation,request_hash,result_json,created_at) "
        "VALUES (?,?,?,?,?)",
        (key_hash, operation, request_hash, canonical(result), now_text),
    )
