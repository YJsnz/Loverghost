from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

from app.autonomy.intentions import deliver_pending_wechat_outbox
from app.channels.base import DeliveryResult
from app.cognition.loop import cognitive_tick
from app.cognition.research import ResearchWorker
from app.cognition.sharing import prepare_research_shares
from app.cognition.web_search import SearchHit
from app.clock import FakeClock
from app.growth.web_read import ReadResult
from app.providers.base import ModelResult
from app.settings import Settings, load_settings
from app.storage.db import migrate, open_database


NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)


class FakeSearch:
    def __init__(self):
        self.queries = []

    def search(self, query, *, max_results=3):
        self.queries.append(query)
        return [SearchHit("合成公开资料", "https://example.org/research")][:max_results]


class FakeResearchProvider:
    provider = "mock"
    model_id = "mock-v1"

    async def generate(self, request):
        payload = json.loads(request.messages[-1].content)
        return ModelResult(
            text=json.dumps(
                {
                    "summary": "持续学习依赖可验证反馈，才能逐步调整策略。",
                    "evidence_ids": [payload["evidence_id"]],
                    "open_questions": ["如何衡量长期变化？"],
                    "next_action": "share",
                    "share_text": "资料里提到持续学习依赖可验证反馈，这点挺关键。你觉得先用在哪种能力上合适？",
                },
                ensure_ascii=False,
            ),
            provider="mock",
            model="mock-v1",
            status="ok",
        )


class FakeWeChat:
    def __init__(self):
        self.messages = []

    def has_fresh_proactive_context(self):
        return True

    async def send_proactive(self, message, _idempotency_key):
        self.messages.append(message.text)
        return DeliveryResult(status="sent", mode="mock", provider_message_id="synthetic")


def _settings() -> Settings:
    values = load_settings().model_dump()
    values["autonomy"].update(
        {
            "enabled": True,
            "allowed_categories": ["cognitive_research", "cognitive_share"],
            "min_message_interval_minutes": 0,
        }
    )
    values["learning"]["enabled"] = True
    values["web_read"]["enabled"] = True
    values["web_search"]["enabled"] = True
    values["channels"].update({"wechat_enabled": True, "wechat_proactive_enabled": True})
    return Settings.model_validate(values)


def test_confirmed_interest_can_produce_an_evidence_backed_wechat_share(tmp_path, monkeypatch):
    import app.growth.sources as sources

    monkeypatch.setattr(
        sources,
        "read_public_url",
        lambda *_args, **_kwargs: ReadResult(
            "https://example.org/research",
            "合成公开资料",
            "资料说明持续学习依赖可验证反馈。",
            "a" * 64,
        ),
    )
    settings = _settings()
    path = tmp_path / "self-learning.db"
    connection = open_database(path)
    migrate(connection)
    connection.execute(
        "INSERT INTO memories(id,type,subject,predicate,object_json,explicit,confidence,importance,"
        "status,sensitivity,created_at,updated_at,revision) VALUES "
        "('interest','profile','user','兴趣',?,1,1,0.9,'active','normal',?,?,1)",
        (json.dumps({"topic": "持续学习方法"}, ensure_ascii=False), NOW.isoformat(), NOW.isoformat()),
    )
    connection.execute(
        "INSERT INTO cognitive_drives VALUES (1,0.9,0.95,0.5,0.9,0.1,0.95,?)",
        (NOW.isoformat(),),
    )

    choice = cognitive_tick(
        connection,
        now=NOW,
        enabled=True,
        research_allowed=True,
        research_discovery_allowed=True,
        research_max_tasks_daily=1,
        timezone_name="UTC",
    )
    assert choice["action"] == "research"
    search = FakeSearch()
    provider = FakeResearchProvider()
    research = ResearchWorker(path, FakeClock(NOW), settings, provider, search_provider=search)
    assert asyncio.run(research.run_once(research_id=choice["research_id"])) == "completed"
    assert len(search.queries) == 1
    assert "持续学习方法" in search.queries[0]

    connection.execute(
        "UPDATE cognitive_drives SET social=0.95,goal=0.5,energy=0.95,reflection=0.1 WHERE id=1"
    )
    share_choice = cognitive_tick(
        connection,
        now=NOW + timedelta(minutes=2),
        enabled=True,
        research_allowed=True,
        research_max_tasks_daily=1,
        timezone_name="UTC",
    )
    assert share_choice == {
        "action": "share",
        "reason_code": "evidence_backed_share_selected",
        "thought_id": choice["thought_id"],
        "research_id": choice["research_id"],
    }
    assert prepare_research_shares(
        connection,
        now=NOW + timedelta(minutes=2),
        enabled=True,
        allowed_categories=("cognitive_share",),
        timezone_name="UTC",
        channel="personal_wechat",
        research_id=choice["research_id"],
    ) == 1

    wechat = FakeWeChat()
    sent = asyncio.run(
        deliver_pending_wechat_outbox(
            connection,
            adapter=wechat,
            now=NOW + timedelta(minutes=2),
            autonomy_enabled=True,
            channel_enabled=True,
            allowed_categories=("cognitive_share",),
            timezone_name="UTC",
            quiet_start="22:30",
            quiet_end="08:00",
            max_messages_daily=1,
            minimum_interval_minutes=0,
            budget_available_micro=100,
        )
    )
    assert sent == 1
    assert len(wechat.messages) == 1
    assert "持续学习依赖可验证反馈" in wechat.messages[0]
    assert connection.execute("SELECT status FROM outbox").fetchone()[0] == "sent"
    assert connection.execute("SELECT status FROM cognitive_research").fetchone()[0] == "completed"
    connection.close()
