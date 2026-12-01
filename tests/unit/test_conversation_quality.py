from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.chat.store import enqueue_message
from app.chat.worker import ChatWorker
from app.clock import FakeClock
from app.providers.base import ModelResult
from app.settings import PersonaConfig, load_settings
from app.state.self_model import self_system_instruction
from app.storage.db import migrate, open_database


CORPUS_PATH = Path(__file__).resolve().parents[2] / "spec" / "conversation_scenarios.json"


def _corpus() -> dict:
    return json.loads(CORPUS_PATH.read_text(encoding="utf-8"))


class CapturingProvider:
    provider = "mock"
    model_id = "conversation-contract-test"
    price_version = "conversation-contract-test-v1"

    def __init__(self) -> None:
        self.request = None

    async def generate(self, request):
        self.request = request
        return ModelResult(
            text="合成占位回复，不参与自然度评分。",
            provider=self.provider,
            model=self.model_id,
            status="ok",
            usage={},
        )


def test_scenario_corpus_is_versioned_and_covers_required_dialogue_modes() -> None:
    corpus = _corpus()
    scenarios = corpus["scenarios"]
    ids = [scenario["id"] for scenario in scenarios]
    dimensions = {
        dimension
        for scenario in scenarios
        for dimension in scenario["quality_dimensions"]
    }

    assert corpus["version"] == 4
    assert len(scenarios) >= 12
    assert len(ids) == len(set(ids))
    assert {
        "brief_natural",
        "context_continuity",
        "humor_calibration",
        "serious_care",
        "accept_correction",
        "preserve_uncertainty",
        "technical_clarity",
        "honest_memory_use",
        "greeting_naturalness",
        "no_unprompted_self_intro",
        "no_repetition",
        "no_service_cliche",
        "respect_boundary",
        "one_question_only",
        "no_fabricated_lived_experience",
    } <= dimensions
    assert corpus["human_review"]["status"] == "not_performed"
    assert corpus["human_review"]["blind_review_protocol"]

    for scenario in scenarios:
        assert len(scenario["history"]) >= 2
        assert all(message["role"] in {"user", "assistant"} for message in scenario["history"])
        assert scenario["user_message"].strip()
        assert scenario["required_system_fragments"]


def test_persona_system_prompt_covers_corpus_quality_contracts() -> None:
    corpus = _corpus()
    prompt = self_system_instruction(
        {"known_limitations": []},
        persona=PersonaConfig(
            curiosity=0.5,
            independent_judgment=0.5,
            humor=0.5,
            activity=0.5,
        ),
    )

    for scenario in corpus["scenarios"]:
        for fragment in scenario["required_system_fragments"]:
            assert fragment in prompt, f"{scenario['id']} is missing prompt rule: {fragment}"


def test_humor_preference_changes_tone_without_removing_serious_topic_boundary() -> None:
    def prompt_for(humor: float) -> str:
        return self_system_instruction(
            {"known_limitations": []},
            persona=PersonaConfig(
                curiosity=0.5,
                independent_judgment=0.5,
                humor=humor,
                activity=0.5,
            ),
        )

    restrained = prompt_for(0.1)
    playful = prompt_for(0.9)

    assert "幽默保持克制" in restrained
    assert "可以更俏皮活泼" in playful
    assert "不拿痛苦开玩笑" in restrained
    assert "不拿痛苦开玩笑" in playful


def test_persona_prompt_prefers_specific_reactions_and_allows_conversation_to_end() -> None:
    prompt = self_system_instruction({"known_limitations": []})

    assert "不把原话换个说法复述一遍" in prompt
    assert "避免口头禅堆叠、套话和每轮固定的‘我可以帮你’" in prompt
    assert "用户暂时收住话题时就跟着收住" in prompt


def test_chat_worker_passes_each_scenario_history_to_mock_contract(tmp_path) -> None:
    corpus = _corpus()
    now = datetime(2026, 11, 29, tzinfo=timezone.utc)

    for scenario_index, scenario in enumerate(corpus["scenarios"]):
        database = tmp_path / f"{scenario['id']}.db"
        settings = load_settings()
        connection = open_database(database)
        try:
            migrate(connection)
            history_base = now - timedelta(minutes=10)
            for message_index in range(0, len(scenario["history"]), 2):
                user_message = scenario["history"][message_index]
                assistant_message = scenario["history"][message_index + 1]
                received_at = history_base + timedelta(minutes=message_index)
                prior = enqueue_message(
                    connection,
                    conversation_id="primary",
                    text=user_message["content"],
                    idempotency_key=f"{scenario['id']}-history-{message_index}",
                    now=received_at,
                )
                connection.execute(
                    "UPDATE events SET status='done' WHERE id=?", (prior.event_id,)
                )
                connection.execute(
                    "INSERT INTO messages(id,event_id,conversation_id,role,channel,content,"
                    "created_at,delivery_status) VALUES (?,?,?,'assistant','web',?,?, 'available')",
                    (
                        f"{scenario['id']}-assistant-{message_index}",
                        prior.event_id,
                        "primary",
                        assistant_message["content"],
                        (received_at + timedelta(seconds=1)).isoformat(),
                    ),
                )
            connection.commit()
            event = enqueue_message(
                connection,
                conversation_id="primary",
                text=scenario["user_message"],
                idempotency_key=f"{scenario['id']}-current-{scenario_index}",
                now=now,
            )
        finally:
            connection.close()

        provider = CapturingProvider()
        worker = ChatWorker(database, FakeClock(now), provider=provider, settings=settings)
        assert asyncio.run(worker.run_once()) is True
        assert provider.request is not None

        contents = [message.content for message in provider.request.messages]
        expected_history = [message["content"] for message in scenario["history"]]
        history_positions = [contents.index(content) for content in expected_history]
        assert history_positions == sorted(history_positions)
        assert contents[-1] == scenario["user_message"]
        assert provider.request.messages[0].role == "system"
        missing_fragments = [
            fragment
            for fragment in scenario["required_system_fragments"]
            if fragment not in provider.request.messages[0].content
        ]
        assert not missing_fragments, f"{scenario['id']} is missing prompt rules: {missing_fragments}"
