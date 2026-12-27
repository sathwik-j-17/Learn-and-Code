"""Opaque refresh tokens. Only the hash is persisted."""

import hashlib
import secrets


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class Sha256RefreshTokenCodec:
    def new_token(self) -> str:
        return new_refresh_token()

    def hash_token(self, raw_token: str) -> str:
        return hash_refresh_token(raw_token)
