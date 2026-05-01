"""JWT, password hashing, and Fernet helpers.

Pure utilities — no DB access — so this module can be imported during
``database.init_db`` without circular-import risk.
"""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional

import bcrypt
from cryptography.fernet import Fernet, InvalidToken
from jose import JWTError, jwt

# ---------------------------------------------------------------------------
# Password hashing (bcrypt direct — passlib is broken on bcrypt 4.x)
# ---------------------------------------------------------------------------

_BCRYPT_MAX = 72  # bcrypt only inspects the first 72 bytes of the secret


def _prep(password: str) -> bytes:
    return password.encode("utf-8")[:_BCRYPT_MAX]


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_prep(password), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    if not plain or not hashed:
        return False
    try:
        return bcrypt.checkpw(_prep(plain), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------------------
# JWT (python-jose)
# ---------------------------------------------------------------------------

SECRET_KEY = os.environ.get("SECRET_KEY") or "insecure-dev-key-change-me-before-prod"
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES", "10080"))

UserAudience = Literal["user", "admin"]


def create_access_token(
    subject: str | int,
    audience: UserAudience,
    token_version: int = 0,
    extra: Optional[dict] = None,
    expires_delta: Optional[timedelta] = None,
) -> str:
    expires = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    payload = {
        "sub": str(subject),
        "aud": audience,
        "exp": expires,
        "iat": datetime.now(timezone.utc),
        "tv": token_version,
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, SECRET_KEY, algorithm=JWT_ALGORITHM)


def decode_token(token: str, audience: UserAudience) -> Optional[dict]:
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALGORITHM], audience=audience)
    except JWTError:
        return None


# ---------------------------------------------------------------------------
# Fernet symmetric encryption (used for storing SMTP password at rest)
# ---------------------------------------------------------------------------

_fernet: Optional[Fernet] = None


def _resolve_fernet_key() -> bytes:
    raw = os.environ.get("FERNET_KEY")
    if raw:
        return raw.encode() if isinstance(raw, str) else raw
    # Deterministic fallback derived from SECRET_KEY — usable for dev only.
    digest = hashlib.sha256(SECRET_KEY.encode()).digest()
    return base64.urlsafe_b64encode(digest)


def get_fernet() -> Fernet:
    global _fernet
    if _fernet is None:
        _fernet = Fernet(_resolve_fernet_key())
    return _fernet


def encrypt_str(plain: str) -> str:
    if not plain:
        return ""
    return get_fernet().encrypt(plain.encode()).decode()


def decrypt_str(token: str) -> str:
    if not token:
        return ""
    try:
        return get_fernet().decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return ""


# ---------------------------------------------------------------------------
# Misc helpers
# ---------------------------------------------------------------------------

def generate_session_token(nbytes: int = 24) -> str:
    return secrets.token_urlsafe(nbytes)


def generate_numeric_code(length: int = 6) -> str:
    return "".join(secrets.choice("0123456789") for _ in range(length))


_ACTIVATION_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I


def generate_activation_code(length: int = 16) -> str:
    return "".join(secrets.choice(_ACTIVATION_ALPHABET) for _ in range(length))
