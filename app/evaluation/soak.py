from __future__ import annotations

import asyncio
import math
import platform
import sys
import time
from pathlib import Path
from typing import Any

from app.chat.store import enqueue_message, get_event_status
from app.chat.worker import ChatWorker
from app.clock import SystemClock
from app.storage.db import migrate, open_database


_TARGET_SECONDS = 72 * 60 * 60
_TARGET_MEMORY_BYTES = 2 * 1024**3


def _process_rss() -> tuple[int | None, str]:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(ProcessMemoryCounters),
            wintypes.DWORD,
        ]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        if psapi.GetProcessMemoryInfo(
            kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
        ):
            return int(counters.WorkingSetSize), "working_set"
        return None, "unavailable"

    status_path = Path("/proc/self/status")
    if status_path.is_file():
        for line in status_path.read_text(encoding="ascii").splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) * 1024, "rss"

    try:
        import resource

        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return int(value if sys.platform == "darwin" else value * 1024), "peak_rss"
    except (ImportError, OSError, ValueError):
        return None, "unavailable"


def _memory_limit() -> tuple[int | None, str | None]:
    if platform.system() != "Linux":
        return None, None
    return _cgroup_memory_limit(
        cgroup_root=Path("/sys/fs/cgroup"),
        cgroup_membership=Path("/proc/self/cgroup"),
    ) or _proc_memory_limit()


def _cgroup_memory_limit(
    *, cgroup_root: Path, cgroup_membership: Path
) -> tuple[int, str] | None:
    paths: list[Path] = []
    try:
        membership = cgroup_membership.read_text(encoding="ascii")
    except OSError:
        membership = ""
    for line in membership.splitlines():
        parts = line.split(":", 2)
        if len(parts) != 3:
            continue
        _, controllers, relative_path = parts
        relative = Path(relative_path.lstrip("/"))
        if ".." in relative.parts:
            continue
        if not controllers:
            paths.append(cgroup_root / relative / "memory.max")
        elif "memory" in controllers.split(","):
            paths.append(cgroup_root / "memory" / relative / "memory.limit_in_bytes")

    paths.extend(
        (
            cgroup_root / "memory.max",
            cgroup_root / "memory" / "memory.limit_in_bytes",
        )
    )
    for path in dict.fromkeys(paths):
        try:
            value = path.read_text(encoding="ascii").strip()
        except OSError:
            continue
        if value == "max":
            continue
        try:
            limit = int(value)
        except ValueError:
            continue
        if 0 < limit < 1 << 60:
            return limit, str(path)

    return None


def _proc_memory_limit() -> tuple[int | None, str | None]:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemTotal:"):
                return int(line.split()[1]) * 1024, "/proc/meminfo"
    except (OSError, ValueError, IndexError):
        pass
    return None, None


async def run_mock_soak(
    database_path: str | Path,
    *,
    duration_seconds: float,
    interval_seconds: float = 60,
) -> dict[str, Any]:
    """Run synthetic Mock traffic against one isolated database and collect local metrics."""
    if not math.isfinite(duration_seconds) or duration_seconds <= 0:
        raise ValueError("duration_seconds must be finite and positive")
    if not math.isfinite(interval_seconds) or interval_seconds <= 0:
        raise ValueError("interval_seconds must be finite and positive")

    database = Path(database_path)
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = open_database(database)
    try:
        migrate(connection)
        existing_data = sum(
            connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("events", "messages", "memories", "world_events")
        )
        if existing_data:
            raise ValueError("Mock soak requires an empty isolated database")
    finally:
        connection.close()

    clock = SystemClock()
    worker = ChatWorker(database, clock)
    started = time.monotonic()
    deadline = started + duration_seconds
    next_tick = started
    sequence = 0
    errors: list[dict[str, Any]] = []
    duplicate_count = 0
    latencies_ms: list[float] = []
    rss_peak: int | None = None
    rss_kind = "unavailable"
    idempotency_replays = 0

    while time.monotonic() < deadline:
        key = f"mock-soak-{sequence:08d}"
        message = f"合成稳定性检查第 {sequence + 1} 项"
        now = clock.now()
        try:
            connection = open_database(database)
            try:
                first = enqueue_message(
                    connection,
                    conversation_id="primary",
                    text=message,
                    idempotency_key=key,
                    now=now,
                )
                replay = enqueue_message(
                    connection,
                    conversation_id="primary",
                    text=message,
                    idempotency_key=key,
                    now=now,
                )
            finally:
                connection.close()
            if first.event_id != replay.event_id or not first.created or replay.created:
                duplicate_count += 1
            else:
                idempotency_replays += 1

            before_call = time.monotonic()
            worked = await worker.run_once()
            latencies_ms.append((time.monotonic() - before_call) * 1000)
            connection = open_database(database)
            try:
                status = get_event_status(connection, first.event_id)
                counts = connection.execute(
                    "SELECT role,COUNT(*) AS count FROM messages WHERE event_id=? "
                    "GROUP BY role",
                    (first.event_id,),
                ).fetchall()
                by_role = {row["role"]: row["count"] for row in counts}
            finally:
                connection.close()
            if not worked or status is None or status["status"] != "done":
                errors.append({"sequence": sequence, "category": "event_not_completed"})
            if by_role.get("user", 0) != 1 or by_role.get("assistant", 0) != 1:
                duplicate_count += 1
            if await worker.run_once():
                duplicate_count += 1
        except Exception as exc:
            errors.append({"sequence": sequence, "category": type(exc).__name__})

        rss_value, rss_kind = _process_rss()
        if rss_value is not None:
            rss_peak = rss_value if rss_peak is None else max(rss_peak, rss_value)
        sequence += 1
        next_tick += interval_seconds
        remaining = min(deadline, next_tick) - time.monotonic()
        if remaining > 0:
            await asyncio.sleep(remaining)

    elapsed = time.monotonic() - started
    ordered_latencies = sorted(latencies_ms)
    p95_index = max(0, math.ceil(0.95 * len(ordered_latencies)) - 1) if ordered_latencies else 0
    memory_limit, memory_limit_source = _memory_limit()
    target_duration_met = elapsed >= _TARGET_SECONDS
    target_environment_met = (
        platform.system() == "Linux"
        and memory_limit is not None
        and memory_limit <= _TARGET_MEMORY_BYTES
    )
    if errors or duplicate_count:
        acceptance_status = "FAIL"
    elif target_duration_met and target_environment_met:
        acceptance_status = "PASS"
    else:
        acceptance_status = "BLOCKED_EXTERNAL"

    return {
        "acceptance_id": "T18",
        "status": acceptance_status,
        "synthetic_only": True,
        "provider": "mock",
        "duration_seconds": round(elapsed, 3),
        "requested_duration_seconds": duration_seconds,
        "target_duration_seconds": _TARGET_SECONDS,
        "messages_completed": sequence - len(errors),
        "idempotency_replays": idempotency_replays,
        "duplicate_count": duplicate_count,
        "error_count": len(errors),
        "errors": errors,
        "latency_p95_ms": round(ordered_latencies[p95_index], 3) if ordered_latencies else None,
        "rss_peak_bytes": rss_peak,
        "rss_measurement": rss_kind,
        "environment": {
            "platform": platform.platform(),
            "memory_limit_bytes": memory_limit,
            "memory_limit_source": memory_limit_source,
            "target_memory_bytes": _TARGET_MEMORY_BYTES,
            "target_environment_met": target_environment_met,
            "target_duration_met": target_duration_met,
        },
        "external_calls": 0,
    }
