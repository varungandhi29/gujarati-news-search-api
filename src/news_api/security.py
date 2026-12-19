"""Password hashing, JWT issuance/verification, and role definitions."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

import jwt

from .config import Settings
from .errors import ForbiddenError, UnauthorizedError

PBKDF2_ITERATIONS = 120_000


@dataclass(frozen=True)
class AuthenticatedUser:
    user_id: int
    username: str
    full_name: str
    role: str


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return (
        f"pbkdf2_sha256${PBKDF2_ITERATIONS}$"
        f"{base64.b64encode(salt).decode('ascii')}$"
        f"{base64.b64encode(digest).decode('ascii')}"
    )


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, iters_str, salt_b64, digest_b64 = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iters = int(iters_str)
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(digest_b64.encode("ascii"))
    except Exception:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
    return hmac.compare_digest(actual, expected)


def create_access_token(user: AuthenticatedUser, settings: Settings) -> tuple[str, int]:
    expires_seconds = settings.jwt_expire_minutes * 60
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user.user_id),
        "username": user.username,
        "full_name": user.full_name,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_seconds)).timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)
    return token, expires_seconds


def decode_access_token(token: str, settings: Settings) -> AuthenticatedUser:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
        return AuthenticatedUser(
            user_id=int(payload["sub"]),
            username=str(payload["username"]),
            full_name=str(payload.get("full_name", payload["username"])),
            role=str(payload["role"]),
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Access token has expired.", code="TOKEN_EXPIRED") from exc
    except Exception as exc:
        raise UnauthorizedError("Invalid access token.", code="INVALID_TOKEN") from exc


def require_roles(user: AuthenticatedUser, allowed_roles: Iterable[str]) -> None:
    if user.role not in set(allowed_roles):
        raise ForbiddenError(
            f"Role '{user.role}' is not permitted to perform this action.",
            details={"required_roles": sorted(set(allowed_roles))},
        )
