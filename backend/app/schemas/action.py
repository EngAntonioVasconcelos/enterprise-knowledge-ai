import uuid
from datetime import datetime

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ActionProposalResponse(BaseModel):
    """An action offered under an answer, waiting for the person's yes."""

    id: uuid.UUID
    kind: str
    # What will happen, in the person's language.
    preview: str
    expires_at: datetime
    # For an e-mail: the editable draft and the person's own address.
    draft: "EmailDraft | None" = None

    model_config = ConfigDict(extra="forbid", from_attributes=True)


class EmailDraft(BaseModel):
    # The person's own address, the first recipient of every draft.
    recipient: str
    recipients: list[str] = []
    subject: str
    body: str
    # The platform may send it (otherwise only the person's e-mail program).
    can_send: bool = False
    # Other recipients and a rewrite for a purpose (Phase 2d).
    can_compose: bool = False

    model_config = ConfigDict(extra="forbid")


# Recipients are addresses the person typed or ids of members they chose;
# never anything the model wrote.
Recipients = list[str]


class ActionConfirm(BaseModel):
    """The person's edits of an e-mail draft; nothing for other actions."""

    subject: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=20000)
    recipients: Recipients | None = Field(default=None, max_length=10)
    # eka: the platform sends it; mailto: the person's own e-mail program.
    via: Literal["eka", "mailto"] = "eka"
    # The person's yes to sending outside the organization.
    external_ok: bool = False

    model_config = ConfigDict(extra="forbid")


class EmailCompose(BaseModel):
    """Ask the agent to write the e-mail for a purpose (Phase 2d)."""

    recipients: Recipients = Field(min_length=1, max_length=10)
    objective: str = Field(default="", max_length=500)
    tone: Literal["formal", "neutral", "friendly"] = "neutral"
    language: Literal["pt", "en", "fr"] | None = None

    model_config = ConfigDict(extra="forbid")


class EmailCheck(BaseModel):
    """Check a draft the person edited, without the model."""

    recipients: Recipients = Field(min_length=1, max_length=10)
    subject: str = Field(max_length=200)
    body: str = Field(max_length=20000)
    objective: str = Field(default="", max_length=500)

    model_config = ConfigDict(extra="forbid")


class EmailRecipientReview(BaseModel):
    address: str
    name: str | None = None
    # self, member or external.
    kind: str
    # Sources of the e-mail this colleague may not open.
    missing_sources: int = 0
    data_allowed: bool = True
    # Why the platform would not send to it: no_access,
    # domain_not_allowed or viewer. Null: it may.
    blocked: str | None = None

    model_config = ConfigDict(extra="forbid", from_attributes=True)


class EmailReview(BaseModel):
    """The draft and what the platform found before it is sent."""

    recipients: list[EmailRecipientReview]
    subject: str
    body: str
    # Numbers found nowhere in the answer, its sources, rows or the objective.
    unsupported_numbers: list[str] = []
    # Someone outside the organization: the person must say yes.
    needs_external_ok: bool = False
    can_send: bool = False
    prompt_id: str | None = None

    model_config = ConfigDict(extra="forbid", from_attributes=True)


class ActionResponse(BaseModel):
    """What became of an action: done, failed, cancelled or expired."""

    id: uuid.UUID
    kind: str
    status: str
    preview: str
    # The private report, once saved.
    result_upload_id: uuid.UUID | None = None
    error: str | None = None

    model_config = ConfigDict(extra="forbid", from_attributes=True)


ActionProposalResponse.model_rebuild()
