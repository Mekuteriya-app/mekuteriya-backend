from mekuteriya_backend.config import settings


def _preflight(client, origin):
    return client.options(
        "/health",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )


def test_browser_pages_are_allowed_only_when_set(client):
    from_laptop = _preflight(client, "http://localhost:51234")
    from_elsewhere = _preflight(client, "https://evil.example")
    assert "access-control-allow-origin" not in from_elsewhere.headers
    if settings.cors_origin_regex:
        allowed = from_laptop.headers["access-control-allow-origin"]
        assert allowed == "http://localhost:51234"
    else:
        assert "access-control-allow-origin" not in from_laptop.headers
