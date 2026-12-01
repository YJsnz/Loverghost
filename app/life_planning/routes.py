from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import socket
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, Literal
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.memory.store import utc_text
from app.settings import Settings


AMAP_DRIVING_URL = "https://restapi.amap.com/v5/direction/driving"
AMAP_TRANSIT_URL = "https://restapi.amap.com/v5/direction/transit/integrated"
MAX_DURATION_SECONDS = 30 * 24 * 60 * 60
MAX_DISTANCE_METERS = 10_000_000
_COORDINATE_PAIR = re.compile(
    r"(-?(?:\d{1,3})(?:\.\d{1,6})?),(-?(?:\d{1,2})(?:\.\d{1,6})?)\Z"
)
_SAFE_ERROR = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")


class CommuteError(RuntimeError):
    """A sanitized route failure; never includes coordinates, URL, body or API key."""

    def __init__(self, code: str) -> None:
        if not _SAFE_ERROR.fullmatch(code):
            code = "route_provider_error"
        super().__init__(code)
        self.code = code


class RouteRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    mode: Literal["driving", "transit"]
    origin: str = Field(min_length=3, max_length=32)
    destination: str = Field(min_length=3, max_length=32)
    city1: str | None = Field(default=None, min_length=1, max_length=20)
    city2: str | None = Field(default=None, min_length=1, max_length=20)
    departure_at: str | None = Field(default=None, max_length=64)

    @field_validator("origin", "destination")
    @classmethod
    def validate_coordinate_pair(cls, value: str) -> str:
        match = _COORDINATE_PAIR.fullmatch(value)
        if match is None:
            raise ValueError("coordinates must be longitude,latitude with at most 6 decimals")
        longitude, latitude = (float(part) for part in match.groups())
        if not -180 <= longitude <= 180 or not -90 <= latitude <= 90:
            raise ValueError("coordinate is out of range")
        return value

    @field_validator("city1", "city2")
    @classmethod
    def validate_city_code(cls, value: str | None) -> str | None:
        if value is not None and re.fullmatch(r"[A-Za-z0-9_-]{1,20}", value) is None:
            raise ValueError("city must be a safe city code")
        return value

    @field_validator("departure_at")
    @classmethod
    def validate_departure_time(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("departure_at must be an ISO timestamp") from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("departure_at must include an explicit offset")
        return value

    @model_validator(mode="after")
    def validate_mode_fields(self) -> RouteRequest:
        if self.mode == "transit" and (self.city1 is None or self.city2 is None):
            raise ValueError("transit routes require both city codes")
        if self.mode == "driving" and (self.city1 is not None or self.city2 is not None):
            raise ValueError("city codes only apply to transit routes")
        return self


class RouteEstimate(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    provider: Literal["amap_v5"]
    mode: Literal["driving", "transit"]
    duration_seconds: int = Field(ge=1, le=MAX_DURATION_SECONDS)
    distance_meters: int | None = Field(default=None, ge=0, le=MAX_DISTANCE_METERS)
    queried_at: datetime
    expires_at: datetime
    cache_hit: bool


@dataclass(frozen=True)
class RouteHTTPResponse:
    status_code: int
    body: bytes


RouteTransport = Callable[[Request, float, int], RouteHTTPResponse]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def _urlopen_route(request: Request, timeout: float, max_bytes: int) -> RouteHTTPResponse:
    opener = build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:
            return RouteHTTPResponse(response.status, response.read(max_bytes + 1))
    except HTTPError as exc:
        try:
            body = exc.read(max_bytes + 1)
        except OSError:
            body = b""
        return RouteHTTPResponse(exc.code, body)
    except (TimeoutError, socket.timeout, URLError, OSError):
        raise CommuteError("route_transport_error") from None


def _aware_timestamp(value: datetime, field: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return value.astimezone(timezone.utc)


def _route_hash(request: RouteRequest, api_key: str) -> str:
    payload = json.dumps(
        request.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hmac.new(api_key.encode("utf-8"), payload, hashlib.sha256).hexdigest()


def _parse_integer(value: object, *, code: str, maximum: int) -> int:
    if type(value) is int:
        parsed = value
    elif isinstance(value, str) and re.fullmatch(r"[0-9]{1,10}", value):
        parsed = int(value)
    else:
        raise CommuteError(code)
    if not 0 <= parsed <= maximum:
        raise CommuteError(code)
    return parsed


class AMapRouteProvider:
    provider = "amap_v5"

    def __init__(
        self,
        *,
        api_key: str | None,
        enabled: bool,
        timeout_seconds: int = 8,
        max_response_bytes: int = 131_072,
        cache_ttl_seconds: int = 900,
        max_queries_daily: int = 5,
        max_queries_monthly: int = 50,
        timezone_name: str = "Asia/Shanghai",
        transport: RouteTransport | None = None,
    ) -> None:
        if not 1 <= timeout_seconds <= 30:
            raise ValueError("invalid route timeout")
        if not 1_024 <= max_response_bytes <= 524_288:
            raise ValueError("invalid route response limit")
        if not 60 <= cache_ttl_seconds <= 3_600:
            raise ValueError("invalid route cache lifetime")
        if not 0 <= max_queries_daily <= 20 or not 0 <= max_queries_monthly <= 500:
            raise ValueError("invalid commute query budget")
        ZoneInfo(timezone_name)
        self._api_key = api_key.strip() if isinstance(api_key, str) else ""
        self.enabled = enabled
        self.timeout_seconds = timeout_seconds
        self.max_response_bytes = max_response_bytes
        self.cache_ttl_seconds = cache_ttl_seconds
        self.max_queries_daily = max_queries_daily
        self.max_queries_monthly = max_queries_monthly
        self.timezone_name = timezone_name
        self._transport = transport or _urlopen_route

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        transport: RouteTransport | None = None,
        api_key: str | None = None,
    ) -> AMapRouteProvider:
        return cls(
            api_key=api_key if api_key is not None else os.environ.get("AMAP_WEB_SERVICE_KEY"),
            enabled=settings.commute.enabled,
            timeout_seconds=settings.commute.timeout_seconds,
            max_response_bytes=settings.commute.max_response_bytes,
            cache_ttl_seconds=settings.commute.cache_ttl_seconds,
            max_queries_daily=settings.commute.max_queries_daily,
            max_queries_monthly=settings.commute.max_queries_monthly,
            timezone_name=settings.identity.timezone,
            transport=transport,
        )

    def _request(self, route: RouteRequest) -> Request:
        parameters: dict[str, str] = {
            "key": self._api_key,
            "origin": route.origin,
            "destination": route.destination,
            "show_fields": "cost",
        }
        if route.mode == "driving":
            url = AMAP_DRIVING_URL
            parameters["strategy"] = "32"
        else:
            url = AMAP_TRANSIT_URL
            parameters.update(
                {"city1": route.city1 or "", "city2": route.city2 or "", "strategy": "8",
                 "AlternativeRoute": "3"}
            )
            if route.departure_at:
                departure = datetime.fromisoformat(route.departure_at)
                parameters["date"] = departure.date().isoformat()
                parameters["time"] = f"{departure.hour}-{departure.minute:02d}"
        return Request(
            f"{url}?{urlencode(parameters)}",
            headers={"Accept": "application/json"},
            method="GET",
        )

    def _parse(self, body: bytes, *, mode: Literal["driving", "transit"]) -> tuple[int, int | None]:
        try:
            response = json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise CommuteError("route_invalid_response") from None
        if not isinstance(response, dict):
            raise CommuteError("route_invalid_response")
        if response.get("status") != "1" or response.get("infocode") != "10000":
            raise CommuteError("route_provider_rejected")
        route = response.get("route")
        if not isinstance(route, dict):
            raise CommuteError("route_not_found")
        route_options = route.get("paths" if mode == "driving" else "transits")
        if not isinstance(route_options, list) or not route_options or not isinstance(route_options[0], dict):
            raise CommuteError("route_not_found")
        option = route_options[0]
        cost = option.get("cost")
        if not isinstance(cost, dict):
            raise CommuteError("route_duration_missing")
        duration = _parse_integer(
            cost.get("duration"), code="route_duration_invalid", maximum=MAX_DURATION_SECONDS
        )
        if duration < 1:
            raise CommuteError("route_duration_invalid")
        distance_value = option.get("distance")
        distance = None
        if distance_value is not None:
            distance = _parse_integer(
                distance_value, code="route_distance_invalid", maximum=MAX_DISTANCE_METERS
            )
        return duration, distance

    def estimate(
        self,
        connection: sqlite3.Connection,
        request: RouteRequest,
        *,
        now: datetime,
        user_authorized: bool,
    ) -> RouteEstimate:
        # Route lookups perform network I/O. Keep them outside a caller-owned
        # transaction, and reserve each provider request in a short write lock
        # so concurrent callers cannot race past the daily/monthly limits.
        if connection.in_transaction:
            raise CommuteError("route_transaction_active")
        if type(user_authorized) is not bool or not user_authorized:
            raise CommuteError("location_consent_required")
        if not self.enabled:
            raise CommuteError("commute_disabled")
        if not self._api_key:
            raise CommuteError("amap_key_missing")
        now_utc = _aware_timestamp(now, "now")
        cache_key = _route_hash(request, self._api_key)
        connection.execute(
            "DELETE FROM route_estimate_cache WHERE expires_at<=?", (utc_text(now_utc),)
        )
        cached = connection.execute(
            "SELECT mode,duration_seconds,distance_meters,provider,queried_at,expires_at "
            "FROM route_estimate_cache WHERE route_hash=?",
            (cache_key,),
        ).fetchone()
        if cached is not None:
            expires_at = datetime.fromisoformat(cached["expires_at"])
            if expires_at > now_utc:
                return RouteEstimate(
                    provider=cached["provider"], mode=cached["mode"],
                    duration_seconds=cached["duration_seconds"],
                    distance_meters=cached["distance_meters"],
                    queried_at=datetime.fromisoformat(cached["queried_at"]),
                    expires_at=expires_at,
                    cache_hit=True,
                )
            connection.execute(
                "DELETE FROM route_estimate_cache WHERE route_hash=?", (cache_key,)
            )

        http_request = self._request(request)
        request_id = str(uuid4())
        local_now = now_utc.astimezone(ZoneInfo(self.timezone_name))
        local_day_start = datetime.combine(
            local_now.date(), datetime.min.time(), tzinfo=local_now.tzinfo
        )
        local_month_start = local_day_start.replace(day=1)
        day_start_text = utc_text(local_day_start)
        month_start_text = utc_text(local_month_start)
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "DELETE FROM route_request_ledger WHERE attempted_at<?", (month_start_text,)
            )
            daily_count = connection.execute(
                "SELECT COUNT(*) FROM route_request_ledger WHERE attempted_at>=?",
                (day_start_text,),
            ).fetchone()[0]
            monthly_count = connection.execute(
                "SELECT COUNT(*) FROM route_request_ledger WHERE attempted_at>=?",
                (month_start_text,),
            ).fetchone()[0]
            if daily_count >= self.max_queries_daily:
                raise CommuteError("daily_route_limit")
            if monthly_count >= self.max_queries_monthly:
                raise CommuteError("monthly_route_limit")
            connection.execute(
                "INSERT INTO route_request_ledger(id,route_hash,mode,status,attempted_at) "
                "VALUES (?,?,?,'pending',?)",
                (request_id, cache_key, request.mode, utc_text(now_utc)),
            )
            connection.commit()
        except CommuteError:
            if connection.in_transaction:
                connection.rollback()
            raise
        except sqlite3.Error:
            if connection.in_transaction:
                connection.rollback()
            raise CommuteError("route_budget_unavailable") from None
        try:
            response = self._transport(
                http_request, self.timeout_seconds, self.max_response_bytes
            )
            if not isinstance(response, RouteHTTPResponse):
                raise CommuteError("route_invalid_response")
            if 300 <= response.status_code < 400:
                raise CommuteError("route_redirect_rejected")
            if response.status_code != 200:
                raise CommuteError("route_http_error")
            if not isinstance(response.body, bytes) or len(response.body) > self.max_response_bytes:
                raise CommuteError("route_response_too_large")
            duration, distance = self._parse(response.body, mode=request.mode)
        except CommuteError as exc:
            connection.execute(
                "UPDATE route_request_ledger SET status='failed',error_code=? WHERE id=?",
                (exc.code, request_id),
            )
            raise
        except Exception:
            connection.execute(
                "UPDATE route_request_ledger SET status='failed',error_code='route_transport_error' "
                "WHERE id=?",
                (request_id,),
            )
            raise CommuteError("route_transport_error") from None
        connection.execute(
            "UPDATE route_request_ledger SET status='success' WHERE id=?", (request_id,)
        )
        expires_at = now_utc + timedelta(seconds=self.cache_ttl_seconds)
        connection.execute(
            "INSERT INTO route_estimate_cache(route_hash,mode,duration_seconds,distance_meters,"
            "provider,queried_at,expires_at) VALUES (?,?,?,?,?,?,?) "
            "ON CONFLICT(route_hash) DO UPDATE SET mode=excluded.mode,"
            "duration_seconds=excluded.duration_seconds,distance_meters=excluded.distance_meters,"
            "provider=excluded.provider,queried_at=excluded.queried_at,expires_at=excluded.expires_at",
            (
                cache_key,
                request.mode,
                duration,
                distance,
                self.provider,
                utc_text(now_utc),
                utc_text(expires_at),
            ),
        )
        return RouteEstimate(
            provider=self.provider,
            mode=request.mode,
            duration_seconds=duration,
            distance_meters=distance,
            queried_at=now_utc,
            expires_at=expires_at,
            cache_hit=False,
        )


def create_route_provider(
    settings: Settings,
    *,
    transport: RouteTransport | None = None,
    api_key: str | None = None,
) -> AMapRouteProvider:
    return AMapRouteProvider.from_settings(settings, transport=transport, api_key=api_key)
