from __future__ import annotations

from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field
from app.memory.store import utc_text


class Drives(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    curiosity: float = Field(default=0.2,ge=0,le=1)
    social: float = Field(default=0.15,ge=0,le=1)
    goal: float = Field(default=0.0,ge=0,le=1)
    learning: float = Field(default=0.1,ge=0,le=1)
    reflection: float = Field(default=0.1,ge=0,le=1)
    energy: float = Field(default=1.0,ge=0,le=1)


def advance_drives(connection, *, now: datetime, novelty: int, open_count: int) -> Drives:
    row = connection.execute('SELECT * FROM cognitive_drives WHERE id=1').fetchone()
    state = Drives() if row is None else Drives.model_validate({k:row[k] for k in Drives.model_fields})
    hours = 0.0 if row is None else max(0.0,min(24.0,(now-datetime.fromisoformat(row['updated_at'])).total_seconds()/3600))
    # Silence is not negative feedback and never accumulates social pressure.
    state.social = max(0.15,state.social-hours*0.01)
    state.curiosity = min(0.8,state.curiosity+min(novelty,8)*0.04)
    state.goal = min(0.8,open_count*0.1)
    state.learning = min(0.8,state.learning+min(novelty,8)*0.02)
    state.reflection = min(0.8,state.reflection+hours*0.01) if open_count else 0.1
    state.energy = min(1.0,state.energy+hours*0.1)
    return state


def save_drives(connection, state: Drives, *, now: datetime) -> None:
    values = state.model_dump()
    connection.execute('INSERT OR REPLACE INTO cognitive_drives VALUES (1,?,?,?,?,?,?,?)',
                       (*values.values(),utc_text(now)))
