from __future__ import annotations

from typing import Any, List, Optional


class SupersliceError(Exception):
    """Base class for every error this library raises."""

    def __init__(
        self,
        message: str,
        *,
        status: Optional[int] = None,
        code: Optional[str] = None,
        title: Optional[str] = None,
        errors: Optional[List[Any]] = None,
        retry_after: Optional[float] = None,
        body: Any = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.title = title
        self.errors = errors
        self.retry_after = retry_after
        self.body = body


class AuthenticationError(SupersliceError):
    """401"""


class PermissionError(SupersliceError):  # noqa: A001 - mirrors the API's 403 family
    """403"""


class NotFoundError(SupersliceError):
    """404"""


class ConflictError(SupersliceError):
    """409"""


class RateLimitError(SupersliceError):
    """429"""


class InvalidRequestError(SupersliceError):
    """400 and 413"""


class PlanLimitError(SupersliceError):
    """402"""


class RetiredError(SupersliceError):
    """410: the slicer version named, or every version the organisation picked, has retired. Pick a newer version."""


class ServerError(SupersliceError):
    """5xx"""


class APIConnectionError(SupersliceError):
    """The request never got a response."""


class APITimeoutError(APIConnectionError):
    """The request, or a wait() call, ran out of time."""


class SignatureVerificationError(SupersliceError):
    """A webhook signature did not verify."""


_BY_STATUS = {
    400: InvalidRequestError,
    401: AuthenticationError,
    402: PlanLimitError,
    403: PermissionError,
    404: NotFoundError,
    409: ConflictError,
    410: RetiredError,
    413: InvalidRequestError,
    429: RateLimitError,
}


def error_for(status: int, body: Any, retry_after: Optional[float]) -> SupersliceError:
    cls = _BY_STATUS.get(status) or (ServerError if status >= 500 else SupersliceError)
    d = body if isinstance(body, dict) else {}
    title = d.get("title") if isinstance(d.get("title"), str) else None
    code = d.get("code") if isinstance(d.get("code"), str) else None
    errors = d.get("errors") if isinstance(d.get("errors"), list) else None
    msg = f"{title or 'HTTP ' + str(status)}" + (f" ({code})" if code else "")
    return cls(msg, status=status, code=code, title=title, errors=errors, retry_after=retry_after, body=body)
