from mekuteriya_backend import keep_awake
from mekuteriya_backend.config import settings


def test_no_knocking_off_render(monkeypatch):
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    assert keep_awake.own_health_url() is None


def test_on_render_it_knocks_on_its_own_health(monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://mekuteriya-api.onrender.com/")
    monkeypatch.setattr(settings, "keep_awake", True)
    assert keep_awake.own_health_url() == "https://mekuteriya-api.onrender.com/health"


def test_keep_awake_false_turns_it_off(monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://mekuteriya-api.onrender.com")
    monkeypatch.setattr(settings, "keep_awake", False)
    assert keep_awake.own_health_url() is None


def test_only_https_addresses(monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "http://example.com")
    monkeypatch.setattr(settings, "keep_awake", True)
    assert keep_awake.own_health_url() is None


def test_a_failed_knock_does_not_stop_the_server(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise OSError("no network")

    monkeypatch.setattr(keep_awake.urllib.request, "urlopen", refuse)
    keep_awake.knock("https://mekuteriya-api.onrender.com/health")  # no exception
