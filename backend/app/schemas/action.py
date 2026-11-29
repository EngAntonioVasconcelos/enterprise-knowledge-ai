import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ActionProposalResponse(BaseModel):
    """An action offered under an answer, waiting for the person's yes."""

    id: uuid.UUID
    kind: str
    # What will happen, in the person's language.
    preview: str
    expires_at: datetime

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
