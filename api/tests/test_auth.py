"""Tests for the auth endpoints and the health probe."""


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_register_returns_token(client):
    r = client.post(
        "/api/v1/auth/register",
        json={"email": "a@b.com", "password": "password123", "full_name": "A B"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "a@b.com"
    assert body["full_name"] == "A B"
    assert body["access_token"]
    assert body["token_type"] == "bearer"


def test_register_duplicate_email_409(client):
    payload = {"email": "a@b.com", "password": "password123", "full_name": "A"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    assert client.post("/api/v1/auth/register", json=payload).status_code == 409


def test_register_weak_password_422(client):
    r = client.post(
        "/api/v1/auth/register",
        json={"email": "a@b.com", "password": "short", "full_name": "A"},
    )
    assert r.status_code == 422


def test_login_success(client, auth_headers_factory):
    auth_headers_factory(email="a@b.com")
    r = client.post(
        "/api/v1/auth/login", json={"email": "a@b.com", "password": "password123"}
    )
    assert r.status_code == 200
    assert "access_token" in r.json()


def test_login_wrong_password_401(client, auth_headers_factory):
    auth_headers_factory(email="a@b.com")
    r = client.post(
        "/api/v1/auth/login", json={"email": "a@b.com", "password": "wrongpass1"}
    )
    assert r.status_code == 401


def test_me_requires_auth(client):
    assert client.get("/api/v1/auth/me").status_code == 401


def test_me_returns_user(client, auth_headers_factory):
    h = auth_headers_factory(email="a@b.com", full_name="Ada Lovelace")
    r = client.get("/api/v1/auth/me", headers=h)
    assert r.status_code == 200
    assert r.json()["email"] == "a@b.com"
    assert r.json()["full_name"] == "Ada Lovelace"


def test_me_with_garbage_token_401(client):
    r = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert r.status_code == 401
