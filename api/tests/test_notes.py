"""Tests for note CRUD and the sharing/access model (the heart of ADR-1)."""


def _register(client, email, full_name="User"):
    r = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123", "full_name": full_name},
    )
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_team(client, owner_headers, name="T"):
    return client.post("/api/v1/teams", json={"name": name}, headers=owner_headers).json()


# --- Creation --------------------------------------------------------------- #


def test_create_personal_note(client):
    h = _register(client, "a@b.com")
    r = client.post("/api/v1/notes", json={"title": "Mine", "content": "only me"}, headers=h)
    assert r.status_code == 201
    assert r.json()["team_id"] is None


def test_create_note_requires_auth(client):
    assert client.post("/api/v1/notes", json={"title": "X"}).status_code == 401


def test_create_team_note_requires_membership(client):
    a = _register(client, "a@b.com")
    team = _make_team(client, a)
    b = _register(client, "b@b.com")
    r = client.post(
        "/api/v1/notes", json={"title": "X", "content": "y", "team_id": team["id"]}, headers=b
    )
    assert r.status_code == 403


def test_create_team_note_unknown_team_404(client):
    a = _register(client, "a@b.com")
    r = client.post("/api/v1/notes", json={"title": "X", "content": "y", "team_id": "no-such-team"}, headers=a)
    assert r.status_code == 404


# --- Access model ----------------------------------------------------------- #


def test_team_note_visible_to_member(client):
    a = _register(client, "a@b.com")
    team = _make_team(client, a)
    b = _register(client, "b@b.com")
    client.post(f"/api/v1/teams/{team['id']}/members", json={"email": "b@b.com"}, headers=a)

    note = client.post(
        "/api/v1/notes", json={"title": "Shared", "content": "hi", "team_id": team["id"]}, headers=a
    ).json()

    r = client.get(f"/api/v1/notes/{note['id']}", headers=b)
    assert r.status_code == 200
    assert r.json()["title"] == "Shared"


def test_personal_note_hidden_from_others(client):
    a = _register(client, "a@b.com")
    b = _register(client, "b@b.com")
    note = client.post("/api/v1/notes", json={"title": "Secret", "content": "x"}, headers=a).json()
    assert client.get(f"/api/v1/notes/{note['id']}", headers=b).status_code == 403


def test_get_missing_note_404(client):
    a = _register(client, "a@b.com")
    assert client.get("/api/v1/notes/99999", headers=a).status_code == 404


# --- Listing ---------------------------------------------------------------- #


def test_list_notes_personal_and_team(client):
    a = _register(client, "a@b.com")
    client.post("/api/v1/notes", json={"title": "P1", "content": "p"}, headers=a)
    team = _make_team(client, a)
    client.post("/api/v1/notes", json={"title": "T1", "content": "t", "team_id": team["id"]}, headers=a)

    titles = {n["title"] for n in client.get("/api/v1/notes", headers=a).json()}
    assert titles == {"P1", "T1"}


def test_list_notes_excludes_other_people_teams(client):
    a = _register(client, "a@b.com")
    b = _register(client, "b@b.com")
    team_b = _make_team(client, b)
    client.post("/api/v1/notes", json={"title": "B-Note", "content": "x", "team_id": team_b["id"]}, headers=b)
    # a is not in team_b, so a's list is empty.
    assert client.get("/api/v1/notes", headers=a).json() == []


def test_list_notes_filter_by_team(client):
    a = _register(client, "a@b.com")
    t1 = _make_team(client, a, name="T1")
    t2 = _make_team(client, a, name="T2")
    client.post("/api/v1/notes", json={"title": "InT1", "content": "x", "team_id": t1["id"]}, headers=a)
    client.post("/api/v1/notes", json={"title": "InT2", "content": "x", "team_id": t2["id"]}, headers=a)

    titles = {n["title"] for n in client.get(f"/api/v1/notes?team_id={t1['id']}", headers=a).json()}
    assert titles == {"InT1"}


def test_list_notes_search(client):
    a = _register(client, "a@b.com")
    client.post("/api/v1/notes", json={"title": "Sprint planning", "content": "stuff"}, headers=a)
    client.post("/api/v1/notes", json={"title": "Groceries", "content": "milk"}, headers=a)

    titles = {n["title"] for n in client.get("/api/v1/notes?q=planning", headers=a).json()}
    assert titles == {"Sprint planning"}


def test_list_notes_filter_by_team_requires_membership(client):
    a = _register(client, "a@b.com")
    b = _register(client, "b@b.com")
    team = _make_team(client, a)
    assert client.get(f"/api/v1/notes?team_id={team['id']}", headers=b).status_code == 403


# --- Update / delete -------------------------------------------------------- #


def test_update_note(client):
    a = _register(client, "a@b.com")
    note = client.post("/api/v1/notes", json={"title": "Old", "content": "c"}, headers=a).json()
    r = client.put(f"/api/v1/notes/{note['id']}", json={"title": "New"}, headers=a)
    assert r.status_code == 200
    assert r.json()["title"] == "New"
    # updated_at should be present and the content unchanged.
    assert r.json()["content"] == "c"


def test_team_member_can_update_team_note(client):
    a = _register(client, "a@b.com")
    team = _make_team(client, a)
    b = _register(client, "b@b.com")
    client.post(f"/api/v1/teams/{team['id']}/members", json={"email": "b@b.com"}, headers=a)
    note = client.post(
        "/api/v1/notes", json={"title": "T", "content": "c", "team_id": team["id"]}, headers=a
    ).json()
    r = client.put(f"/api/v1/notes/{note['id']}", json={"content": "edited by b"}, headers=b)
    assert r.status_code == 200
    assert r.json()["content"] == "edited by b"


def test_cannot_update_note_you_cannot_access(client):
    a = _register(client, "a@b.com")
    b = _register(client, "b@b.com")
    note = client.post("/api/v1/notes", json={"title": "S", "content": "c"}, headers=a).json()
    assert client.put(f"/api/v1/notes/{note['id']}", json={"title": "hacked"}, headers=b).status_code == 403


def test_delete_note(client):
    a = _register(client, "a@b.com")
    note = client.post("/api/v1/notes", json={"title": "D", "content": "c"}, headers=a).json()
    assert client.delete(f"/api/v1/notes/{note['id']}", headers=a).status_code == 204
    assert client.get(f"/api/v1/notes/{note['id']}", headers=a).status_code == 404
