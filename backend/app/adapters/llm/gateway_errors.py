"""Separate account-level exhaustion from transient throttling."""

import httpx


class GatewayCreditsExhausted(RuntimeError):
    """The gateway or upstream provider needs a billing change before retrying."""


def check_credits(response: httpx.Response) -> None:
    if response.status_code not in (402, 429):
        return
    try:
        body = response.json()
    except ValueError:
        return
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict) and error.get("code") in (
        "credit_balance_exhausted", "insufficient_quota"
    ):
        raise GatewayCreditsExhausted("Gateway or provider credits exhausted")
