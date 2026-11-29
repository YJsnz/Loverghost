from __future__ import annotations

import json
from urllib.parse import parse_qs, urlsplit

import pytest

from app.cognition.web_search import (
    BRAVE_SEARCH_URL,
    BraveWebSearchProvider,
    WebSearchError,
    create_web_search_provider,
    web_search_ready,
)
from app.growth.web_read import _safe_url
from app.settings import load_settings


def _response(payload: object, *, status: int = 200):
    from app.cognition.web_search import _HTTPResponse

    return _HTTPResponse(status, json.dumps(payload).encode())


def test_brave_search_requests_only_bounded_titles_and_safe_urls() -> None:
    requests = []

    def transport(request, timeout, max_bytes):
        requests.append((request, timeout, max_bytes))
        return _response({"web": {"results": [
            {"title": "  有用的资料\n", "url": "https://example.org/a", "description": "不要送进模型"},
            {"title": "内网", "url": "https://localhost/admin"},
            {"title": "重复", "url": "https://example.org/a"},
            {"title": "第二条", "url": "https://example.net/b"},
        ]}})

    provider = BraveWebSearchProvider(
        api_key="synthetic-key", transport=transport, url_validator=_safe_url,
    )
    hits = provider.search("  合成 研究 问题  ", max_results=2)

    assert [(hit.title, hit.url) for hit in hits] == [
        ("有用的资料", "https://example.org/a"),
        ("第二条", "https://example.net/b"),
    ]
    request, timeout, max_bytes = requests[0]
    parsed = urlsplit(request.full_url)
    assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == BRAVE_SEARCH_URL
    assert parse_qs(parsed.query) == {
        "q": ["合成 研究 问题"], "count": ["2"], "country": ["CN"],
        "search_lang": ["zh-hans"], "safesearch": ["2"],
    }
    assert request.get_header("X-subscription-token") == "synthetic-key"
    assert timeout == 8
    assert max_bytes == 131_072


@pytest.mark.parametrize(("status", "code", "uncertain"), [
    (302, "web_search_redirect_rejected", False),
    (401, "web_search_auth_failed", False),
    (429, "web_search_rate_limited", False),
    (503, "web_search_upstream_error", True),
])
def test_brave_search_sanitizes_provider_errors(status, code, uncertain) -> None:
    secret_key = "synthetic-secret-key"
    private_query = "synthetic private query"
    provider = BraveWebSearchProvider(
        api_key=secret_key,
        transport=lambda *_args: _response({"message": private_query}, status=status),
    )

    with pytest.raises(WebSearchError) as caught:
        provider.search(private_query)

    assert caught.value.code == code
    assert caught.value.uncertain is uncertain
    assert secret_key not in str(caught.value)
    assert private_query not in str(caught.value)


def test_brave_search_rejects_unsafe_urls_and_oversize_or_invalid_payloads() -> None:
    provider = BraveWebSearchProvider(
        api_key="synthetic-key",
        transport=lambda *_args: _response({"web": {"results": [
            {"title": "内网", "url": "https://localhost/admin"},
            {"title": "环回地址", "url": "https://127.0.0.1/private"},
        ]}}),
    )
    assert provider.search("合成问题") == []

    oversized = BraveWebSearchProvider(
        api_key="synthetic-key", max_response_bytes=1_024,
        transport=lambda *_args: type("Response", (), {"status": 200, "body": b" " * 1025})(),
    )
    with pytest.raises(WebSearchError, match="web_search_response_too_large"):
        oversized.search("合成问题")

    invalid = BraveWebSearchProvider(
        api_key="synthetic-key",
        transport=lambda *_args: type("Response", (), {"status": 200, "body": b"not-json"})(),
    )
    with pytest.raises(WebSearchError, match="web_search_invalid_response"):
        invalid.search("合成问题")


def test_brave_search_limits_query_and_result_count() -> None:
    provider = BraveWebSearchProvider(
        api_key="synthetic-key", transport=lambda *_args: _response({"web": {"results": []}})
    )
    with pytest.raises(ValueError, match="invalid_web_search_query"):
        provider.search("x" * 501)
    with pytest.raises(ValueError, match="invalid_web_search_query"):
        provider.search(" ".join(["词"] * 76))
    with pytest.raises(ValueError, match="invalid_web_search_result_limit"):
        provider.search("合成问题", max_results=4)


def test_search_factory_requires_explicit_enablement_and_key(monkeypatch) -> None:
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    monkeypatch.delenv("LIFEAGENT_WEB_SEARCH_ENABLED", raising=False)
    settings = load_settings()
    assert settings.web_search.enabled is False
    assert web_search_ready(settings) is False
    assert create_web_search_provider(settings) is None

    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "synthetic-key")
    assert web_search_ready(settings) is False
    assert create_web_search_provider(settings) is None

    enabled = settings.model_copy(update={
        "web_search": settings.web_search.model_copy(update={"enabled": True})
    })
    assert web_search_ready(enabled) is True
    assert create_web_search_provider(enabled) is not None


def test_key_configuration_script_prompts_securely_without_network_calls() -> None:
    from pathlib import Path

    script = Path(__file__).resolve().parents[2] / "scripts" / "configure-brave-search.ps1"
    source = script.read_text(encoding="utf-8")
    assert "Read-Host '请输入已有的 Brave Search API Key' -AsSecureString" in source
    assert "SetEnvironmentVariable('BRAVE_SEARCH_API_KEY', $plainKey, 'User')" in source
    assert "Invoke-RestMethod" not in source
    assert "Invoke-WebRequest" not in source
