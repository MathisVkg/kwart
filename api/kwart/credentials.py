"""Passwords, authenticator codes, recovery codes and session tokens."""

import base64
import hashlib
import hmac
import secrets
import unicodedata
from urllib.parse import quote, urlencode

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

PASSWORD_MIN, PASSWORD_MAX = 12, 200
RECOVERY_CODES = 10
STEP = 30

_hasher = PasswordHasher()   # Argon2id, with the library's current recommended cost
_LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"   # without i, l, o, 0 and 1, easily mixed up


def _normal(password: str) -> str:
    """The same password typed on another keyboard can use other code points for the same letters."""
    return unicodedata.normalize("NFKC", password)


def password_length_ok(password: str) -> bool:
    return PASSWORD_MIN <= len(_normal(password)) <= PASSWORD_MAX


def hash_password(password: str) -> str:
    return _hasher.hash(_normal(password))


def _verify(hashed: str, value: str) -> bool:
    try:
        return _hasher.verify(hashed, value)
    except (VerificationError, InvalidHashError):
        return False


_NOBODY = _hasher.hash(secrets.token_urlsafe(16))


def verify_password(hashed: str | None, password: str) -> bool:
    """Without an account to compare with, the same work is done, so the time says nothing."""
    return _verify(hashed or _NOBODY, _normal(password)) and hashed is not None


def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def totp_uri(secret: str, email: str) -> str:
    return f"otpauth://totp/{quote(f'Kwart:{email}')}?{urlencode({'secret': secret, 'issuer': 'Kwart'})}"


def totp_code(secret: str, step: int) -> str:
    """RFC 6238: SHA-1, 6 digits, 30 seconds, what every authenticator app supports."""
    digest = hmac.digest(base64.b32decode(secret), step.to_bytes(8, "big"), "sha1")
    start = digest[-1] & 15
    return f"{(int.from_bytes(digest[start:start + 4], 'big') & 0x7FFFFFFF) % 1_000_000:06}"


def totp_step(secret: str, code: str, now: float, last_step: int) -> int | None:
    """The time step this code belongs to, or None. One step early or late is accepted, a used one never is."""
    current = int(now) // STEP
    found = None
    for step in (current - 1, current, current + 1):
        if hmac.compare_digest(totp_code(secret, step), code) and step > last_step:
            found = step
    return found


def new_recovery_codes() -> list[str]:
    def part() -> str:
        return "".join(secrets.choice(_LETTERS) for _ in range(5))

    return [f"{part()}-{part()}" for _ in range(RECOVERY_CODES)]


def _plain(code: str) -> str:
    return "".join(c for c in code.lower() if c in _LETTERS)


def hash_recovery_code(code: str) -> str:
    return _hasher.hash(_plain(code))


def verify_recovery_code(hashed: str, code: str) -> bool:
    return _verify(hashed, _plain(code))


def looks_like_recovery_code(code: str) -> bool:
    return len(_plain(code)) == 10


def new_token() -> tuple[str, bytes]:
    """A session token for the cookie, and its hash for the database: a stolen database opens no session."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()
