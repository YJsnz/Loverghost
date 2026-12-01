from __future__ import annotations

import asyncio
import base64
import csv
import hashlib
import io
import json
import logging
import os
import secrets
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import BaseModel, ConfigDict, Field

from app.channels.base import (
    DeliveryResult,
    InboundHandler,
    InboundMessage,
    OutboundMessage,
)


LOGGER = logging.getLogger(__name__)
QR_API_BASE_URL = "https://ilinkai.weixin.qq.com"
I_LINK_APP_ID = "bot"
CHANNEL_VERSION = "0.1.0"
UPSTREAM_PROTOCOL_VERSION = "2.4.10"
OWNER_CONVERSATION_ID = "personal-wechat"
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_RETRIES_BEFORE_COOLDOWN = 3
STALE_TOKEN_ERRCODE = -14


class WeixinError(RuntimeError):
    """A sanitized iLink protocol error safe to report without request data."""


class WeixinSendRejected(WeixinError):
    """The upstream explicitly rejected the send request."""


class _RejectRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ARG002
        return None


def _open_without_redirect(request: Request, *, timeout: float):
    return build_opener(_RejectRedirects()).open(request, timeout=timeout)


class WeixinCredentials(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    bot_id: str = Field(min_length=1, max_length=256)
    owner_user_id: str = Field(min_length=1, max_length=256)
    token: str = Field(min_length=1, max_length=4096)
    base_url: str = Field(min_length=1, max_length=512)


@dataclass(frozen=True)
class WeixinQrChallenge:
    qrcode: str
    display_url: str


@dataclass(frozen=True)
class WeixinLoginResult:
    status: str
    credentials: WeixinCredentials | None = None
    next_base_url: str | None = None


@dataclass(frozen=True)
class _ReplyRoute:
    recipient: str
    context_token: str | None


def default_credentials_path() -> Path:
    return Path(
        os.environ.get("LIFEAGENT_WECHAT_CREDENTIALS", "./data/weixin-account.json")
    ).expanduser()


def _validate_base_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    hostname = (parsed.hostname or "").lower()
    allowed_domain = hostname == "qq.com" or hostname.endswith(".qq.com")
    if (
        parsed.scheme != "https"
        or not hostname
        or not allowed_domain
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in (None, 443)
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Weixin API base URL must be an HTTPS qq.com origin")
    return f"https://{hostname}"


def _validate_qr_display_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    hostname = (parsed.hostname or "").lower()
    allowed_domain = hostname == "qq.com" or hostname.endswith(".qq.com")
    if (
        parsed.scheme != "https"
        or not allowed_domain
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in (None, 443)
        or not parsed.path.startswith("/")
        or parsed.fragment
    ):
        raise ValueError("Weixin QR URL must be an HTTPS qq.com URL")
    return value


def _encoded_client_version(version: str) -> str:
    parts = [int(part) for part in version.split(".")[:3]]
    parts.extend([0] * (3 - len(parts)))
    major, minor, patch = parts
    return str(((major & 0xFF) << 16) | ((minor & 0xFF) << 8) | (patch & 0xFF))


def _base_info() -> dict[str, str]:
    return {
        "channel_version": CHANNEL_VERSION,
        "bot_agent": "LoverGhost/0.1.0",
    }


def _secure_local_file(path: str | Path) -> None:
    target = Path(path)
    try:
        os.chmod(target, 0o600)
    except OSError as exc:
        raise WeixinError("weixin_file_permissions_failed") from exc
    if os.name != "nt":
        return

    try:
        identity = subprocess.run(
            ["whoami", "/user", "/fo", "csv", "/nh"],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        rows = list(csv.reader(io.StringIO(identity.stdout)))
        sid = rows[0][1] if rows and len(rows[0]) > 1 else ""
        if not sid.startswith("S-1-"):
            raise ValueError("current Windows account SID is unavailable")
        subprocess.run(
            ["icacls", str(target), "/inheritance:r", "/grant:r", f"*{sid}:(F)"],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError, ValueError, IndexError) as exc:
        raise WeixinError("weixin_file_permissions_failed") from exc


class WeixinApi:
    """Small async HTTP client for the text and QR portions of Tencent iLink."""

    def __init__(
        self,
        *,
        request_urlopen: Callable[..., Any] | None = None,
        api_timeout_seconds: float = 15,
        long_poll_timeout_seconds: float = 40,
    ) -> None:
        self._urlopen = request_urlopen or _open_without_redirect
        self.api_timeout_seconds = api_timeout_seconds
        self.long_poll_timeout_seconds = long_poll_timeout_seconds

    @staticmethod
    def _headers(*, with_bot_auth: bool, token: str | None = None) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "iLink-App-Id": I_LINK_APP_ID,
            "iLink-App-ClientVersion": _encoded_client_version(UPSTREAM_PROTOCOL_VERSION),
        }
        if with_bot_auth:
            headers.update(
                {
                    "Content-Type": "application/json",
                    "AuthorizationType": "ilink_bot_token",
                    "X-WECHAT-UIN": base64.b64encode(
                        str(secrets.randbits(32)).encode("ascii")
                    ).decode("ascii"),
                }
            )
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _request_json(
        self,
        *,
        method: str,
        base_url: str,
        endpoint: str,
        body: dict[str, Any] | None = None,
        token: str | None = None,
        timeout: float,
    ) -> dict[str, Any]:
        api_base = _validate_base_url(base_url)
        headers = self._headers(with_bot_auth=method == "POST", token=token)
        encoded_body = None
        if body is not None:
            encoded_body = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode(
                "utf-8"
            )
        request = Request(
            f"{api_base}/{endpoint.lstrip('/')}",
            data=encoded_body,
            headers=headers,
            method=method,
        )
        try:
            with self._urlopen(request, timeout=timeout) as response:
                if response.status < 200 or response.status >= 300:
                    raise WeixinError("weixin_http_error")
                raw = response.read(MAX_RESPONSE_BYTES + 1)
        except HTTPError as exc:
            # Do not expose remote response text, which may contain private fields.
            raise WeixinError("weixin_http_error") from exc
        except (TimeoutError, URLError, OSError) as exc:
            raise WeixinError("weixin_transport_error") from exc
        if len(raw) > MAX_RESPONSE_BYTES:
            raise WeixinError("weixin_response_too_large")
        try:
            payload = json.loads(raw)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WeixinError("weixin_invalid_json") from exc
        if not isinstance(payload, dict):
            raise WeixinError("weixin_invalid_response")
        return payload

    async def start_login(self) -> WeixinQrChallenge:
        async def request() -> WeixinQrChallenge:
            response = await asyncio.to_thread(
                self._request_json,
                method="POST",
                base_url=QR_API_BASE_URL,
                endpoint="ilink/bot/get_bot_qrcode?bot_type=3",
                body={"local_token_list": []},
                timeout=self.api_timeout_seconds,
            )
            qrcode = response.get("qrcode")
            display_url = response.get("qrcode_img_content")
            if not isinstance(qrcode, str) or not qrcode:
                raise WeixinError("weixin_qr_unavailable")
            if not isinstance(display_url, str):
                raise WeixinError("weixin_qr_unavailable")
            try:
                display_url = _validate_qr_display_url(display_url)
            except ValueError as exc:
                raise WeixinError("weixin_qr_unavailable") from exc
            return WeixinQrChallenge(qrcode=qrcode, display_url=display_url)

        return await request()

    async def poll_login(
        self,
        challenge: WeixinQrChallenge,
        *,
        base_url: str = QR_API_BASE_URL,
        verify_code: str | None = None,
    ) -> WeixinLoginResult:
        query = {"qrcode": challenge.qrcode}
        if verify_code:
            query["verify_code"] = verify_code
        endpoint = "ilink/bot/get_qrcode_status?" + urlencode(query)
        response = await asyncio.to_thread(
            self._request_json,
            method="GET",
            base_url=base_url,
            endpoint=endpoint,
            timeout=self.long_poll_timeout_seconds,
        )
        status = response.get("status")
        if status == "confirmed":
            bot_id = response.get("ilink_bot_id")
            owner_user_id = response.get("ilink_user_id")
            token = response.get("bot_token")
            returned_base_url = response.get("baseurl") or base_url
            if not all(isinstance(value, str) and value for value in (bot_id, owner_user_id, token)):
                raise WeixinError("weixin_login_missing_owner_or_token")
            try:
                safe_base_url = _validate_base_url(returned_base_url)
                credentials = WeixinCredentials(
                    bot_id=bot_id,
                    owner_user_id=owner_user_id,
                    token=token,
                    base_url=safe_base_url,
                )
            except ValueError as exc:
                raise WeixinError("weixin_login_invalid_account") from exc
            return WeixinLoginResult(status=status, credentials=credentials)
        if status == "scaned_but_redirect":
            redirect_host = response.get("redirect_host")
            if not isinstance(redirect_host, str) or not redirect_host:
                raise WeixinError("weixin_login_redirect_invalid")
            try:
                next_base_url = _validate_base_url(f"https://{redirect_host}")
            except ValueError as exc:
                raise WeixinError("weixin_login_redirect_invalid") from exc
            return WeixinLoginResult(status=status, next_base_url=next_base_url)
        if status in {
            "wait",
            "scaned",
            "need_verifycode",
            "expired",
            "verify_code_blocked",
            "binded_redirect",
        }:
            return WeixinLoginResult(status=status)
        raise WeixinError("weixin_login_unknown_status")

    async def get_updates(
        self,
        credentials: WeixinCredentials,
        *,
        get_updates_buf: str,
    ) -> dict[str, Any]:
        return await asyncio.to_thread(
            self._request_json,
            method="POST",
            base_url=credentials.base_url,
            endpoint="ilink/bot/getupdates",
            body={"get_updates_buf": get_updates_buf, "base_info": _base_info()},
            token=credentials.token,
            timeout=self.long_poll_timeout_seconds,
        )

    async def send_text(
        self,
        credentials: WeixinCredentials,
        *,
        recipient: str,
        text: str,
        context_token: str | None,
        client_id: str,
    ) -> dict[str, Any]:
        message: dict[str, Any] = {
            "from_user_id": "",
            "to_user_id": recipient,
            "client_id": client_id,
            "message_type": 2,
            "message_state": 2,
            "item_list": [{"type": 1, "text_item": {"text": text}}],
        }
        if context_token:
            message["context_token"] = context_token
        response = await asyncio.to_thread(
            self._request_json,
            method="POST",
            base_url=credentials.base_url,
            endpoint="ilink/bot/sendmessage",
            body={"msg": message, "base_info": _base_info()},
            token=credentials.token,
            timeout=self.api_timeout_seconds,
        )
        ret = response.get("ret")
        if ret is not None and (type(ret) is not int or ret != 0):
            code = f"weixin_send_rejected_{ret}" if type(ret) is int else "weixin_send_rejected"
            raise WeixinSendRejected(code)
        if ret is None and response.get("message_id") is None:
            raise WeixinError("weixin_send_ack_unknown")
        return response

    async def notify_start(self, credentials: WeixinCredentials) -> None:
        await self._notify(credentials, "ilink/bot/msg/notifystart")

    async def notify_stop(self, credentials: WeixinCredentials) -> None:
        await self._notify(credentials, "ilink/bot/msg/notifystop")

    async def _notify(self, credentials: WeixinCredentials, endpoint: str) -> None:
        await asyncio.to_thread(
            self._request_json,
            method="POST",
            base_url=credentials.base_url,
            endpoint=endpoint,
            body={"base_info": _base_info()},
            token=credentials.token,
            timeout=self.api_timeout_seconds,
        )


def save_credentials(path: str | Path, credentials: WeixinCredentials) -> Path:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".weixin-", suffix=".tmp", dir=target.parent)
    try:
        _secure_local_file(temp_name)
        handle = os.fdopen(fd, "w", encoding="utf-8")
        fd = -1
        with handle:
            json.dump(credentials.model_dump(), handle, ensure_ascii=False, separators=(",", ":"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
        return target
    except Exception:
        if fd >= 0:
            os.close(fd)
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def load_credentials(path: str | Path) -> WeixinCredentials:
    try:
        raw = json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
        credentials = WeixinCredentials.model_validate(raw)
    except FileNotFoundError as exc:
        raise WeixinError("weixin_not_connected") from exc
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise WeixinError("weixin_credentials_invalid") from exc
    try:
        _validate_base_url(credentials.base_url)
    except ValueError as exc:
        raise WeixinError("weixin_credentials_invalid") from exc
    return credentials


def _cursor_path(credentials_path: str | Path) -> Path:
    path = Path(credentials_path).expanduser()
    return path.with_name(f"{path.stem}.sync.json")


def _context_token_path(credentials_path: str | Path) -> Path:
    path = Path(credentials_path).expanduser()
    return path.with_name(f"{path.stem}.context.json")


def _load_context_token(credentials_path: str | Path) -> tuple[str, float] | None:
    try:
        raw = json.loads(_context_token_path(credentials_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    token = raw.get("context_token") if isinstance(raw, dict) else None
    received_at = raw.get("received_at") if isinstance(raw, dict) else None
    if (
        isinstance(token, str) and token.strip() and len(token) <= 4096
        and isinstance(received_at, (int, float)) and not isinstance(received_at, bool)
    ):
        return token, float(received_at)
    return None


def _save_context_token(
    credentials_path: str | Path,
    context_token: str | None,
    *,
    received_at: float | None = None,
) -> None:
    target = _context_token_path(credentials_path)
    if context_token is None:
        try:
            target.unlink(missing_ok=True)
        except OSError as exc:
            raise WeixinError("weixin_context_cache_failed") from exc
        return
    if not context_token.strip() or len(context_token) > 4096:
        raise WeixinError("weixin_context_invalid")
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".weixin-context-", suffix=".tmp", dir=target.parent)
    try:
        _secure_local_file(temp_name)
        handle = os.fdopen(fd, "w", encoding="utf-8")
        fd = -1
        with handle:
            json.dump(
                {
                    "context_token": context_token,
                    "received_at": time.time() if received_at is None else received_at,
                },
                handle,
                separators=(",", ":"),
            )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
    except Exception as exc:
        if fd >= 0:
            os.close(fd)
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        if isinstance(exc, WeixinError):
            raise
        raise WeixinError("weixin_context_cache_failed") from exc


def _load_cursor(credentials_path: str | Path) -> str:
    try:
        raw = json.loads(_cursor_path(credentials_path).read_text(encoding="utf-8"))
        cursor = raw.get("get_updates_buf") if isinstance(raw, dict) else None
        return cursor if isinstance(cursor, str) else ""
    except (OSError, json.JSONDecodeError):
        return ""


def _save_cursor(credentials_path: str | Path, cursor: str) -> None:
    target = _cursor_path(credentials_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=".weixin-sync-", suffix=".tmp", dir=target.parent)
    try:
        _secure_local_file(temp_name)
        handle = os.fdopen(fd, "w", encoding="utf-8")
        fd = -1
        with handle:
            json.dump({"get_updates_buf": cursor}, handle, separators=(",", ":"))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_name, target)
    except Exception:
        if fd >= 0:
            os.close(fd)
        try:
            os.unlink(temp_name)
        except OSError:
            pass
        raise


def _message_text(message: dict[str, Any]) -> str:
    for item in message.get("item_list") or []:
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        if item_type == 1:
            text_item = item.get("text_item")
            if isinstance(text_item, dict) and isinstance(text_item.get("text"), str):
                return text_item["text"].strip()
        if item_type == 3:
            voice_item = item.get("voice_item")
            if isinstance(voice_item, dict) and isinstance(voice_item.get("text"), str):
                return voice_item["text"].strip()
    return ""


def _provider_event_id(sender_id: str, message_id: str) -> str:
    return hashlib.sha256(f"{sender_id}\0{message_id}".encode("utf-8")).hexdigest()


class WeixinChannelAdapter:
    """Direct-message-only, text-first channel adapter for a single Weixin owner."""

    def __init__(
        self,
        credentials_path: str | Path | None = None,
        *,
        api: WeixinApi | None = None,
        poll_interval_seconds: float = 1.0,
    ) -> None:
        self.credentials_path = Path(credentials_path or default_credentials_path())
        self.api = api or WeixinApi()
        self.poll_interval_seconds = poll_interval_seconds
        self.credentials: WeixinCredentials | None = None
        self._on_inbound: InboundHandler | None = None
        self._poll_task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()
        self._reply_routes: dict[str, _ReplyRoute] = {}
        self._delivered: dict[str, DeliveryResult] = {}
        self._latest_context_token: str | None = None
        self._latest_context_received_at: float | None = None
        self.connected = False

    async def start(self, on_inbound: InboundHandler) -> None:
        if self._poll_task is not None:
            raise RuntimeError("Weixin channel is already started")
        self.credentials = load_credentials(self.credentials_path)
        self._on_inbound = on_inbound
        self._stop.clear()
        self._poll_task = asyncio.create_task(self._poll_loop(), name="loverghost-weixin-poll")

    async def close(self) -> None:
        task = self._poll_task
        self._stop.set()
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._poll_task = None
        self._on_inbound = None
        self.connected = False
        credentials = self.credentials
        self.credentials = None
        if credentials is not None:
            try:
                await self.api.notify_stop(credentials)
            except WeixinError:
                LOGGER.warning("weixin_notify_stop_failed")

    async def send(
        self,
        message: OutboundMessage,
        idempotency_key: str,
    ) -> DeliveryResult:
        previous = self._delivered.get(idempotency_key)
        if previous is not None:
            return previous
        if message.channel != "personal_wechat" or message.target_ref != "owner":
            return DeliveryResult(
                status="failed", mode="real", error_code="channel_target_rejected"
            )
        credentials = self.credentials or load_credentials(self.credentials_path)
        route = self._reply_routes.get(idempotency_key)
        if route is None or route.recipient != credentials.owner_user_id:
            return DeliveryResult(
                status="failed", mode="real", error_code="reply_context_unavailable"
            )
        stable_client_id = "loverghost-" + hashlib.sha256(
            idempotency_key.encode("ascii", errors="ignore")
        ).hexdigest()[:32]
        try:
            response = await self.api.send_text(
                credentials,
                recipient=route.recipient,
                text=message.text,
                context_token=route.context_token,
                client_id=stable_client_id,
            )
            result = DeliveryResult(
                status="sent",
                mode="real",
                provider_message_id=(
                    str(response["message_id"]) if response.get("message_id") is not None else None
                ),
            )
        except WeixinSendRejected as exc:
            result = DeliveryResult(
                status="failed",
                mode="real",
                error_code=str(exc),
            )
        except WeixinError as exc:
            result = DeliveryResult(
                status="unknown",
                mode="real",
                error_code=str(exc),
            )
        self._delivered[idempotency_key] = result
        self._reply_routes.pop(idempotency_key, None)
        return result

    async def send_proactive(self, message: OutboundMessage, idempotency_key: str) -> DeliveryResult:
        # Reuse only a real context token received from the owner, never fabricate one.
        if message.channel != 'personal_wechat' or message.target_ref != 'owner':
            return DeliveryResult(status='failed',mode='real',error_code='channel_target_rejected')
        credentials = self.credentials or load_credentials(self.credentials_path)
        context_record = None
        if self._latest_context_token is not None:
            context_record = (self._latest_context_token, self._latest_context_received_at)
        if context_record is None:
            try:
                context_record = _load_context_token(self.credentials_path)
            except WeixinError:
                return DeliveryResult(
                    status='failed', mode='real', error_code='weixin_proactive_context_unavailable'
                )
        if context_record is None:
            return DeliveryResult(
                status='failed', mode='real', error_code='weixin_proactive_context_unavailable'
            )
        context_token, received_at = context_record
        age_seconds = time.time() - received_at if received_at is not None else float("inf")
        if age_seconds < 0:
            self._latest_context_token = None
            self._latest_context_received_at = None
            try:
                _save_context_token(self.credentials_path, None)
            except WeixinError:
                LOGGER.warning('weixin_context_cache_clear_failed')
            return DeliveryResult(
                status='failed', mode='real', error_code='weixin_proactive_context_stale'
            )
        self._latest_context_token = context_token
        self._latest_context_received_at = received_at
        try:
            response = await self.api.send_text(credentials,recipient=credentials.owner_user_id,
                text=message.text,context_token=context_token,
                client_id='loverghost-'+hashlib.sha256(idempotency_key.encode()).hexdigest()[:32])
            return DeliveryResult(status='sent',mode='real',provider_message_id=str(response.get('message_id','')) or None)
        except WeixinSendRejected as exc:
            if str(exc) == 'weixin_send_rejected_-2':
                self._latest_context_token = None
                self._latest_context_received_at = None
                try:
                    _save_context_token(self.credentials_path, None)
                except WeixinError:
                    LOGGER.warning('weixin_context_cache_clear_failed')
            return DeliveryResult(status='failed',mode='real',error_code=str(exc))
        except WeixinError:
            return DeliveryResult(status='unknown',mode='real',error_code='proactive_outcome_unknown')

    async def _poll_loop(self) -> None:
        credentials = self.credentials
        if credentials is None:
            return
        cursor = _load_cursor(self.credentials_path)
        failures = 0
        try:
            try:
                await self.api.notify_start(credentials)
            except WeixinError:
                LOGGER.warning("weixin_notify_start_failed")
            while not self._stop.is_set():
                try:
                    response = await self.api.get_updates(credentials, get_updates_buf=cursor)
                    error_code = response.get("errcode", response.get("ret"))
                    if error_code is not None and type(error_code) is not int:
                        raise WeixinError("weixin_poll_invalid_response")
                    if error_code is not None and error_code != 0:
                        if error_code == STALE_TOKEN_ERRCODE:
                            LOGGER.error("weixin_token_expired_relogin_required")
                            self.connected = False
                            return
                        raise WeixinError("weixin_poll_rejected")
                    if not any(
                        key in response
                        for key in ("msgs", "get_updates_buf", "sync_buf", "longpolling_timeout_ms")
                    ):
                        raise WeixinError("weixin_poll_invalid_response")
                    self.connected = True
                    failures = 0
                    messages = response.get("msgs") or []
                    if not isinstance(messages, list):
                        raise WeixinError("weixin_poll_invalid_response")
                    for provider_message in messages:
                        if isinstance(provider_message, dict):
                            await self._handle_provider_message(provider_message)
                    next_cursor = response.get("get_updates_buf")
                    if next_cursor is not None and not isinstance(next_cursor, str):
                        raise WeixinError("weixin_poll_invalid_response")
                    if isinstance(next_cursor, str) and next_cursor:
                        cursor = next_cursor
                        _save_cursor(self.credentials_path, cursor)
                    if not messages:
                        await asyncio.sleep(self.poll_interval_seconds)
                except asyncio.CancelledError:
                    raise
                except (WeixinError, OSError, ValueError) as exc:
                    self.connected = False
                    failures += 1
                    error_code = (
                        str(exc)
                        if isinstance(exc, WeixinError)
                        else "weixin_local_io_error"
                        if isinstance(exc, OSError)
                        else "weixin_invalid_provider_data"
                    )
                    LOGGER.warning(
                        "weixin_poll_failed",
                        extra={"attempt": failures, "error_code": error_code},
                    )
                    delay = 2.0 if failures < MAX_RETRIES_BEFORE_COOLDOWN else 30.0
                    await asyncio.sleep(delay)
        except asyncio.CancelledError:
            raise
        finally:
            self.connected = False

    async def _handle_provider_message(self, message: dict[str, Any]) -> None:
        credentials = self.credentials
        handler = self._on_inbound
        if credentials is None or handler is None:
            return
        sender_id = message.get("from_user_id")
        message_id = message.get("message_id")
        if (
            message.get("group_id")
            or not isinstance(sender_id, str)
            or sender_id != credentials.owner_user_id
            or not isinstance(message_id, (str, int))
            or not str(message_id).strip()
        ):
            return
        text = _message_text(message)
        if not text or len(text) > 16_000:
            return
        occurred_at = message.get("create_time_ms")
        if isinstance(occurred_at, (int, float)) and occurred_at > 0:
            timestamp = datetime.fromtimestamp(occurred_at / 1000, tz=timezone.utc)
        else:
            timestamp = datetime.now(timezone.utc)
        event_id = _provider_event_id(sender_id, str(message_id))
        context_token = message.get("context_token")
        if not isinstance(context_token, str) or not context_token.strip() or len(context_token) > 4096:
            context_token = None
        self._latest_context_token = context_token
        received_at = time.time()
        self._latest_context_received_at = received_at if context_token is not None else None
        try:
            _save_context_token(
                self.credentials_path, context_token, received_at=received_at
            )
        except WeixinError:
            LOGGER.warning("weixin_context_cache_failed")
        self._reply_routes[event_id] = _ReplyRoute(
            recipient=sender_id,
            context_token=context_token,
        )
        try:
            await handler(
                InboundMessage(
                    channel="personal_wechat",
                    provider_event_id=event_id,
                    conversation_ref=OWNER_CONVERSATION_ID,
                    sender_ref="owner",
                    occurred_at=timestamp,
                    text=text,
                )
            )
        finally:
            self._reply_routes.pop(event_id, None)

    def has_proactive_context(self) -> bool:
        """Whether a real owner-issued context token exists for a proactive attempt."""
        context_record = None
        if self._latest_context_token is not None:
            context_record = (self._latest_context_token, self._latest_context_received_at)
        if context_record is None:
            try:
                context_record = _load_context_token(self.credentials_path)
            except WeixinError:
                return False
        if context_record is None:
            return False
        token, received_at = context_record
        age_seconds = time.time() - received_at if received_at is not None else float("inf")
        return bool(token and age_seconds >= 0)

    def has_fresh_proactive_context(self) -> bool:
        """Legacy short-window check for non-follow-up notifications."""
        context_record = None
        if self._latest_context_token is not None:
            context_record = (self._latest_context_token, self._latest_context_received_at)
        if context_record is None:
            try:
                context_record = _load_context_token(self.credentials_path)
            except WeixinError:
                return False
        if context_record is None:
            return False
        token, received_at = context_record
        if not token or received_at is None:
            return False
        age_seconds = time.time() - received_at
        return 0 <= age_seconds <= 90


async def login_weixin(
    credentials_path: str | Path | None = None,
    *,
    api: WeixinApi | None = None,
    display_qr: Callable[[str], None] | None = None,
    prompt_verify_code: Callable[[], str] | None = None,
    timeout_seconds: int = 300,
) -> WeixinCredentials:
    transport = api or WeixinApi()
    challenge = await transport.start_login()
    if display_qr is None:
        raise ValueError("a local QR display callback is required")
    display_qr(challenge.display_url)
    deadline = time.monotonic() + timeout_seconds
    base_url = QR_API_BASE_URL
    verify_code: str | None = None
    while time.monotonic() < deadline:
        try:
            result = await transport.poll_login(
                challenge,
                base_url=base_url,
                verify_code=verify_code,
            )
        except WeixinError as exc:
            if str(exc) == "weixin_transport_error":
                await asyncio.sleep(1)
                continue
            raise
        verify_code = None
        if result.status == "confirmed" and result.credentials is not None:
            save_credentials(credentials_path or default_credentials_path(), result.credentials)
            return result.credentials
        if result.status == "scaned_but_redirect":
            base_url = result.next_base_url or base_url
        elif result.status == "need_verifycode":
            if prompt_verify_code is None:
                raise WeixinError("weixin_login_requires_phone_verification")
            verify_code = prompt_verify_code()
            if not verify_code.isdigit() or not 4 <= len(verify_code) <= 8:
                raise WeixinError("weixin_login_invalid_phone_verification")
        elif result.status in {"expired", "verify_code_blocked"}:
            raise WeixinError("weixin_qr_expired_generate_new_qr")
        elif result.status == "binded_redirect":
            raise WeixinError("weixin_bot_already_bound_elsewhere")
        else:
            await asyncio.sleep(1)
    raise WeixinError("weixin_login_timed_out")
