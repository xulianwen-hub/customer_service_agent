"""Password hashing and verification using Argon2."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()
_dummy_hash: str | None = None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_dummy_password(password: str) -> None:
    """Spend password-verification time even when an account is absent.

    This keeps failed-login timing closer to a real password check without
    exposing whether an email address is registered.
    """
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = hash_password("shopcare-timing-only-password")
    verify_password(password, _dummy_hash)
