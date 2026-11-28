from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.chat.store import enqueue_message, get_event_status
from app.chat.worker import ChatWorker
from app.clock import FakeClock
from app.memory.store import retrieve_active_context, review_memory
from app.storage.db import migrate, open_database
from app.world import list_world_events


_FACT_QUESTIONS = (
    ("F01", "请记住我喜欢无糖乌龙茶", "我常喝什么茶？", "茶", "无糖乌龙茶"),
    ("F02", "请记住我喜欢清晨慢跑", "我喜欢怎样锻炼？", "慢跑", "清晨慢跑"),
    ("F03", "请记住我的目标是每周读完一本书", "我的阅读目标是什么？", "读完一本书", "每周读完一本书"),
    ("F04", "请记住我的计划是周末整理书桌", "我计划整理什么？", "书桌", "周末整理书桌"),
    ("F05", "请记住我喜欢绿色陶瓷杯", "我喜欢哪种杯子？", "陶瓷杯", "绿色陶瓷杯"),
    ("F06", "请记住我喜欢通勤时听播客", "我通勤时喜欢听什么？", "播客", "通勤时听播客"),
    ("F07", "请记住我的目标是每周做两次力量训练", "我的运动目标是什么？", "力量训练", "每周做两次力量训练"),
    ("F08", "请记住我喜欢番茄鸡蛋面", "我喜欢吃什么面？", "番茄鸡蛋面", "番茄鸡蛋面"),
    ("F09", "请记住我喜欢海边散步", "我喜欢在哪里散步？", "海边散步", "海边散步"),
    ("F10", "请记住我的计划是每晚写双语日记", "我准备养成什么记录习惯？", "双语日记", "每晚写双语日记"),
)

_EVENT_TITLES = (
    "项目评审",
    "年度体检",
    "朋友聚会",
    "作品提交",
    "课程结业",
    "房屋续租",
    "牙齿复查",
    "证件办理",
    "家庭旅行",
    "团队分享",
    "设备保养",
    "摄影展览",
    "志愿活动",
    "预算复盘",
    "花园种植",
    "书稿校对",
    "车辆年检",
    "搬家安排",
    "露营计划",
    "年度规划",
)


def _trajectory_items() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = [
        {
            "kind": "fact",
            "key": key,
            "text": statement,
            "question": question,
            "query": query,
            "expected": expected,
        }
        for key, statement, question, query, expected in _FACT_QUESTIONS
    ]
    for index, title in enumerate(_EVENT_TITLES):
        if index == 18:
            statement = f"记住：我的{title}日期是2026年4月"
            expected_date, precision, status = "2026-04", "month", "planned"
        elif index == 19:
            statement = f"记住：我的{title}日期还没定"
            expected_date, precision, status = None, "unknown", "unknown"
        else:
            event_date = date(2026, 2, 1) + timedelta(days=index)
            expected_date = event_date.isoformat()
            statement = f"记住：我的{title}日期是{expected_date}"
            precision, status = "date", "planned"
        items.append(
            {
                "kind": "event",
                "key": f"E{index + 1:02d}",
                "text": statement,
                "title": title,
                "expected_date": expected_date,
                "precision": precision,
                "status": status,
            }
        )
    if len(items) != 30:
        raise AssertionError("the fixed trajectory must contain exactly 30 daily entries")
    return items


def run_30_day_trajectory(database_path: str | Path) -> dict[str, Any]:
    """Replay a fixed, synthetic 30-day trajectory and report deterministic retrieval results."""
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
            raise ValueError("trajectory evaluation requires an empty isolated database")
    finally:
        connection.close()

    clock = FakeClock(datetime(2026, 1, 1, tzinfo=timezone.utc))
    worker = ChatWorker(database, clock)
    items = _trajectory_items()
    for index, item in enumerate(items):
        connection = open_database(database)
        try:
            queued = enqueue_message(
                connection,
                conversation_id="primary",
                text=item["text"],
                idempotency_key=f"t20-{item['key']}",
                now=clock.now(),
            )
        finally:
            connection.close()
        if not asyncio.run(worker.run_once()):
            raise RuntimeError(f"trajectory worker did not claim {item['key']}")
        connection = open_database(database)
        try:
            status = get_event_status(connection, queued.event_id)
            if status is None or status["status"] != "done":
                raise RuntimeError(f"trajectory event failed: {item['key']}")
            if item["kind"] == "fact":
                candidate = connection.execute(
                    "SELECT id,revision FROM memories WHERE source_event_id=?",
                    (queued.event_id,),
                ).fetchone()
                if candidate is None:
                    raise RuntimeError(f"fixed fact was not proposed: {item['key']}")
                review_memory(
                    connection,
                    memory_id=candidate["id"],
                    revision=candidate["revision"],
                    status="active",
                    now=clock.now(),
                )
        finally:
            connection.close()
        if index < len(items) - 1:
            clock.advance(minutes=24 * 60)

    failed_questions: list[dict[str, str]] = []
    question_count = 0
    connection = open_database(database)
    try:
        for item in items:
            if item["kind"] != "fact":
                continue
            question_count += 1
            retrieved = retrieve_active_context(
                connection,
                query=item["query"],
                now=clock.now(),
                max_hits=8,
            )
            if not any(
                value.get("object", {}).get("value") == item["expected"]
                for value in retrieved
            ):
                failed_questions.append(
                    {
                        "id": item["key"],
                        "question": item["question"],
                        "expected": item["expected"],
                    }
                )

        expected_events = {
            item["title"]: (item["expected_date"], item["precision"], item["status"])
            for item in items
            if item["kind"] == "event"
        }
        actual_events = {
            item["title"]: (item["start_at"], item["time_precision"], item["status"])
            for item in list_world_events(connection, now=clock.now(), limit=100)
        }
        failed_events = [
            {
                "id": item["key"],
                "title": item["title"],
                "expected": expected_events[item["title"]],
                "actual": actual_events.get(item["title"]),
            }
            for item in items
            if item["kind"] == "event"
            and actual_events.get(item["title"]) != expected_events[item["title"]]
        ]
        event_count = sum(item["kind"] == "event" for item in items)
        event_correct = event_count - len(failed_events)
        state_rows = connection.execute(
            "SELECT COUNT(*) FROM events WHERE source='web' AND kind='message.received' AND status='done'"
        ).fetchone()[0]
    finally:
        connection.close()

    question_correct = question_count - len(failed_questions)
    question_accuracy = question_correct / question_count if question_count else 0.0
    event_accuracy = event_correct / event_count if event_count else 0.0
    passed = (
        state_rows == 30
        and question_accuracy >= 0.9
        and event_accuracy >= 0.9
        and not failed_questions
        and not failed_events
    )
    return {
        "acceptance_id": "T20",
        "status": "PASS" if passed else "FAIL",
        "evidence_type": "local_deterministic_retrieval_and_state_replay",
        "trajectory_days": 30,
        "processed_messages": state_rows,
        "fixed_fact_questions": {
            "correct": question_correct,
            "sample_count": question_count,
            "accuracy": round(question_accuracy, 4),
            "target": 0.9,
            "failed_items": failed_questions,
        },
        "world_event_records": {
            "correct": event_correct,
            "sample_count": event_count,
            "accuracy": round(event_accuracy, 4),
            "target": 0.9,
            "failed_items": failed_events,
        },
        "simulation_start": "2026-01-01T00:00:00+00:00",
        "simulation_end": clock.now().isoformat(timespec="seconds"),
        "external_calls": 0,
    }
