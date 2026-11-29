"""Tests for note CRUD and the sharing/access model (the heart of ADR-1)."""

from uuid import uuid4

from database import schema_statements
from services import notes as note_service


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


def test_list_notes_search_matches_all_whole_words_across_title_and_content(client):
    a = _register(client, "a@b.com")
    for title, content in (
        ("Sprint planning", "Review—CAFÉ menu"),
        ("Sprint planning follow-up", "Review cafés"),
        ("Groceries", "Café menu"),
    ):
        assert client.post("/api/v1/notes", json={"title": title, "content": content}, headers=a).status_code == 201

    r = client.get("/api/v1/notes", params={"q": "café, PLANNING"}, headers=a)
    assert r.status_code == 200, r.text
    assert [n["title"] for n in r.json()] == ["Sprint planning"]
    for q in ("plan", "%_!"):
        r = client.get("/api/v1/notes", params={"q": q}, headers=a)
        assert r.status_code == 200, r.text
        assert r.json() == []
    assert len(client.get("/api/v1/notes", params={"q": "  "}, headers=a).json()) == 3


def test_list_notes_search_checks_latest_revision_and_tombstone(client):
    a = _register(client, "a@b.com")
    note = client.post("/api/v1/notes", json={"title": "Old", "content": "planning"}, headers=a).json()
    url = f"/api/v1/notes/{note['id']}"
    assert client.put(url, json={"content": "launch"}, headers=a).status_code == 200
    assert client.get("/api/v1/notes?q=planning", headers=a).json() == []
    assert [n["id"] for n in client.get("/api/v1/notes?q=launch", headers=a).json()] == [note["id"]]
    assert client.delete(url, headers=a).status_code == 204
    assert client.get("/api/v1/notes?q=launch", headers=a).json() == []


def test_list_notes_search_respects_team_filter_and_membership(client):
    a = _register(client, "a@b.com")
    b = _register(client, "b@b.com")
    team_id = _make_team(client, a)["id"]
    members_url = f"/api/v1/teams/{team_id}/members"
    assert client.post(members_url, json={"email": "b@b.com"}, headers=a).status_code == 201
    for body in ({"title": "Private launch"}, {"title": "Team launch", "team_id": team_id}):
        assert client.post("/api/v1/notes", json=body, headers=a).status_code == 201

    assert [n["title"] for n in client.get("/api/v1/notes?q=launch", headers=b).json()] == ["Team launch"]
    scoped = f"/api/v1/notes?q=launch&team_id={team_id}"
    assert [n["title"] for n in client.get(scoped, headers=a).json()] == ["Team launch"]
    user_id = client.get("/api/v1/auth/me", headers=b).json()["id"]
    assert client.delete(f"{members_url}/{user_id}", headers=a).status_code == 204
    assert client.get("/api/v1/notes?q=launch", headers=b).json() == []
    assert client.get(scoped, headers=b).status_code == 403


def test_list_notes_search_uses_text_index_and_finds_existing_notes(client, _ch, monkeypatch):
    a = _register(client, "a@b.com")
    _ch.command("ALTER TABLE notes DROP INDEX notes_text_idx")
    assert client.post("/api/v1/notes", json={"title": "Legacy café"}, headers=a).status_code == 201
    for statement in schema_statements():
        _ch.command(statement)
    assert client.post("/api/v1/notes", json={"title": "New café"}, headers=a).status_code == 201

    # EXPLAIN doesn't show the candidate IN subquery's index. Check that the
    # actual API query read postings from the text index instead.
    marker = uuid4().hex

    def query_with_marker(db, sql, parameters):
        result = db.query(sql, parameters=parameters, settings={"log_comment": marker})
        return [dict(zip(result.column_names, row)) for row in result.result_rows]

    monkeypatch.setattr(note_service, "query_rows", query_with_marker)
    r = client.get("/api/v1/notes", params={"q": "CAFÉ"}, headers=a)
    assert r.status_code == 200, r.text
    assert {n["title"] for n in r.json()} == {"Legacy café", "New café"}
    _ch.command("SYSTEM FLUSH LOGS query_log")
    postings = _ch.query(
        "SELECT ProfileEvents['TextIndexUsedEmbeddedPostings'] FROM system.query_log "
        "WHERE type = 'QueryFinish' AND log_comment = %(marker)s",
        parameters={"marker": marker},
    ).result_rows
    assert postings and postings[0][0] > 0, postings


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
