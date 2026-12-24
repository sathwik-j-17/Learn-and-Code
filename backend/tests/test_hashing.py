from app.domain.hashing import canonicalize_url, content_hash, is_http_url


def test_canonicalize_strips_tracking_params():
    url = "https://Example.com/path?utm_source=x&id=1#section"
    assert canonicalize_url(url) == "https://example.com/path?id=1"


def test_content_hash_stable():
    a = content_hash("https://x.com/a", "Title", "Body")
    b = content_hash("https://x.com/a?utm_campaign=1", "Title", "Body")
    assert a == b


def test_http_url_allowlist():
    assert is_http_url("https://example.com/a")
    assert is_http_url("http://example.com/a")
    assert not is_http_url("javascript:alert(1)")
    assert not is_http_url("data:text/html,hi")
    assert not is_http_url("/relative")
