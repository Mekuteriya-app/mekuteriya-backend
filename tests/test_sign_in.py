from conftest import PASSWORD, bearer

EMAIL = "abebe@example.com"


def sign_in_request(client, email=EMAIL, password=PASSWORD):
    return client.post("/auth/sign-in", json={"email": email, "password": password})


def test_sign_in_returns_a_working_token(client, sign_up):
    sign_up()
    response = sign_in_request(client, email="ABEBE@example.com")
    assert response.status_code == 200
    token = response.json()["access_token"]
    me = client.get("/auth/me", headers=bearer(token))
    assert me.status_code == 200
    assert me.json()["email"] == EMAIL


def test_wrong_password_and_unknown_email_get_the_same_401(client, sign_up):
    sign_up()
    wrong_password = sign_in_request(client, password="wrong-password")
    unknown_email = sign_in_request(client, email="nobody@example.com")
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()


def test_me_without_or_with_a_bad_token_is_401(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers=bearer("not-a-token")).status_code == 401


def test_sign_out_ends_only_this_device(client, sign_up, sign_in):
    phone_1 = sign_up()
    phone_2 = sign_in()

    assert client.post("/auth/sign-out", headers=bearer(phone_1)).status_code == 204
    assert client.get("/auth/me", headers=bearer(phone_1)).status_code == 401
    assert client.get("/auth/me", headers=bearer(phone_2)).status_code == 200


def test_sign_out_everywhere_ends_all_devices(client, sign_up, sign_in):
    phone_1 = sign_up()
    phone_2 = sign_in()

    response = client.post("/auth/sign-out-everywhere", headers=bearer(phone_1))
    assert response.status_code == 204
    assert client.get("/auth/me", headers=bearer(phone_1)).status_code == 401
    assert client.get("/auth/me", headers=bearer(phone_2)).status_code == 401
