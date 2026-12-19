"""HMAC-signed keyset cursor encoding/decoding and safe FTS5 query sanitization."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from dataclasses import dataclass
from typing import Any

from .errors import BadRequestError, InvalidCursorError

_FTS_TOKEN_RE = re.compile(r"[\w\u0A80-\u0AFF]+", re.UNICODE)


@dataclass(frozen=True)
class CursorPayload:
    sort_by: str
    sort_dir: str
    sort_value: Any
    last_id: int


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode((text + padding).encode("ascii"))


def _sign(body_b64: str, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), body_b64.encode("ascii"), hashlib.sha256).digest()
    return _b64encode(digest[:16])


def encode_cursor(payload: CursorPayload, secret: str) -> str:
    data = {
        "sb": payload.sort_by,
        "sd": payload.sort_dir,
        "sv": payload.sort_value,
        "id": payload.last_id,
    }
    body_b64 = _b64encode(json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    sig = _sign(body_b64, secret)
    return f"{body_b64}.{sig}"


def decode_cursor(cursor: str, *, expected_sort_by: str, expected_sort_dir: str, secret: str) -> CursorPayload:
    parts = cursor.split(".")
    if len(parts) != 2:
        raise InvalidCursorError("Cursor format is invalid.")
    body_b64, provided_sig = parts
    expected_sig = _sign(body_b64, secret)
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise InvalidCursorError("Cursor signature verification failed.")

    try:
        parsed = json.loads(_b64decode(body_b64).decode("utf-8"))
        sort_by = str(parsed["sb"])
        sort_dir = str(parsed["sd"])
        sort_value = parsed["sv"]
        last_id = int(parsed["id"])
    except Exception as exc:
        raise InvalidCursorError("Cursor payload could not be decoded.") from exc

    if sort_by != expected_sort_by or sort_dir != expected_sort_dir:
        raise InvalidCursorError(
            "Cursor does not match the requested sort_by/sort_dir parameters.",
            details={"expected_sort_by": expected_sort_by, "expected_sort_dir": expected_sort_dir},
        )
    return CursorPayload(sort_by=sort_by, sort_dir=sort_dir, sort_value=sort_value, last_id=last_id)


def sanitize_fts_query(raw_query: str) -> str:
    """Convert arbitrary Gujarati/English user input into a safe FTS5 MATCH expression."""
    tokens = _FTS_TOKEN_RE.findall(raw_query.strip())
    if not tokens:
        raise BadRequestError(
            "Search query must contain at least one word or number.",
            code="INVALID_SEARCH_QUERY",
        )
    # Exact token matching avoids expensive wildcard expansion on 100k+ row corpora.
    escaped = [f'"{tok}"' for tok in tokens[:8]]
    return " AND ".join(escaped)
