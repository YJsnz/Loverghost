from __future__ import annotations

from datetime import datetime
from math import exp, log
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.memory.store import utc_text


Tone = Literal["neutral", "warm", "calm", "serious", "playful", "boundary"]
BASELINE = {"pleasure": 0.0, "arousal": 0.3, "dominance": 0.5}
TONE_TARGETS: dict[Tone, tuple[float, float, float]] = {
    "neutral": (0.0, 0.3, 0.5),
    "warm": (0.5, 0.35, 0.55),
    "calm": (0.2, 0.15, 0.5),
    "serious": (0.05, 0.45, 0.68),
    "playful": (0.5, 0.62, 0.5),
    "boundary": (-0.1, 0.45, 0.75),
}


class ToneUpdate(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    tone: Tone


class AffectiveState(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    pleasure: float = Field(ge=-1, le=1)
    arousal: float = Field(ge=0, le=1)
    dominance: float = Field(ge=0, le=1)
    pulse_pleasure: float = Field(ge=-0.45, le=0.45)
    pulse_arousal: float = Field(ge=-0.45, le=0.45)
    pulse_dominance: float = Field(ge=-0.45, le=0.45)
    last_tone: Tone
    last_event_id: str | None
    last_source_key: str | None = None
    revision: int = Field(ge=1)
    updated_at: datetime


def _decay(value: float, baseline: float, hours: float, half_life: float) -> float:
    return baseline + (value - baseline) * exp(-log(2) * hours / half_life)


def get_affective_state(connection, *, now: datetime) -> AffectiveState:
    row = connection.execute("SELECT * FROM affective_state WHERE id=1").fetchone()
    if row is None:
        return AffectiveState(
            pleasure=BASELINE["pleasure"],
            arousal=BASELINE["arousal"],
            dominance=BASELINE["dominance"],
            pulse_pleasure=0.0,
            pulse_arousal=0.0,
            pulse_dominance=0.0,
            last_tone="neutral",
            last_event_id=None,
            last_source_key=None,
            revision=1,
            updated_at=now,
        )

    updated_at = datetime.fromisoformat(row["updated_at"])
    hours = max(0.0, (now - updated_at).total_seconds() / 3600)
    return AffectiveState(
        pleasure=_decay(row["pleasure"], BASELINE["pleasure"], hours, 24),
        arousal=_decay(row["arousal"], BASELINE["arousal"], hours, 24),
        dominance=_decay(row["dominance"], BASELINE["dominance"], hours, 24),
        pulse_pleasure=_decay(row["pulse_pleasure"], 0.0, hours, 2),
        pulse_arousal=_decay(row["pulse_arousal"], 0.0, hours, 2),
        pulse_dominance=_decay(row["pulse_dominance"], 0.0, hours, 2),
        last_tone=row["last_tone"],
        last_event_id=row["last_event_id"],
        last_source_key=row["last_source_key"],
        revision=row["revision"],
        updated_at=updated_at,
    )


def record_tone_update(
    connection,
    *,
    event_id: str,
    update: ToneUpdate,
    now: datetime,
) -> bool:
    """Apply a bounded style cue once; caller owns the surrounding transaction."""
    inserted = connection.execute(
        "INSERT OR IGNORE INTO affective_events(event_id,created_at) VALUES (?,?)",
        (event_id, utc_text(now)),
    )
    if inserted.rowcount != 1:
        return False

    _apply_tone_update(
        connection, update=update, now=now, last_event_id=event_id,
        last_source_key=f"chat:{event_id}",
    )
    return True


def record_source_tone_update(
    connection,
    *,
    source_key: str,
    update: ToneUpdate,
    now: datetime,
) -> bool:
    """Apply a tone cue once for a confirmed non-chat source."""
    if (
        not source_key or len(source_key) > 200
        or any(ord(character) < 33 for character in source_key)
    ):
        raise ValueError("affective source key is invalid")
    inserted = connection.execute(
        "INSERT OR IGNORE INTO affective_sources(source_key,created_at) VALUES (?,?)",
        (source_key, utc_text(now)),
    )
    if inserted.rowcount != 1:
        return False
    _apply_tone_update(
        connection, update=update, now=now, last_event_id=None,
        last_source_key=source_key,
    )
    return True


def _apply_tone_update(
    connection,
    *,
    update: ToneUpdate,
    now: datetime,
    last_event_id: str | None,
    last_source_key: str,
) -> None:
    current = get_affective_state(connection, now=now)
    target = TONE_TARGETS[update.tone]
    names = ("pleasure", "arousal", "dominance")
    values = {
        name: getattr(current, name) + 0.4 * (target[index] - getattr(current, name))
        for index, name in enumerate(names)
    }
    pulse = {
        name: max(-0.45, min(0.45, values[name] - getattr(current, name)))
        for name in names
    }
    connection.execute(
        "INSERT INTO affective_state(id,pleasure,arousal,dominance,pulse_pleasure,"
        "pulse_arousal,pulse_dominance,last_tone,last_event_id,last_source_key,revision,updated_at) "
        "VALUES (1,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
        "pleasure=excluded.pleasure,arousal=excluded.arousal,dominance=excluded.dominance,"
        "pulse_pleasure=excluded.pulse_pleasure,pulse_arousal=excluded.pulse_arousal,"
        "pulse_dominance=excluded.pulse_dominance,last_tone=excluded.last_tone,"
        "last_event_id=excluded.last_event_id,last_source_key=excluded.last_source_key,"
        "revision=excluded.revision,updated_at=excluded.updated_at",
        (
            values["pleasure"], values["arousal"], values["dominance"],
            pulse["pleasure"], pulse["arousal"], pulse["dominance"], update.tone,
            last_event_id, last_source_key, current.revision + 1, utc_text(now),
        ),
    )


def tone_guidance(state: AffectiveState) -> str:
    if state.revision == 1 and state.last_event_id is None:
        return ""
    hints = []
    if state.pleasure >= 0.2:
        hints.append("语气温和亲切")
    elif state.pleasure < -0.05:
        hints.append("语气克制")
    if state.arousal >= 0.48:
        hints.append("表达稍显活泼")
    elif state.arousal <= 0.22:
        hints.append("表达沉稳简洁")
    if state.dominance >= 0.67:
        hints.append("立场清晰但不强硬")
    if not hints:
        hints.append("保持自然平稳")
    return (
        "语气连续性参考：" + "，".join(hints)
        + "。这些数值只用于表达风格，不代表真实主观情绪；不要向用户宣称自己体验了情绪。"
    )
