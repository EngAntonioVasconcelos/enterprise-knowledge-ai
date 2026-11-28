"""Business rules refused by the services, as typed exceptions.

Each type carries the HTTP status it means, so routes do not compare error
messages to decide the response. Every type that replaced a ValueError still
subclasses it, so existing callers keep working while they move over.
"""

from fastapi import Request, status
from fastapi.responses import JSONResponse


class DomainError(Exception):
    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class InvalidInputError(DomainError, ValueError):
    status_code = status.HTTP_400_BAD_REQUEST


class NotFoundError(DomainError, ValueError):
    status_code = status.HTTP_404_NOT_FOUND


class ConflictError(DomainError, ValueError):
    status_code = status.HTTP_409_CONFLICT


class ForbiddenError(DomainError, PermissionError):
    status_code = status.HTTP_403_FORBIDDEN


class UnavailableError(DomainError):
    """A dependency the request needs is not available (a model, a provider)."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE


class TooManyRequestsError(DomainError):
    """The person asked too much in a short time; retry_after is in seconds."""

    status_code = status.HTTP_429_TOO_MANY_REQUESTS

    def __init__(self, message: str, *, retry_after: int):
        super().__init__(message)
        self.retry_after = retry_after


async def domain_error_handler(request: Request, exc: DomainError) -> JSONResponse:
    detail = exc.message if exc.message.endswith(".") else exc.message + "."
    retry_after = getattr(exc, "retry_after", None)
    headers = {"Retry-After": str(retry_after)} if retry_after else None

    return JSONResponse(status_code=exc.status_code, content={"detail": detail}, headers=headers)
