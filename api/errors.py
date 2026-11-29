"""Domain errors.

Services raise these to signal *expected* failure cases. They know nothing
about HTTP — `main.py` maps each one to the right status code via an exception
handler, which keeps business logic in `services/` free of web-framework
concerns.
"""


class AppError(Exception):
    """Base class for expected domain errors. Default: something went wrong (500)."""

    status_code: int = 500

    def __init__(self, detail: str, *, headers: dict[str, str] | None = None):
        """Keep the message and any headers the API should send to the caller."""
        super().__init__(detail)
        self.detail = detail
        self.headers = headers


class BadRequestError(AppError):
    """The request is well-formed but makes no sense (400)."""

    status_code = 400


class AuthenticationError(AppError):
    """Missing/invalid credentials (401)."""

    status_code = 401

    def __init__(self, detail: str = "Could not validate credentials"):
        """Tell the caller that this endpoint expects a Bearer token."""
        super().__init__(detail, headers={"WWW-Authenticate": "Bearer"})


class PermissionDeniedError(AppError):
    """Authenticated, but not allowed to do this (403)."""

    status_code = 403


class NotFoundError(AppError):
    """The referenced entity doesn't exist (404)."""

    status_code = 404


class ConflictError(AppError):
    """The operation conflicts with current state, e.g. duplicate email (409)."""

    status_code = 409


class PayloadTooLargeError(AppError):
    """The request body is larger than the API allows (413)."""

    status_code = 413


class ServiceUnavailableError(AppError):
    """A service the API needs is unavailable (503)."""

    status_code = 503
