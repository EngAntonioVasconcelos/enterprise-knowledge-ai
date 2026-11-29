import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TaskCreate(BaseModel):
    """A question to ask again, with the schedule the person chose."""

    question: str = Field(min_length=1, max_length=500)
    language: Literal["pt", "en", "fr"] = "pt"
    frequency: Literal["daily", "weekly"]
    # 0 is Monday; only for weekly tasks.
    weekday: int | None = Field(default=None, ge=0, le=6)
    hour: int = Field(ge=0, le=23)
    # An IANA time zone, such as Europe/Lisbon.
    time_zone: str = Field(min_length=1, max_length=64)

    model_config = ConfigDict(extra="forbid")


class TaskUpdate(BaseModel):
    enabled: bool

    model_config = ConfigDict(extra="forbid")


class TaskRunResponse(BaseModel):
    id: uuid.UUID
    status: str
    answer: str
    verified: bool
    language: str
    sources: list[dict]
    data: dict | None = None
    error: str | None = None
    created_at: datetime

    model_config = ConfigDict(extra="forbid", from_attributes=True)


class LastRun(BaseModel):
    status: str
    created_at: datetime


class TaskResponse(BaseModel):
    id: uuid.UUID
    question: str
    language: str
    frequency: str
    weekday: int | None
    hour: int
    time_zone: str
    enabled: bool
    stopped_reason: str | None
    next_run_at: datetime
    last_run: LastRun | None = None

    model_config = ConfigDict(extra="forbid")


class AlertResponse(BaseModel):
    id: uuid.UUID
    kind: str
    task_id: uuid.UUID | None
    run_id: uuid.UUID | None
    # The owner's own question, to say which task; never the answer.
    question: str | None
    read: bool
    created_at: datetime

    model_config = ConfigDict(extra="forbid")


class AlertsResponse(BaseModel):
    alerts: list[AlertResponse]
    unread: int

    model_config = ConfigDict(extra="forbid")
