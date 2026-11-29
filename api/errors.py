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
    status_code = 413


class ServiceUnavailableError(AppError):
    status_code = 503
