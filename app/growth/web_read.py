from __future__ import annotations

import hashlib
import http.client
import html.parser
import ipaddress
import json
import re
import socket
import ssl
from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable, Mapping
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit


class PublicReadError(ValueError):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ReadResult:
    url: str
    title: str
    excerpt: str
    content_sha256: str
    published_date: str | None = None


@dataclass(frozen=True)
class _Response:
    status: int
    headers: Mapping[str, str]
    body: bytes


def _resolve_addresses(host: str) -> list[str]:
    try:
        literal = ipaddress.ip_address(host)
        return [str(literal)]
    except ValueError:
        pass
    try:
        results = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise PublicReadError("dns_resolution_failed") from exc
    return sorted({result[4][0] for result in results})


def _safe_url(raw_url: str) -> tuple[str, str]:
    if len(raw_url) > 2048 or any(ord(char) < 0x20 for char in raw_url):
        raise PublicReadError("invalid_url")
    try:
        parsed = urlsplit(raw_url)
        port = parsed.port
    except ValueError as exc:
        raise PublicReadError("invalid_url") from exc
    if parsed.scheme.lower() != "https" or parsed.username or parsed.password:
        raise PublicReadError("https_required")
    if port not in (None, 443) or not parsed.hostname:
        raise PublicReadError("invalid_host_or_port")
    try:
        host = parsed.hostname.encode("idna").decode("ascii").lower().rstrip(".")
    except UnicodeError as exc:
        raise PublicReadError("invalid_host") from exc
    if not host or host.endswith((".localhost", ".local", ".internal", ".test", ".invalid")):
        raise PublicReadError("non_public_host")
    try:
        literal_address = ipaddress.ip_address(host)
    except ValueError:
        literal_address = None
    if isinstance(literal_address, ipaddress.IPv6Address):
        raise PublicReadError("ipv6_literal_rejected")
    try:
        query_items = parse_qsl(parsed.query, keep_blank_values=True, max_num_fields=100)
    except ValueError as exc:
        raise PublicReadError("invalid_query") from exc
    for key, _ in query_items:
        if re.search(r"(token|secret|password|passwd|api[-_]?key|signature|authorization|cookie)", key, re.I):
            raise PublicReadError("credential_query_rejected")
    path = parsed.path or "/"
    host_part = f"[{host}]" if ":" in host else host
    safe_url = urlunsplit(("https", host_part, path, parsed.query, ""))
    return safe_url, host


def _public_ip(address: str) -> bool:
    try:
        parsed = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    return parsed.is_global and not (
        parsed.is_private or parsed.is_loopback or parsed.is_link_local
        or parsed.is_multicast or parsed.is_reserved or parsed.is_unspecified
    )


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, address: str, timeout: float) -> None:
        super().__init__(host, 443, timeout=timeout, context=ssl.create_default_context())
        self._pinned_address = address

    def connect(self) -> None:
        raw = socket.create_connection((self._pinned_address, self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


def _https_get_pinned(
    url: str,
    host: str,
    address: str,
    *,
    timeout_seconds: int,
    max_response_bytes: int,
) -> _Response:
    parsed = urlsplit(url)
    target = parsed.path or "/"
    if parsed.query:
        target += "?" + parsed.query
    connection = _PinnedHTTPSConnection(host, address, timeout_seconds)
    try:
        connection.request(
            "GET",
            target,
            headers={
                "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9",
                "Accept-Encoding": "identity",
                "Connection": "close",
                "User-Agent": "LoverGhostPublicReader/1.0",
            },
        )
        response = connection.getresponse()
        content_length = response.getheader("Content-Length")
        if content_length:
            try:
                declared_length = int(content_length)
            except ValueError as exc:
                raise PublicReadError("invalid_content_length") from exc
            if declared_length > max_response_bytes:
                raise PublicReadError("response_too_large")
        encoding = (response.getheader("Content-Encoding") or "identity").lower()
        if encoding not in {"", "identity"}:
            raise PublicReadError("compressed_response_rejected")
        body = response.read(max_response_bytes + 1)
        if len(body) > max_response_bytes:
            raise PublicReadError("response_too_large")
        return _Response(response.status, dict(response.getheaders()), body)
    except (TimeoutError, socket.timeout) as exc:
        raise PublicReadError("request_timeout") from exc
    except OSError as exc:
        raise PublicReadError("network_error") from exc
    finally:
        connection.close()


class _ReadableHTML(html.parser.HTMLParser):
    _OMIT = {"script", "style", "noscript", "svg", "iframe", "object", "template"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self.published_values: list[str] = []
        self._jsonld_parts: list[list[str]] = []
        self._title_depth = 0
        self._omit_stack: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key.lower(): value for key, value in attrs if value is not None}
        if tag == "meta":
            key = (values.get("property") or values.get("name") or values.get("itemprop") or "").lower()
            if key in {
                "article:published_time", "datepublished", "date", "pubdate",
                "publish-date", "dc.date.issued", "parsely-pub-date",
            }:
                value = values.get("content")
                if value:
                    self.published_values.append(value.strip())
        if tag == "time" and values.get("itemprop", "").lower() == "datepublished":
            value = values.get("datetime")
            if value:
                self.published_values.append(value.strip())
        if tag == "script" and values.get("type", "").split(";", 1)[0].strip().lower() == "application/ld+json":
            self._jsonld_parts.append([])
        if tag == "title":
            self._title_depth += 1
        if tag in self._OMIT:
            self._omit_stack.append(tag)
        if tag in {"p", "div", "br", "li", "h1", "h2", "h3", "tr"} and not self._omit_stack:
            self.text_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._jsonld_parts:
            raw = "".join(self._jsonld_parts.pop())
            try:
                payload = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                payload = None

            def collect_published(value: object) -> None:
                if isinstance(value, dict):
                    published = value.get("datePublished")
                    if isinstance(published, str):
                        self.published_values.append(published.strip())
                    for nested in value.values():
                        if isinstance(nested, (dict, list)):
                            collect_published(nested)
                elif isinstance(value, list):
                    for nested in value:
                        collect_published(nested)

            collect_published(payload)
        if tag == "title" and self._title_depth:
            self._title_depth -= 1
        if tag in self._omit_stack:
            index = len(self._omit_stack) - 1 - self._omit_stack[::-1].index(tag)
            del self._omit_stack[index:]
        if tag in {"p", "div", "li", "h1", "h2", "h3", "tr"} and not self._omit_stack:
            self.text_parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._jsonld_parts:
            self._jsonld_parts[-1].append(data)
        if self._title_depth:
            self.title_parts.append(data)
        if not self._omit_stack:
            self.text_parts.append(data)


def _decode(body: bytes, content_type: str) -> str:
    match = re.search(r"charset\s*=\s*['\"]?([a-zA-Z0-9._-]+)", content_type, re.I)
    encoding = match.group(1) if match else "utf-8"
    try:
        return body.decode(encoding, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def _normalize_published_date(values: list[str]) -> str | None:
    for raw in values:
        candidate = raw.strip()
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", candidate):
                return date.fromisoformat(candidate).isoformat()
            parsed = datetime.fromisoformat(candidate.replace("Z", "+00:00"))
            return parsed.date().isoformat()
        except ValueError:
            continue
    return None


def _extract(body: bytes, content_type: str, host: str) -> tuple[str, str, str | None]:
    text = _decode(body, content_type)
    media_type = content_type.split(";", 1)[0].strip().lower()
    if media_type in {"text/html", "application/xhtml+xml"}:
        parser = _ReadableHTML()
        parser.feed(text)
        title = " ".join(" ".join(parser.title_parts).split())
        readable = " ".join(" ".join(parser.text_parts).split())
        published_date = _normalize_published_date(parser.published_values)
    else:
        title = ""
        readable = " ".join(text.split())
        published_date = None
    title = title[:300] or host[:300]
    excerpt = "".join(char for char in readable if char in "\n\t" or ord(char) >= 32).strip()[:12_000]
    return title, excerpt, published_date


def read_public_url(
    raw_url: str,
    *,
    timeout_seconds: int = 8,
    max_response_bytes: int = 524_288,
    max_redirects: int = 3,
    resolver: Callable[[str], list[str]] = _resolve_addresses,
    requester: Callable[..., _Response] = _https_get_pinned,
) -> ReadResult:
    if timeout_seconds < 1 or max_response_bytes < 1 or max_redirects < 0:
        raise PublicReadError("invalid_reader_limits")
    url = raw_url
    for redirect_count in range(max_redirects + 1):
        url, host = _safe_url(url)
        addresses = resolver(host)
        if not addresses or any(not _public_ip(address) for address in addresses):
            raise PublicReadError("non_public_address")
        response = requester(
            url,
            host,
            addresses[0],
            timeout_seconds=timeout_seconds,
            max_response_bytes=max_response_bytes,
        )
        if len(response.body) > max_response_bytes:
            raise PublicReadError("response_too_large")
        headers = {key.lower(): value for key, value in response.headers.items()}
        if response.status in {301, 302, 303, 307, 308}:
            location = headers.get("location")
            if not location or redirect_count >= max_redirects:
                raise PublicReadError("redirect_limit")
            url = urljoin(url, location)
            continue
        if response.status < 200 or response.status >= 300:
            raise PublicReadError("http_status")
        content_type = headers.get("content-type", "").lower()
        media_type = content_type.split(";", 1)[0].strip()
        if media_type not in {"text/html", "application/xhtml+xml", "text/plain", "application/json"} and not (
            media_type.startswith("application/") and media_type.endswith("+json")
        ):
            raise PublicReadError("unsupported_content_type")
        title, excerpt, published_date = _extract(response.body, content_type, host)
        if not excerpt:
            raise PublicReadError("empty_text_content")
        digest = hashlib.sha256(response.body).hexdigest()
        final = urlsplit(url)
        redacted_query = urlencode([(key, "[redacted]") for key, _ in parse_qsl(final.query, keep_blank_values=True)])
        display_url = urlunsplit((final.scheme, final.netloc, final.path, redacted_query, ""))
        return ReadResult(display_url, title, excerpt, digest, published_date)
    raise PublicReadError("redirect_limit")
