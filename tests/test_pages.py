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
    assert "መለያ ይሰርዙ" in page  # the app's button, word for word
    assert "reminders" in page


def test_the_homepage_says_what_the_app_is_and_links_the_other_pages(
    client: TestClient,
) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    page = response.text
    assert "Ethiopian Orthodox Tewahedo" in page
    assert "የኢትዮጵያ ኦርቶዶክስ ተዋሕዶ" in page
    assert 'href="/privacy"' in page
    assert 'href="/account-deletion"' in page
    assert "OpenStreetMap contributors" in page


def test_the_privacy_policy_covers_every_kind_of_data_in_both_languages(
    client: TestClient,
) -> None:
    response = client.get("/privacy")
    assert response.status_code == 200
    page = response.text
    for title in [
        "Location",
        "Reminders and settings",
        "Your account",
        "Maps and directions",
        "Church suggestions",
        "Feedback",
        "Counting app users",
        "Keeping accounts safe",
        "Crash reports",
        "Deleting your data",
    ]:
        assert f"<h2>{title}</h2>" in page
    for title in ["አካባቢ", "መለያዎ", "አስተያየት", "የተጠቃሚዎች ቁጥር", "የብልሽት ሪፖርቶች", "መረጃዎን መሰረዝ"]:
        assert f"<h2>{title}</h2>" in page
    assert "Last updated:" in page
    assert "about 100 metres" in page
    assert "church suggestions, feedback and sign-ins" in page  # what Delete account removes


def test_the_pages_give_the_support_address_only_when_it_is_set(
    client: TestClient, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "support_email", None)
    assert "mailto:" not in client.get("/privacy").text
    monkeypatch.setattr(settings, "support_email", "help@example.com")
    for path in ["/", "/privacy", "/account-deletion"]:
        assert 'href="mailto:help@example.com"' in client.get(path).text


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
