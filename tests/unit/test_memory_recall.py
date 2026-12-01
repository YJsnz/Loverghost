from __future__ import annotations

from datetime import datetime, timezone

from app.memory.store import _insert_memory, retrieve_active_context
from app.settings import PersonaConfig
from app.state.self_model import self_system_instruction
from app.storage.db import migrate, open_database


NOW = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)


def _add_memory(
    connection,
    *,
    memory_id: str,
    memory_type: str,
    status: str = "active",
    importance: float = 0.7,
    expires_at: str | None = None,
) -> None:
    _insert_memory(
        connection,
        memory_id=memory_id,
        memory_type=memory_type,
        subject="user",
        predicate=memory_id,
        object_value={
            "text": "synthetic historical profile context",
            "verification": "historical_context_not_independently_verified",
        },
        source_event_id=None,
        explicit=False,
        confidence=0.8,
        importance=importance,
        status=status,
        now=NOW,
        expires_at=expires_at,
    )


def _database(path):
    connection = open_database(path)
    migrate(connection)
    return connection


def test_memory_recall_question_returns_active_profile_not_unrelated_or_unreviewed_records(tmp_path) -> None:
    connection = _database(tmp_path / "lifeagent.db")
    _add_memory(connection, memory_id="profile-fact", memory_type="profile", importance=0.9)
    _add_memory(connection, memory_id="profile-fact-2", memory_type="profile", importance=0.85)
    _add_memory(connection, memory_id="relationship-fact", memory_type="relationship", importance=0.8)
    _add_memory(connection, memory_id="profile-fact-3", memory_type="profile", importance=0.75)
    _add_memory(connection, memory_id="profile-fact-4", memory_type="profile", importance=0.7)
    _add_memory(connection, memory_id="episodic-fact", memory_type="episodic", importance=1.0)
    _add_memory(
        connection,
        memory_id="proposed-profile",
        memory_type="profile",
        status="proposed",
        importance=1.0,
    )
    _add_memory(
        connection,
        memory_id="expired-profile",
        memory_type="profile",
        importance=1.0,
        expires_at="2026-11-01T00:00:00+00:00",
    )

    result = retrieve_active_context(connection, query="你记得我吗", now=NOW)
    assert len(result) == 4
    assert [item["evidence_id"] for item in result] == [
        "profile-fact",
        "profile-fact-2",
        "relationship-fact",
        "profile-fact-3",
    ]
    assert not {"episodic-fact", "proposed-profile", "expired-profile"} & {
        item["evidence_id"] for item in result
    }
    assert retrieve_active_context(
        connection,
        query="你不能获取我给你的记忆吗",
        now=NOW,
    ) == result
    connection.close()


def test_unrelated_query_does_not_expand_to_personal_profile_context(tmp_path) -> None:
    connection = _database(tmp_path / "lifeagent.db")
    _add_memory(connection, memory_id="profile-fact", memory_type="profile")
    assert retrieve_active_context(connection, query="今天天气怎么样", now=NOW) == []
    connection.close()


def test_profile_recall_filters_types_before_limiting_large_memory_tables(tmp_path) -> None:
    connection = _database(tmp_path / "lifeagent.db")
    _add_memory(
        connection,
        memory_id="low-priority-profile",
        memory_type="profile",
        importance=0.1,
    )
    for index in range(105):
        _add_memory(
            connection,
            memory_id=f"episodic-{index:03d}",
            memory_type="episodic",
            importance=1.0,
        )

    result = retrieve_active_context(connection, query="你记得我吗", now=NOW)
    assert [item["evidence_id"] for item in result] == ["low-priority-profile"]
    connection.close()


def test_full_context_recall_searches_every_available_memory_type_and_marks_proposals(tmp_path) -> None:
    connection = _database(tmp_path / "lifeagent.db")
    _add_memory(connection, memory_id="profile-fact", memory_type="profile")
    _add_memory(connection, memory_id="episodic-fact", memory_type="episodic", importance=1.0)
    _add_memory(
        connection,
        memory_id="proposed-fact",
        memory_type="skill",
        status="proposed",
        importance=0.9,
    )
    _add_memory(connection, memory_id="rejected-fact", memory_type="episodic", status="rejected")
    _add_memory(connection, memory_id="superseded-fact", memory_type="episodic", status="superseded")
    _add_memory(
        connection,
        memory_id="expired-fact",
        memory_type="episodic",
        expires_at="2026-11-01T00:00:00+00:00",
    )

    result = retrieve_active_context(
        connection,
        query="你记得我吗",
        now=NOW,
        max_hits=100,
        include_all_types=True,
    )
    by_id = {item["evidence_id"]: item for item in result}
    assert set(by_id) == {"profile-fact", "episodic-fact", "proposed-fact"}
    assert by_id["proposed-fact"]["status"] == "proposed"
    assert by_id["episodic-fact"]["status"] == "active"
    connection.close()


def test_system_prompt_explains_stored_history_without_claiming_verified_facts() -> None:
    prompt = self_system_instruction(
        {
            "known_limitations": ["当前仅使用本地 Mock 模型。"],
            "runtime_model_provider": "deepseek",
            "runtime_model_id": "deepseek-flash",
        }
    )
    assert "本轮聊天由 DeepSeek API 处理" in prompt
    assert "当前仅使用本地 Mock 模型。" not in prompt
    assert "说明你能读取已保存的摘要" in prompt
    assert "active 仅表示可检索" in prompt
    assert "proposed 表示未审核候选" in prompt
    assert "不要输出内部 evidence_id" in prompt


def test_persona_configuration_controls_conversation_style_without_changing_safety() -> None:
    state = {"known_limitations": []}
    reserved = self_system_instruction(
        state,
        persona=PersonaConfig(
            curiosity=0.0,
            independent_judgment=0.2,
            humor=0.1,
            activity=0.3,
        ),
    )
    lively = self_system_instruction(
        state,
        persona=PersonaConfig(
            curiosity=0.9,
            independent_judgment=0.9,
            humor=0.9,
            activity=0.9,
        ),
    )

    assert "好奇心偏克制" in reserved
    assert "幽默保持克制" in reserved
    assert "热爱是交流风格，不冒充真人感受或现实经历" in reserved
    assert "最多提出一个自然的具体问题" in lively
    assert "不为了讨好而附和" in lively
    assert "严肃、痛苦或用户设定的边界" in lively
    assert "先检查授权和证据" in lively
    assert "固定的反问收尾" in lively
