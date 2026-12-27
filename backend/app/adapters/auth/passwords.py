"""Argon2id password hashing. Never store or log plaintext passwords."""

from argon2 import PasswordHasher as Argon2Hasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = Argon2Hasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


class Argon2PasswordHasher:
    def hash(self, password: str) -> str:
        return hash_password(password)

    def verify(self, stored_hash: str, password: str) -> bool:
        return verify_password(stored_hash, password)
