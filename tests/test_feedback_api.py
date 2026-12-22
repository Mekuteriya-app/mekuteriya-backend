from conftest import PASSWORD, bearer
from sqlalchemy import select

from mekuteriya_backend.models import Feedback

FEEDBACK = {"kind": "idea", "message": "  Please add the Amharic hymns  ", "language": "en",
            "app_version": "1.0.0", "platform": "android"}


def test_a_guest_sends_feedback(client, db):
    response = client.post("/feedback", json=FEEDBACK | {"email": "guest@example.com"})
    assert response.status_code == 201
    saved = db.scalar(select(Feedback))
    assert str(saved.id) == response.json()["id"]
    assert saved.user_id is None
    assert (saved.kind, saved.language) == ("idea", "en")
    assert saved.message == "Please add the Amharic hymns"  # spaces around it dropped
    assert (saved.email, saved.app_version, saved.platform) == ("guest@example.com", "1.0.0", "android")
    assert saved.created_at is not None


def test_a_guest_needs_no_email_and_an_empty_one_is_none(client, db):
    assert client.post("/feedback", json=FEEDBACK).status_code == 201
    assert client.post("/feedback", json=FEEDBACK | {"email": ""}).status_code == 201
    assert db.scalars(select(Feedback.email)).all() == [None, None]


def test_a_signed_in_user_is_saved_with_it_and_no_email(client, sign_up, db):
    token = sign_up()
    me = client.get("/auth/me", headers=bearer(token)).json()
    body = FEEDBACK | {"kind": "problem", "language": "am", "email": "other@example.com"}
    assert client.post("/feedback", json=body, headers=bearer(token)).status_code == 201
    saved = db.scalar(select(Feedback))
    assert str(saved.user_id) == me["id"]
    assert saved.email is None  # the account says who sent it


def test_a_token_that_is_not_valid_is_refused_not_saved_as_a_guest(client, db):
    response = client.post("/feedback", json=FEEDBACK, headers=bearer("not-a-token"))
    assert response.status_code == 401
    assert db.scalar(select(Feedback)) is None


def test_feedback_is_checked(client):
    for bad in [
        FEEDBACK | {"kind": "praise"},
        FEEDBACK | {"message": "   "},  # spaces are not a message
        FEEDBACK | {"message": "x" * 2001},
        FEEDBACK | {"language": "fr"},
        FEEDBACK | {"email": "not-an-email"},
        FEEDBACK | {"app_version": "1.0 <script>"},
        FEEDBACK | {"platform": "Android 14"},
        {k: v for k, v in FEEDBACK.items() if k != "message"},
    ]:
        assert client.post("/feedback", json=bad).status_code == 422, bad
    longest = FEEDBACK | {"message": "ሀ" * 2000}
    assert client.post("/feedback", json=longest).status_code == 201
    # what the app may leave out
    bare = {"kind": "other", "message": "ok", "language": "am"}
    assert client.post("/feedback", json=bare).status_code == 201


def test_a_guest_is_limited_by_address(client):
    codes = [client.post("/feedback", json=FEEDBACK).status_code for _ in range(31)]
    assert codes == [201] * 30 + [429]


def test_a_signed_in_user_is_limited_by_account(client, sign_up):
    headers = bearer(sign_up())
    codes = [client.post("/feedback", json=FEEDBACK, headers=headers).status_code for _ in range(11)]
    assert codes == [201] * 10 + [429]


def test_deleting_the_account_deletes_its_feedback(client, sign_up, db):
    token = sign_up()
    assert client.post("/feedback", json=FEEDBACK, headers=bearer(token)).status_code == 201
    assert client.post("/feedback", json=FEEDBACK).status_code == 201  # a guest's stays
    response = client.post(
        "/auth/delete-account", headers=bearer(token), json={"password": PASSWORD}
    )
    assert response.status_code == 204
    db.expire_all()
    assert db.scalars(select(Feedback.user_id)).all() == [None]


def test_flutter_platform_names_are_taken_as_flutter_spells_them(client, db):
    # defaultTargetPlatform.name: "android", "iOS", "macOS"
    for platform in ("iOS", "macOS"):
        assert client.post("/feedback", json=FEEDBACK | {"platform": platform}).status_code == 201
    assert sorted(db.scalars(select(Feedback.platform)).all()) == ["ios", "macos"]
