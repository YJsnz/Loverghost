from __future__ import annotations

import json
import ipaddress
import os
import socket
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from app.growth.web_read import PublicReadError, _safe_url
from app.settings import Settings


BRAVE_SEARCH_URL = "https://api.search.brave.com/res/v1/web/search"


class WebSearchError(RuntimeError):
    """A sanitized search failure; never carries request, response, or key data."""

    def __init__(self, code: str, *, uncertain: bool) -> None:
        super().__init__(code)
        self.code = code
        self.uncertain = uncertain


@dataclass(frozen=True)
class SearchHit:
    title: str
    url: str


@dataclass(frozen=True)
class _HTTPResponse:
    status: int
    body: bytes


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def _urlopen_response(
    request: Request, timeout: float, max_response_bytes: int
) -> _HTTPResponse:
    opener = build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:
            return _HTTPResponse(response.status, response.read(max_response_bytes + 1))
    except HTTPError as exc:
        try:
            body = exc.read(max_response_bytes + 1)
        except OSError:
            body = b""
        return _HTTPResponse(exc.code, body)
    except (TimeoutError, socket.timeout, URLError, OSError) as exc:
        raise WebSearchError("web_search_transport_error", uncertain=True) from None


class BraveWebSearchProvider:
    provider = "brave"
    model_id = "web-search"

    def __init__(
        self,
        *,
        api_key: str,
        timeout_seconds: int = 8,
        max_response_bytes: int = 131_072,
        transport=_urlopen_response,
        url_validator=_safe_url,
    ) -> None:
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("BRAVE_SEARCH_API_KEY must be configured")
        if timeout_seconds < 1 or max_response_bytes < 1_024:
            raise ValueError("invalid web search limits")
        self._api_key = api_key.strip()
        self.timeout_seconds = timeout_seconds
        self.max_response_bytes = max_response_bytes
        self._transport = transport
        self._url_validator = url_validator

    def search(self, query: str, *, max_results: int = 3) -> list[SearchHit]:
        if not isinstance(query, str) or not query.strip() or len(query) > 500:
            raise ValueError("invalid_web_search_query")
        if len(query.split()) > 75:
            raise ValueError("invalid_web_search_query")
        if type(max_results) is not int or not 1 <= max_results <= 3:
            raise ValueError("invalid_web_search_result_limit")

        params = urlencode(
            {
                "q": query.strip(),
                "count": max_results,
                "country": "CN",
                "search_lang": "zh-hans",
                "safesearch": 2,
            }
        )
        request = Request(
            f"{BRAVE_SEARCH_URL}?{params}",
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": self._api_key,
            },
            method="GET",
        )
        try:
            response = self._transport(
                request, self.timeout_seconds, self.max_response_bytes
            )
        except WebSearchError:
            raise
        except Exception:
            raise WebSearchError("web_search_transport_error", uncertain=True) from None

        if response.status in {301, 302, 303, 307, 308}:
            raise WebSearchError("web_search_redirect_rejected", uncertain=False)
        if response.status in {401, 403}:
            raise WebSearchError("web_search_auth_failed", uncertain=False)
        if response.status == 429:
            raise WebSearchError("web_search_rate_limited", uncertain=False)
        if response.status >= 500:
            raise WebSearchError("web_search_upstream_error", uncertain=True)
        if response.status != 200:
            raise WebSearchError("web_search_request_rejected", uncertain=False)
        if len(response.body) > self.max_response_bytes:
            raise WebSearchError("web_search_response_too_large", uncertain=True)
        try:
            payload = json.loads(response.body)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise WebSearchError("web_search_invalid_response", uncertain=True) from None
        if not isinstance(payload, dict):
            raise WebSearchError("web_search_invalid_response", uncertain=True)
        web = payload.get("web")
        results = web.get("results") if isinstance(web, dict) else None
        if not isinstance(results, list):
            raise WebSearchError("web_search_invalid_response", uncertain=True)

        hits: list[SearchHit] = []
        seen: set[str] = set()
        for item in results:
            if not isinstance(item, dict):
                continue
            title = item.get("title")
            raw_url = item.get("url")
            if not isinstance(title, str) or not isinstance(raw_url, str):
                continue
            title = " ".join("".join(char for char in title if ord(char) >= 32).split())[:300]
            if not title:
                continue
            try:
                safe_url = safe_search_url(raw_url, url_validator=self._url_validator)
            except PublicReadError:
                continue
            if safe_url in seen:
                continue
            seen.add(safe_url)
            hits.append(SearchHit(title=title, url=safe_url))
            if len(hits) >= max_results:
                break
        return hits


def web_search_ready(settings: Settings) -> bool:
    return settings.web_search.enabled and bool(
        os.environ.get("BRAVE_SEARCH_API_KEY", "").strip()
    )


def _candidate_host_allowed(host: str) -> bool:
    normalized = host.lower().rstrip(".")
    if normalized == "localhost" or normalized.endswith(
        (".localhost", ".local", ".internal", ".test", ".invalid")
    ):
        return False
    try:
        address = ipaddress.ip_address(normalized)
    except ValueError:
        return True
    return address.is_global


def safe_search_url(raw_url: str, *, url_validator=_safe_url) -> str:
    safe_url, host = url_validator(raw_url)
    if not _candidate_host_allowed(host):
        raise PublicReadError("non_public_host")
    return safe_url


def create_web_search_provider(settings: Settings) -> BraveWebSearchProvider | None:
    api_key = os.environ.get("BRAVE_SEARCH_API_KEY", "")
    if not settings.web_search.enabled or not api_key.strip():
        return None
    return BraveWebSearchProvider(
        api_key=api_key,
        timeout_seconds=settings.web_search.timeout_seconds,
        max_response_bytes=settings.web_search.max_response_bytes,
    )
