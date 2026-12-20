from mekuteriya_backend.body_limit import MAX_BODY_BYTES

SIGN_IN = "/auth/sign-in"


def test_a_too_big_body_is_refused_before_it_is_read(client):
    big = b'{"email": "a@example.com", "password": "' + b"x" * MAX_BODY_BYTES + b'"}'
    response = client.post(SIGN_IN, content=big, headers={"Content-Type": "application/json"})
    assert response.status_code == 413
    assert response.json() == {"detail": "Request too large."}


def test_a_big_body_sent_in_pieces_is_refused_too(client):
    # No Content-Length: the server counts the pieces as they come.
    def pieces():
        for _ in range(5):
            yield b"x" * (MAX_BODY_BYTES // 4)

    response = client.post(SIGN_IN, content=pieces(), headers={"Content-Type": "application/json"})
    assert response.status_code == 413


def test_normal_requests_are_not_affected(client):
    response = client.post(SIGN_IN, json={"email": "nobody@example.com", "password": "wrong-pass-1"})
    assert response.status_code == 401
