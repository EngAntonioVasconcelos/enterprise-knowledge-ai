import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


# A plain domain such as partner.pt: letters, digits, hyphens and dots.
DOMAIN = re.compile(r"(?=.{3,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


class OrganizationCreate(BaseModel):
    name: str = Field(
        min_length=2,
        max_length=150,
    )
    slug: str = Field(
        min_length=2,
        max_length=100,
    )

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        if isinstance(value, str):
            value = value.strip()

        return value

    @field_validator("slug", mode="before")
    @classmethod
    def normalize_slug(cls, value: str) -> str:
        if isinstance(value, str):
            value = value.strip().lower()

        return value


class OrganizationResponse(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    status: str
    created_at: datetime
    # Days each person's questions are kept; 0 keeps none.
    history_retention_days: int = 90
    # Limits of the agent for one answer: model calls and tool calls.
    agent_max_steps: int = 5
    agent_max_tool_calls: int = 6
    # Domains outside the organization the platform may e-mail (Phase 2d).
    email_domains: list[str] = []

    model_config = ConfigDict(from_attributes=True)


class OrganizationListItem(OrganizationResponse):
    """An organization in the caller's list, with the caller's own role.

    The web app shows management screens (people, sources) only to owners
    and admins; the backend still checks every request.
    """

    role: str


class OrganizationUpdate(BaseModel):
    name: str | None = Field(
        default=None,
        min_length=2,
        max_length=150,
    )
    slug: str | None = Field(
        default=None,
        min_length=2,
        max_length=100,
    )
    history_retention_days: Literal[0, 30, 90, 365] | None = None
    agent_max_steps: int | None = Field(default=None, ge=1, le=8)
    agent_max_tool_calls: int | None = Field(default=None, ge=1, le=12)
    # Replaces the list; [] lets the platform e-mail nobody outside.
    email_domains: list[str] | None = Field(default=None, max_length=20)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            value = value.strip()

        return value

    @field_validator("email_domains")
    @classmethod
    def normalize_domains(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        domains = []
        for raw in value:
            domain = raw.strip().lower().lstrip("@")
            if not DOMAIN.fullmatch(domain):
                raise ValueError(f"not a domain: {raw[:60]}")
            if domain not in domains:
                domains.append(domain)
        return domains

    @field_validator("slug", mode="before")
    @classmethod
    def normalize_slug(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            value = value.strip().lower()

        return value
