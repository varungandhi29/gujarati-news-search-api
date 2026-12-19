"""Uniform API error classes and JSON envelope builders."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class ApiError(Exception):
    """Structured HTTP error rendered through a single consistent error format."""

    code: str = "INTERNAL_ERROR"
    status_code: int = 500

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: Any = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details

    def to_envelope(self, request_id: str) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "details": self.details,
                "request_id": request_id,
                "timestamp": utc_now_iso(),
            }
        }


class BadRequestError(ApiError):
    code = "BAD_REQUEST"
    status_code = 400


class InvalidCursorError(ApiError):
    code = "INVALID_CURSOR"
    status_code = 400


class UnauthorizedError(ApiError):
    code = "UNAUTHORIZED"
    status_code = 401


class ForbiddenError(ApiError):
    code = "FORBIDDEN"
    status_code = 403


class NotFoundError(ApiError):
    code = "NOT_FOUND"
    status_code = 404


class ConflictError(ApiError):
    code = "CONFLICT"
    status_code = 409
