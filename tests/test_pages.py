from conftest import PASSWORD
from fastapi.testclient import TestClient

from mekuteriya_backend.config import settings
from mekuteriya_backend.main import app


def test_the_account_deletion_page_explains_both_languages(client: TestClient) -> None:
    response = client.get("/account-deletion")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    page = response.text
    assert "Delete account" in page
    assert "መለያ ሰርዝ" in page
    assert "reminders" in page


def test_account_answers_are_never_cached(client: TestClient, sign_up) -> None:
    sign_up()
    response = client.post(
        "/auth/sign-in", json={"email": "abebe@example.com", "password": PASSWORD}
    )
    assert response.headers["Cache-Control"] == "private, no-store"


def test_the_api_pages_follow_the_api_docs_setting() -> None:
    # Off unless API_DOCS=true (production leaves it unset).
    assert (app.docs_url is None) == (not settings.api_docs)
    assert (app.openapi_url is None) == (not settings.api_docs)
