import uuid
from datetime import datetime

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
    recipient: str
    subject: str
    body: str

    model_config = ConfigDict(extra="forbid")


class ActionConfirm(BaseModel):
    """The person's edits of an e-mail draft; nothing for other actions.
    There is no recipient here: it is always the person's own address."""

    subject: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=20000)

    model_config = ConfigDict(extra="forbid")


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
