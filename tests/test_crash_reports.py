from mekuteriya_backend.crash_reports import scrub, start_crash_reports


def test_a_crash_report_carries_no_personal_data():
    event = {
        "message": "boom",
        "request": {
            "url": "https://api.example.com/churches/nearby?lat=9.01&lng=38.76",
            "method": "GET",
            "query_string": "lat=9.01&lng=38.76",
            "data": {"email": "abebe@example.com", "password": "secret-pass"},
            "headers": {"Authorization": "Bearer abc"},
            "cookies": {"a": "b"},
            "env": {"REMOTE_ADDR": "1.2.3.4"},
        },
        "user": {"ip_address": "1.2.3.4"},
    }
    scrubbed = scrub(event)
    assert scrubbed["request"] == {"url": "https://api.example.com/churches/nearby", "method": "GET"}
    assert "user" not in scrubbed
    assert scrubbed["message"] == "boom"


def test_no_reports_without_a_dsn(monkeypatch):
    from mekuteriya_backend.config import settings

    monkeypatch.setattr(settings, "sentry_dsn", None)
    assert start_crash_reports() is False
