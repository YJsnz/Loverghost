from __future__ import annotations

import hashlib
import hmac
import secrets


PASSWORD_SALT_BYTES = 16
PASSWORD_HASH_BYTES = 32
SCRYPT_N = 1 << 14
SCRYPT_R = 8
SCRYPT_P = 1
MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_BYTES = 1024


def _password_bytes(password: str) -> bytes:
    if not isinstance(password, str):
        raise ValueError("password must be text")
    try:
        encoded = password.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("password must be valid UTF-8 text") from exc
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    if len(encoded) > MAX_PASSWORD_BYTES:
        raise ValueError("password is too long")
    return encoded


def hash_password(password: str) -> tuple[bytes, bytes]:
    """Return a fresh salt and scrypt password digest; never persist the input."""
    salt = secrets.token_bytes(PASSWORD_SALT_BYTES)
    digest = hashlib.scrypt(
        _password_bytes(password),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=PASSWORD_HASH_BYTES,
    )
    return salt, digest


def verify_password(password: str, salt: bytes, expected_digest: bytes) -> bool:
    if (
        not isinstance(salt, bytes)
        or not isinstance(expected_digest, bytes)
        or len(salt) != PASSWORD_SALT_BYTES
        or len(expected_digest) != PASSWORD_HASH_BYTES
    ):
        return False
    try:
        encoded = _password_bytes(password)
    except (AttributeError, ValueError):
        return False
    candidate = hashlib.scrypt(
        encoded,
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=PASSWORD_HASH_BYTES,
    )
    return hmac.compare_digest(candidate, expected_digest)
