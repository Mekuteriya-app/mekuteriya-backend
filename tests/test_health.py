from sqlalchemy.exc import OperationalError

from mekuteriya_backend.database import get_db
from mekuteriya_backend.main import app


def test_health_is_ok_when_the_database_answers(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


class _DatabaseDown:
    def execute(self, *args, **kwargs):
        raise OperationalError("SELECT 1", {}, Exception("connection refused"))


def test_health_is_503_when_the_database_is_down(client):
    app.dependency_overrides[get_db] = lambda: _DatabaseDown()
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "database unavailable"}


def test_too_many_sign_ins_at_once_ask_to_try_again(client, monkeypatch):
    from mekuteriya_backend import auth
    from mekuteriya_backend.security import ServerBusy

    def busy(*args):
        raise ServerBusy

    monkeypatch.setattr(auth, "verify_and_upgrade_password", busy)
    response = client.post("/auth/sign-in", json={"email": "a@example.com", "password": "x" * 10})
    assert response.status_code == 503
    assert response.headers["retry-after"] == "5"
