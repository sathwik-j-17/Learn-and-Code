import hashlib
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "gclid",
    "ref",
}


def is_http_url(url: str) -> bool:
    """True only for absolute http(s) URLs. javascript:/data:/file: are rejected."""
    parsed = urlparse(url.strip())
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def canonicalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k.lower() not in TRACKING_PARAMS
    ]
    clean = parsed._replace(
        scheme=parsed.scheme.lower(),
        netloc=parsed.netloc.lower(),
        query=urlencode(query),
        fragment="",
    )
    return urlunparse(clean)


def content_hash(url: str, title: str, extracted_content: str) -> str:
    canonical = canonicalize_url(url)
    payload = f"{canonical}\n{title.strip().lower()}\n{extracted_content.strip()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
