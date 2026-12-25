from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

from app.core.config import get_settings

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_LENGTH = 64


def hash_password(password: str) -> str:
    """Hash a password using scrypt and a fresh per-password salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=_SCRYPT_LENGTH
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_encode(salt)}${_encode(digest)}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, n, r, p, salt_text, expected_text = encoded.split("$", 5)
        if scheme != "scrypt":
            return False
        salt = _decode(salt_text)
        expected = _decode(expected_text)
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected)
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, OverflowError):
        return False


def create_access_token(user_id: str, *, is_evaluation_user: bool, now: int | None = None) -> str:
    settings = get_settings()
    if not settings.auth_token_secret.strip():
        raise RuntimeError("Set AUTH_TOKEN_SECRET before issuing bearer tokens.")
    issued = int(time.time() if now is None else now)
    payload = {"sub": user_id, "eval": is_evaluation_user, "iat": issued, "exp": issued + settings.auth_token_ttl_seconds}
    body = _encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signature = hmac.new(settings.auth_token_secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_encode(signature)}"


def decode_access_token(token: str, *, now: int | None = None) -> dict[str, Any] | None:
    settings = get_settings()
    if not settings.auth_token_secret.strip():
        return None
    try:
        body, signature_text = token.split(".", 1)
        expected = hmac.new(settings.auth_token_secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _decode(signature_text)):
            return None
        payload = json.loads(_decode(body))
        current = int(time.time() if now is None else now)
        if not isinstance(payload, dict) or not isinstance(payload.get("sub"), str):
            return None
        if not isinstance(payload.get("exp"), int) or payload["exp"] <= current:
            return None
        if not isinstance(payload.get("eval"), bool):
            return None
        return payload
    except (ValueError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def _encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
