"""Tests for team creation, listing, and owner-only membership management."""


def test_create_team_makes_creator_owner(client, auth_headers_factory):
    h = auth_headers_factory(email="owner@example.com")
    r = client.post("/api/v1/teams", json={"name": "Work", "description": "d"}, headers=h)
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "Work"
    assert body["member_count"] == 1
    owner_id = client.get("/api/v1/auth/me", headers=h).json()["id"]
    assert body["owner_id"] == owner_id


def test_create_team_requires_auth(client):
    assert client.post("/api/v1/teams", json={"name": "X"}).status_code == 401


def test_duplicate_team_name_for_same_owner_409(client, auth_headers_factory):
    h = auth_headers_factory()
    assert client.post("/api/v1/teams", json={"name": "Work"}, headers=h).status_code == 201
    assert client.post("/api/v1/teams", json={"name": "Work"}, headers=h).status_code == 409


def test_list_teams_returns_only_yours(client, auth_headers_factory):
    a = auth_headers_factory(email="a@example.com")
    b = auth_headers_factory(email="b@example.com")
    client.post("/api/v1/teams", json={"name": "A-Team"}, headers=a)
    client.post("/api/v1/teams", json={"name": "B-Team"}, headers=b)

    r = client.get("/api/v1/teams", headers=a)
    assert r.status_code == 200
    assert [t["name"] for t in r.json()] == ["A-Team"]


def test_team_detail_includes_members(client, auth_headers_factory):
    h = auth_headers_factory(email="owner@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=h).json()
    r = client.get(f"/api/v1/teams/{team['id']}", headers=h)
    assert r.status_code == 200
    assert r.json()["member_count"] == 1
    assert r.json()["members"][0]["role"] == "owner"


def test_non_member_cannot_view_team(client, auth_headers_factory):
    h = auth_headers_factory(email="owner@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=h).json()
    stranger = auth_headers_factory(email="stranger@example.com")
    assert client.get(f"/api/v1/teams/{team['id']}", headers=stranger).status_code == 403


def test_non_owner_cannot_add_member(client, auth_headers_factory):
    owner = auth_headers_factory(email="owner@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=owner).json()
    other = auth_headers_factory(email="other@example.com")
    r = client.post(
        f"/api/v1/teams/{team['id']}/members", json={"email": "other@example.com"}, headers=other
    )
    assert r.status_code == 403


def test_owner_adds_member(client, auth_headers_factory):
    owner = auth_headers_factory(email="owner@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=owner).json()
    auth_headers_factory(email="teammate@example.com")  # target must exist

    r = client.post(
        f"/api/v1/teams/{team['id']}/members", json={"email": "teammate@example.com"}, headers=owner
    )
    assert r.status_code == 201
    assert r.json()["email"] == "teammate@example.com"
    assert r.json()["role"] == "member"


def test_add_unknown_member_404(client, auth_headers_factory):
    owner = auth_headers_factory(email="owner@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=owner).json()
    r = client.post(
        f"/api/v1/teams/{team['id']}/members", json={"email": "ghost@example.com"}, headers=owner
    )
    assert r.status_code == 404


def test_add_member_twice_409(client, auth_headers_factory):
    owner = auth_headers_factory(email="owner@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=owner).json()
    auth_headers_factory(email="teammate@example.com")
    payload = {"email": "teammate@example.com"}
    assert client.post(f"/api/v1/teams/{team['id']}/members", json=payload, headers=owner).status_code == 201
    assert client.post(f"/api/v1/teams/{team['id']}/members", json=payload, headers=owner).status_code == 409


def test_cannot_remove_owner(client, auth_headers_factory):
    owner = auth_headers_factory(email="owner@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=owner).json()
    owner_id = client.get("/api/v1/auth/me", headers=owner).json()["id"]
    r = client.delete(f"/api/v1/teams/{team['id']}/members/{owner_id}", headers=owner)
    assert r.status_code == 400


def test_owner_removes_member(client, auth_headers_factory):
    owner = auth_headers_factory(email="owner@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=owner).json()
    mate = auth_headers_factory(email="mate@example.com")
    client.post(f"/api/v1/teams/{team['id']}/members", json={"email": "mate@example.com"}, headers=owner)
    mate_id = client.get("/api/v1/auth/me", headers=mate).json()["id"]

    r = client.delete(f"/api/v1/teams/{team['id']}/members/{mate_id}", headers=owner)
    assert r.status_code == 204
    # Mate is no longer listed.
    detail = client.get(f"/api/v1/teams/{team['id']}", headers=owner).json()
    assert all(m["id"] != mate_id for m in detail["members"])
