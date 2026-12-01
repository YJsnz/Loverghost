from __future__ import annotations

import asyncio
import hashlib
import json
import time
from datetime import timezone
from uuid import UUID

from fastapi.testclient import TestClient

from app.auth.admin import initialize_admin
from app.channels.base import DeliveryResult, InboundMessage, OutboundMessage
from app.channels.weixin import (
    WeixinApi,
    WeixinChannelAdapter,
    WeixinCredentials,
    WeixinError,
    WeixinLoginResult,
    WeixinQrChallenge,
    _provider_event_id,
    _validate_base_url,
    _validate_qr_display_url,
    login_weixin,
    load_credentials,
)
from app.clock import SystemClock
from app.main import create_app
from app.settings import Settings, load_settings
from app.storage.db import migrate, open_database


class FakeResponse:
    status = 200

    def __init__(self, payload: dict) -> None:
        self._payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self, limit: int) -> bytes:
        assert limit > 0
        return self._payload


class FakeChannelApi:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_text(self, credentials, **kwargs):
        self.sent.append(kwargs)
        return {"message_id": "9876543210123456789", "ret": 0}


def _credentials() -> WeixinCredentials:
    return WeixinCredentials(
        bot_id="synthetic-bot-id",
        owner_user_id="synthetic-owner-id",
        token="synthetic-token-that-is-not-real",
        base_url="https://ilinkai.weixin.qq.com",
    )


def test_base_url_only_accepts_tencent_https_origins() -> None:
    assert _validate_base_url("https://ilinkai.weixin.qq.com/") == (
        "https://ilinkai.weixin.qq.com"
    )
    for value in (
        "http://ilinkai.weixin.qq.com",
        "https://evil.example",
        "https://user:pass@ilinkai.weixin.qq.com",
        "https://ilinkai.weixin.qq.com:8443",
        "https://ilinkai.weixin.qq.com/path",
    ):
        try:
            _validate_base_url(value)
        except ValueError:
            pass
        else:
            raise AssertionError(f"accepted unsafe base URL: {value}")


def test_qr_display_url_requires_a_tencent_https_host() -> None:
    assert _validate_qr_display_url("https://login.weixin.qq.com/synthetic-path") == (
        "https://login.weixin.qq.com/synthetic-path"
    )
    for value in (
        "http://login.weixin.qq.com/synthetic-path",
        "https://evil.example/synthetic-path",
        "https://user:pass@login.weixin.qq.com/synthetic-path",
    ):
        try:
            _validate_qr_display_url(value)
        except ValueError:
            pass
        else:
            raise AssertionError(f"accepted unsafe QR URL: {value}")


def test_get_updates_uses_i_link_headers_and_lossless_json_ids() -> None:
    captured = {}

    def fake_urlopen(request, *, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return FakeResponse({"ret": 0, "message_id": 18_446_744_073_709_551_615})

    api = WeixinApi(request_urlopen=fake_urlopen)
    result = asyncio.run(api.get_updates(_credentials(), get_updates_buf="cursor"))

    request = captured["request"]
    assert request.full_url == "https://ilinkai.weixin.qq.com/ilink/bot/getupdates"
    assert request.get_header("Authorization") == "Bearer synthetic-token-that-is-not-real"
    assert request.get_header("Authorizationtype") == "ilink_bot_token"
    assert request.get_header("Ilink-app-id") == "bot"
    assert request.get_header("X-wechat-uin")
    assert captured["timeout"] == 40
    assert result["message_id"] == 18_446_744_073_709_551_615
    assert json.loads(request.data)["get_updates_buf"] == "cursor"


def test_get_updates_accepts_success_response_with_optional_status_fields() -> None:
    api = WeixinApi(
        request_urlopen=lambda _request, *, timeout: FakeResponse(
            {"get_updates_buf": "next-cursor", "sync_buf": "deprecated"}
        )
    )
    response = asyncio.run(api.get_updates(_credentials(), get_updates_buf=""))

    assert response["get_updates_buf"] == "next-cursor"
    assert "ret" not in response


def test_send_text_requires_a_success_acknowledgement() -> None:
    api = WeixinApi(
        request_urlopen=lambda _request, *, timeout: FakeResponse({"message_id": "12345"})
    )
    response = asyncio.run(
        api.send_text(
            _credentials(),
            recipient="synthetic-owner-id",
            text="合成回复",
            context_token="synthetic-context-token",
            client_id="synthetic-client-id",
        )
    )
    assert response["message_id"] == "12345"

    rejected_api = WeixinApi(
        request_urlopen=lambda _request, *, timeout: FakeResponse({"ret": -14})
    )
    try:
        asyncio.run(
            rejected_api.send_text(
                _credentials(), recipient="synthetic-owner-id", text="合成回复",
                context_token=None, client_id="synthetic-client-id",
            )
        )
    except WeixinError as exc:
        assert str(exc) == "weixin_send_rejected_-14"
    else:
        raise AssertionError("explicit rejection code should be preserved")

    unknown_api = WeixinApi(
        request_urlopen=lambda _request, *, timeout: FakeResponse({})
    )
    try:
        asyncio.run(
            unknown_api.send_text(
                _credentials(),
                recipient="synthetic-owner-id",
                text="合成回复",
                context_token="synthetic-context-token",
                client_id="synthetic-client-id",
            )
        )
    except WeixinError as exc:
        assert str(exc) == "weixin_send_ack_unknown"
    else:
        raise AssertionError("send without ret or message id must remain unknown")


def test_inbound_only_accepts_scanned_owner_direct_messages_and_replies_in_context() -> None:
    api = FakeChannelApi()
    adapter = WeixinChannelAdapter(api=api)
    adapter.credentials = _credentials()
    received = []
    delivered = []

    async def handler(message):
        received.append(message)
        result = await adapter.send(
            OutboundMessage(
                message_id=UUID("0d2de167-2d46-4718-9f40-3c0c13e72364"),
                channel="personal_wechat",
                target_ref="owner",
                text="合成 Mock 回复",
            ),
            message.provider_event_id,
        )
        delivered.append(result)

    adapter._on_inbound = handler

    async def dispatch():
        await adapter._handle_provider_message(
            {
                "message_id": "18446744073709551615",
                "from_user_id": "synthetic-owner-id",
                "context_token": "synthetic-context-token",
                "create_time_ms": 1_767_225_600_000,
                "item_list": [{"type": 1, "text_item": {"text": "合成测试消息"}}],
            }
        )
        await adapter._handle_provider_message(
            {
                "message_id": "another-id",
                "from_user_id": "synthetic-stranger-id",
                "item_list": [{"type": 1, "text_item": {"text": "拒绝此消息"}}],
            }
        )
        await adapter._handle_provider_message(
            {
                "message_id": "group-id",
                "from_user_id": "synthetic-owner-id",
                "group_id": "synthetic-group-id",
                "item_list": [{"type": 1, "text_item": {"text": "忽略群聊"}}],
            }
        )

    asyncio.run(dispatch())

    assert len(received) == 1
    inbound = received[0]
    assert inbound.channel == "personal_wechat"
    assert inbound.provider_event_id == _provider_event_id(
        "synthetic-owner-id", "18446744073709551615"
    )
    assert inbound.provider_event_id == hashlib.sha256(
        "\x00".join(("synthetic-owner-id", "18446744073709551615")).encode()
    ).hexdigest()
    assert inbound.conversation_ref == "personal-wechat"
    assert inbound.sender_ref == "owner"
    assert inbound.text == "合成测试消息"
    assert inbound.occurred_at.tzinfo is timezone.utc
    assert delivered[0].status == "sent"
    assert delivered[0].provider_message_id == "9876543210123456789"
    assert api.sent[0]["recipient"] == "synthetic-owner-id"
    assert api.sent[0]["context_token"] == "synthetic-context-token"
    assert api.sent[0]["text"] == "合成 Mock 回复"
    assert len(api.sent[0]["client_id"]) == len("loverghost-") + 32
    assert adapter.has_fresh_proactive_context() is True


def test_proactive_send_preserves_sanitized_upstream_rejection_code() -> None:
    api = WeixinApi(
        request_urlopen=lambda _request, *, timeout: FakeResponse({"ret": -14})
    )
    adapter = WeixinChannelAdapter(api=api)
    adapter.credentials = _credentials()
    adapter._latest_context_token = "synthetic-context-token"
    adapter._latest_context_received_at = time.time()
    result = asyncio.run(adapter.send_proactive(
        OutboundMessage(
            message_id=UUID("6109d0cc-8256-4f6c-b1b5-7501c630a8ac"),
            channel="personal_wechat", target_ref="owner", text="合成主动消息",
        ),
        "synthetic-proactive-idempotency",
    ))
    assert result.status == "failed"
    assert result.error_code == "weixin_send_rejected_-14"


def test_proactive_send_requires_an_owner_context_token(tmp_path) -> None:
    api = FakeChannelApi()
    adapter = WeixinChannelAdapter(tmp_path / "weixin-account.json", api=api)
    adapter.credentials = _credentials()

    result = asyncio.run(adapter.send_proactive(
        OutboundMessage(
            message_id=UUID("6109d0cc-8256-4f6c-b1b5-7501c630a8ad"),
            channel="personal_wechat", target_ref="owner", text="合成主动消息",
        ),
        "synthetic-proactive-without-context",
    ))

    assert result.status == "failed"
    assert result.error_code == "weixin_proactive_context_unavailable"
    assert api.sent == []


def test_prepare_rejection_clears_context_and_prevents_automatic_retry(tmp_path) -> None:
    attempts = 0

    def reject(_request, *, timeout):
        nonlocal attempts
        attempts += 1
        return FakeResponse({"ret": -2})

    api = WeixinApi(request_urlopen=reject)
    adapter = WeixinChannelAdapter(tmp_path / "weixin-account.json", api=api)
    adapter.credentials = _credentials()
    adapter._latest_context_token = "synthetic-context-token"
    adapter._latest_context_received_at = time.time()
    message = OutboundMessage(
        message_id=UUID("6109d0cc-8256-4f6c-b1b5-7501c630a8af"),
        channel="personal_wechat", target_ref="owner", text="合成主动消息",
    )

    first = asyncio.run(adapter.send_proactive(message, "synthetic-ret-minus-two"))
    second = asyncio.run(adapter.send_proactive(message, "synthetic-ret-minus-two-retry"))

    assert first.status == "failed"
    assert first.error_code == "weixin_send_rejected_-2"
    assert second.status == "failed"
    assert second.error_code == "weixin_proactive_context_unavailable"
    assert adapter._latest_context_token is None
    assert attempts == 1


def test_proactive_send_attempts_older_owner_context_and_leaves_expiry_to_upstream(tmp_path) -> None:
    api = FakeChannelApi()
    adapter = WeixinChannelAdapter(tmp_path / "weixin-account.json", api=api)
    adapter.credentials = _credentials()
    adapter._latest_context_token = "synthetic-stale-context-token"
    adapter._latest_context_received_at = time.time() - 120

    result = asyncio.run(adapter.send_proactive(
        OutboundMessage(
            message_id=UUID("6109d0cc-8256-4f6c-b1b5-7501c630a8b0"),
            channel="personal_wechat", target_ref="owner", text="合成主动消息",
        ),
        "synthetic-stale-context",
    ))

    assert result.status == "sent"
    assert result.error_code is None
    assert api.sent[-1]["context_token"] == "synthetic-stale-context-token"
    assert adapter.has_proactive_context() is True
    assert adapter.has_fresh_proactive_context() is False


def test_proactive_send_reuses_persisted_owner_context_after_restart(tmp_path) -> None:
    api = FakeChannelApi()
    credentials_path = tmp_path / "weixin-account.json"
    first = WeixinChannelAdapter(credentials_path, api=api)
    first.credentials = _credentials()

    async def handle(_message):
        return None

    first._on_inbound = handle
    asyncio.run(first._handle_provider_message({
        "message_id": "synthetic-inbound-id",
        "from_user_id": "synthetic-owner-id",
        "context_token": "synthetic-persisted-context-token",
        "item_list": [{"type": 1, "text_item": {"text": "合成入站"}}],
    }))

    restarted = WeixinChannelAdapter(credentials_path, api=api)
    restarted.credentials = _credentials()
    result = asyncio.run(restarted.send_proactive(
        OutboundMessage(
            message_id=UUID("6109d0cc-8256-4f6c-b1b5-7501c630a8ae"),
            channel="personal_wechat", target_ref="owner", text="合成主动消息",
        ),
        "synthetic-proactive-after-restart",
    ))

    assert result.status == "sent"
    assert api.sent[-1]["context_token"] == "synthetic-persisted-context-token"


def test_owner_message_without_context_clears_persisted_proactive_context(tmp_path) -> None:
    api = FakeChannelApi()
    credentials_path = tmp_path / "weixin-account.json"
    adapter = WeixinChannelAdapter(credentials_path, api=api)
    adapter.credentials = _credentials()

    async def handle(_message):
        return None

    adapter._on_inbound = handle
    asyncio.run(adapter._handle_provider_message({
        "message_id": "synthetic-inbound-with-context",
        "from_user_id": "synthetic-owner-id",
        "context_token": "synthetic-context-token",
        "item_list": [{"type": 1, "text_item": {"text": "合成入站"}}],
    }))
    asyncio.run(adapter._handle_provider_message({
        "message_id": "synthetic-inbound-without-context",
        "from_user_id": "synthetic-owner-id",
        "item_list": [{"type": 1, "text_item": {"text": "合成入站"}}],
    }))

    restarted = WeixinChannelAdapter(credentials_path, api=api)
    assert restarted._latest_context_token is None


def test_weixin_login_persists_only_after_owner_confirmation(tmp_path) -> None:
    class FakeLoginApi:
        async def start_login(self):
            return WeixinQrChallenge(
                qrcode="synthetic-qrcode-token",
                display_url="https://login.weixin.qq.com/synthetic-display-url",
            )

        async def poll_login(self, challenge, *, base_url, verify_code):
            assert challenge.qrcode == "synthetic-qrcode-token"
            assert base_url == "https://ilinkai.weixin.qq.com"
            assert verify_code is None
            return WeixinLoginResult(status="confirmed", credentials=_credentials())

    target = tmp_path / "weixin-account.json"
    shown = []
    result = asyncio.run(
        login_weixin(
            target,
            api=FakeLoginApi(),
            display_qr=shown.append,
        )
    )

    assert shown == ["https://login.weixin.qq.com/synthetic-display-url"]
    assert result.owner_user_id == "synthetic-owner-id"
    assert load_credentials(target) == result
    saved = json.loads(target.read_text(encoding="utf-8"))
    assert saved["token"] == "synthetic-token-that-is-not-real"


def test_enabled_weixin_channel_uses_mock_worker_and_persists_delivery(tmp_path) -> None:
    database = tmp_path / "lifeagent.db"
    connection = open_database(database)
    try:
        migrate(connection)
        initialize_admin(connection, "合成微信闭环测试-安全密码abc")
    finally:
        connection.close()

    values = load_settings().model_dump()
    values["channels"]["wechat_enabled"] = True
    settings = Settings.model_validate(values)

    class FakeChannel:
        sent = None
        closed = False

        async def start(self, on_inbound):
            await on_inbound(
                InboundMessage(
                    channel="personal_wechat",
                    provider_event_id="synthetic-provider-event-001",
                    conversation_ref="personal-wechat",
                    sender_ref="owner",
                    occurred_at=SystemClock().now(),
                    text="请处理这条合成微信消息",
                )
            )

        async def send(self, message, idempotency_key):
            self.sent = (message, idempotency_key)
            return DeliveryResult(
                status="sent",
                mode="mock",
                provider_message_id="synthetic-delivery-id",
            )

        async def close(self):
            self.closed = True

    channel = FakeChannel()
    with TestClient(
        create_app(
            settings=settings,
            db_path=database,
            wechat_channel=channel,
        )
    ):
        assert channel.sent is not None
        message, idempotency_key = channel.sent
        assert message.text == "[Mock 回复] 已收到：请处理这条合成微信消息"
        assert message.channel == "personal_wechat"
        assert message.target_ref == "owner"
        assert idempotency_key == "synthetic-provider-event-001"

    assert channel.closed is True
    connection = open_database(database)
    try:
        rows = list(
            connection.execute(
                "SELECT role,channel,content,delivery_status FROM messages "
                "ORDER BY created_at,role"
            )
        )
        assert [row["role"] for row in rows] == ["user", "assistant"]
        assert all(row["channel"] == "personal_wechat" for row in rows)
        assert rows[1]["delivery_status"] == "sent"
        assert rows[0]["content"] == "请处理这条合成微信消息"
    finally:
        connection.close()

