from conftest import PASSWORD, bearer

EMAIL = "abebe@example.com"


def change(client, token, current=PASSWORD, new="new-password-2"):
    return client.post(
        "/auth/change-password",
        headers=bearer(token),
        json={"current_password": current, "new_password": new},
    )


def delete_account(client, token, password=PASSWORD):
    return client.post(
        "/auth/delete-account", headers=bearer(token), json={"password": password}
    )


def test_change_password_needs_sign_in(client):
    response = client.post(
        "/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "new-password-2"},
    )
    assert response.status_code == 401


def test_change_password_with_wrong_current_password_is_400(client, sign_up):
    token = sign_up()
    response = change(client, token, current="wrong-password")
    assert response.status_code == 400
    assert response.json()["detail"] == "The current password is wrong."


def test_change_password_with_short_new_password_is_422(client, sign_up):
    token = sign_up()
    assert change(client, token, new="short").status_code == 422


def test_change_password_keeps_this_device_and_ends_the_others(
    client, outbox, sign_up, sign_in
):
    phone_1 = sign_up()
    phone_2 = sign_in()

    assert change(client, phone_1).status_code == 204
    assert outbox.kinds(EMAIL)[-1] == "changed"
    assert client.get("/auth/me", headers=bearer(phone_1)).status_code == 200
    assert client.get("/auth/me", headers=bearer(phone_2)).status_code == 401
    sign_in(password="new-password-2")


def test_delete_account_needs_the_password(client, sign_up):
    token = sign_up()
    response = delete_account(client, token, password="wrong-password")
    assert response.status_code == 400
    assert client.get("/auth/me", headers=bearer(token)).status_code == 200


def test_delete_account_removes_the_account(client, sign_up):
    token = sign_up()
    assert delete_account(client, token).status_code == 204
    assert client.get("/auth/me", headers=bearer(token)).status_code == 401
    assert client.post(
        "/auth/sign-in", json={"email": EMAIL, "password": PASSWORD}
    ).status_code == 401
