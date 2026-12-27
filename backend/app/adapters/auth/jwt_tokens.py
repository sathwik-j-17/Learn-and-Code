"""PyJWT access-token adapter. Algorithm is explicit: HS256 only."""

from datetime import timedelta

import jwt

from app.domain.entities import utc_now
from app.domain.user import AccessClaims

ALGORITHM = "HS256"


class JwtTokenService:
    def __init__(self, secret: str, access_ttl_minutes: int) -> None:
        self._secret = secret
        self._ttl = timedelta(minutes=access_ttl_minutes)

    def issue_access_token(self, user_id: str, role: str) -> str:
        now = utc_now()
        payload = {
            "sub": user_id,
            "role": role,
            "iat": now,
            "exp": now + self._ttl,
        }
        return jwt.encode(payload, self._secret, algorithm=ALGORITHM)

    def verify_access_token(self, token: str) -> AccessClaims | None:
        try:
            payload = jwt.decode(
                token,
                self._secret,
                algorithms=[ALGORITHM],
                options={"require": ["exp", "sub", "role"]},
            )
        except jwt.PyJWTError:
            return None
        user_id = payload.get("sub")
        role = payload.get("role")
        if not isinstance(user_id, str) or not user_id:
            return None
        if not isinstance(role, str) or not role:
            return None
        return AccessClaims(user_id=user_id, role=role)
