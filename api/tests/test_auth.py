"""Tests for the auth endpoints and the health probe."""


def test_healthz(client):
    """The liveness probe is usable without an account."""
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_register_returns_token(client):
    """A new account returns its profile and a token right away."""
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
    """A second registration with the same email must not create an account."""
    payload = {"email": "a@b.com", "password": "password123", "full_name": "A"}
    assert client.post("/api/v1/auth/register", json=payload).status_code == 201
    assert client.post("/api/v1/auth/register", json=payload).status_code == 409


def test_register_weak_password_422(client):
    """Reject a password shorter than the registration minimum."""
    r = client.post(
        "/api/v1/auth/register",
        json={"email": "a@b.com", "password": "short", "full_name": "A"},
    )
    assert r.status_code == 422


def test_login_success(client, auth_headers_factory):
    """An existing user can exchange the right password for a fresh token."""
    auth_headers_factory(email="a@b.com")
    r = client.post(
        "/api/v1/auth/login", json={"email": "a@b.com", "password": "password123"}
    )
    assert r.status_code == 200
    assert "access_token" in r.json()


def test_login_wrong_password_401(client, auth_headers_factory):
    """Knowing an account's email isn't enough to sign in."""
    auth_headers_factory(email="a@b.com")
    r = client.post(
        "/api/v1/auth/login", json={"email": "a@b.com", "password": "wrongpass1"}
    )
    assert r.status_code == 401


def test_me_requires_auth(client):
    """The current-user endpoint must not work without a token."""
    assert client.get("/api/v1/auth/me").status_code == 401


def test_me_returns_user(client, auth_headers_factory):
    """The token identifies which account profile to return."""
    h = auth_headers_factory(email="a@b.com", full_name="Ada Lovelace")
    r = client.get("/api/v1/auth/me", headers=h)
    assert r.status_code == 200
    assert r.json()["email"] == "a@b.com"
    assert r.json()["full_name"] == "Ada Lovelace"


def test_me_with_garbage_token_401(client):
    """A string that only looks like a token must not identify an account."""
    r = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert r.status_code == 401
