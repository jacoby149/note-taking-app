"""Tests for team lifecycle and the owner/admin/member permission boundaries."""


def test_create_team_makes_creator_owner(client, auth_headers_factory):
    """The creator owns the new team and counts as its first member."""
    h = auth_headers_factory(email="owner@example.com")
    r = client.post("/api/v1/teams", json={"name": "Work", "description": "d"}, headers=h)
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "Work"
    assert body["member_count"] == 1
    owner_id = client.get("/api/v1/auth/me", headers=h).json()["id"]
    assert body["owner_id"] == owner_id


def test_create_team_requires_auth(client):
    """Anonymous callers cannot create a team."""
    assert client.post("/api/v1/teams", json={"name": "X"}).status_code == 401


def test_duplicate_team_name_for_same_owner_409(client, auth_headers_factory):
    """An owner cannot create two active teams with the same name."""
    h = auth_headers_factory()
    assert client.post("/api/v1/teams", json={"name": "Work"}, headers=h).status_code == 201
    assert client.post("/api/v1/teams", json={"name": "Work"}, headers=h).status_code == 409


def test_list_teams_returns_only_yours(client, auth_headers_factory):
    """List only teams the signed-in user belongs to."""
    a = auth_headers_factory(email="a@example.com")
    b = auth_headers_factory(email="b@example.com")
    client.post("/api/v1/teams", json={"name": "A-Team"}, headers=a)
    client.post("/api/v1/teams", json={"name": "B-Team"}, headers=b)

    r = client.get("/api/v1/teams", headers=a)
    assert r.status_code == 200
    assert [t["name"] for t in r.json()] == ["A-Team"]


def test_team_detail_includes_members(client, auth_headers_factory):
    """Team details include the roster, starting with the owner."""
    h = auth_headers_factory(email="owner@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=h).json()
    r = client.get(f"/api/v1/teams/{team['id']}", headers=h)
    assert r.status_code == 200
    assert r.json()["member_count"] == 1
    assert r.json()["members"][0]["role"] == "owner"


def test_non_member_cannot_view_team(client, auth_headers_factory):
    """Knowing the team ID doesn't give an outsider access to its roster."""
    h = auth_headers_factory(email="owner@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=h).json()
    stranger = auth_headers_factory(email="stranger@example.com")
    assert client.get(f"/api/v1/teams/{team['id']}", headers=stranger).status_code == 403


def test_non_owner_cannot_add_member(client, auth_headers_factory):
    """An outsider cannot join a team by calling its add-member route."""
    owner = auth_headers_factory(email="owner@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=owner).json()
    other = auth_headers_factory(email="other@example.com")
    r = client.post(
        f"/api/v1/teams/{team['id']}/members", json={"email": "other@example.com"}, headers=other
    )
    assert r.status_code == 403


def test_owner_adds_member(client, auth_headers_factory):
    """An owner can add an existing account as a regular member."""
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
    """Adding a member requires an account with that email to already exist."""
    owner = auth_headers_factory(email="owner@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=owner).json()
    r = client.post(
        f"/api/v1/teams/{team['id']}/members", json={"email": "ghost@example.com"}, headers=owner
    )
    assert r.status_code == 404


def test_add_member_twice_409(client, auth_headers_factory):
    """Adding an existing member again returns a conflict."""
    owner = auth_headers_factory(email="owner@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=owner).json()
    auth_headers_factory(email="teammate@example.com")
    payload = {"email": "teammate@example.com"}
    assert client.post(f"/api/v1/teams/{team['id']}/members", json=payload, headers=owner).status_code == 201
    assert client.post(f"/api/v1/teams/{team['id']}/members", json=payload, headers=owner).status_code == 409


def test_cannot_remove_owner(client, auth_headers_factory):
    """Even a team owner cannot remove themselves through the member route."""
    owner = auth_headers_factory(email="owner@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=owner).json()
    owner_id = client.get("/api/v1/auth/me", headers=owner).json()["id"]
    r = client.delete(f"/api/v1/teams/{team['id']}/members/{owner_id}", headers=owner)
    assert r.status_code == 400


def test_owner_removes_member(client, auth_headers_factory):
    """A removed member should disappear from the roster immediately."""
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


def test_team_roles_control_member_management(client, auth_headers_factory):
    """Check owner and admin powers, including that old roles don't survive rejoining."""
    owner = auth_headers_factory(email="owner@example.com")
    admin = auth_headers_factory(email="admin@example.com")
    peer = auth_headers_factory(email="peer@example.com")
    auth_headers_factory(email="new@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=owner).json()
    path = f"/api/v1/teams/{team['id']}/members"
    ids = {}
    for name in ("admin", "peer"):
        r = client.post(path, json={"email": f"{name}@example.com"}, headers=owner)
        assert r.status_code == 201
        ids[name] = r.json()["id"]

    newcomer = {"email": "new@example.com"}
    admin_path, peer_path = (f"{path}/{ids[name]}" for name in ("admin", "peer"))
    assert client.post(path, json=newcomer, headers=admin).status_code == 403
    assert client.delete(peer_path, headers=admin).status_code == 403
    assert client.patch(admin_path, json={"role": "admin"}, headers=admin).status_code == 403
    assert client.patch(f"{path}/{team['owner_id']}", json={"role": "member"}, headers=owner).status_code == 400

    assert client.patch(admin_path, json={"role": "admin"}, headers=owner).status_code == 204
    assert client.patch(peer_path, json={"role": "admin"}, headers=owner).status_code == 204
    detail = client.get(f"/api/v1/teams/{team['id']}", headers=admin)
    assert detail.status_code == 200
    assert {m["role"] for m in detail.json()["members"]} == {"owner", "admin"}
    assert client.patch(peer_path, json={"role": "member"}, headers=admin).status_code == 403
    assert client.delete(f"{path}/{team['owner_id']}", headers=admin).status_code == 400
    added = client.post(path, json=newcomer, headers=admin)
    assert added.status_code == 201
    assert added.json()["role"] == "member"
    assert client.delete(peer_path, headers=admin).status_code == 204
    rejoined = client.post(path, json={"email": "peer@example.com"}, headers=admin)
    assert rejoined.status_code == 201
    detail = client.get(f"/api/v1/teams/{team['id']}", headers=peer).json()
    assert next(m for m in detail["members"] if m["id"] == ids["peer"])["role"] == "member"
    new_path = f"{path}/{added.json()['id']}"
    assert client.delete(new_path, headers=peer).status_code == 403
    assert client.patch(admin_path, json={"role": "member"}, headers=owner).status_code == 204
    assert client.delete(new_path, headers=admin).status_code == 403
    assert client.delete(new_path, headers=owner).status_code == 204


def test_team_deletion_revokes_access_without_purging_notes(client, auth_headers_factory, _ch):
    """A deleted team blocks access to its notes but keeps the stored revisions."""
    owner = auth_headers_factory(email="owner@example.com")
    admin = auth_headers_factory(email="admin@example.com")
    member = auth_headers_factory(email="member@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=owner).json()
    path = f"/api/v1/teams/{team['id']}"
    for email in ("admin@example.com", "member@example.com"):
        r = client.post(f"{path}/members", json={"email": email}, headers=owner)
        assert r.status_code == 201
        if email.startswith("admin"):
            assert client.patch(
                f"{path}/members/{r.json()['id']}", json={"role": "admin"}, headers=owner,
            ).status_code == 204

    notes_path = "/api/v1/notes"
    created = client.post(notes_path, json={"title": "Shared", "team_id": team["id"]}, headers=member)
    assert created.status_code == 201
    note_id = created.json()["id"]
    note_path = f"{notes_path}/{note_id}"
    assert client.put(note_path, json={"content": "edited"}, headers=member).status_code == 200
    personal = client.post(notes_path, json={"title": "Personal"}, headers=owner).json()
    assert client.delete(path, headers=member).status_code == 403
    assert client.delete(path, headers=admin).status_code == 403
    assert client.delete(path, headers=owner).status_code == 204
    assert client.delete(path, headers=owner).status_code == 404
    for actor in (owner, admin, member):
        assert client.get(path, headers=actor).status_code == 404
        assert client.get("/api/v1/teams", headers=actor).json() == []
        assert client.get(note_path, headers=actor).status_code == 403
        assert client.get(f"{note_path}/history", headers=actor).status_code == 403
        assert client.get(notes_path, params={"team_id": team["id"]}, headers=actor).status_code == 404
        assert client.put(note_path, json={"title": "Changed"}, headers=actor).status_code == 403
        assert client.delete(note_path, headers=actor).status_code == 403
        assert client.post(notes_path, json={"title": "New", "team_id": team["id"]}, headers=actor).status_code == 404
    assert [n["id"] for n in client.get(notes_path, headers=owner).json()] == [personal["id"]]
    assert client.get(notes_path, headers=member).json() == []
    assert _ch.query(
        "SELECT count() FROM notes WHERE note_id = %(id)s", parameters={"id": note_id},
    ).result_rows == [(2,)]
    recreated = client.post("/api/v1/teams", json={"name": "T"}, headers=owner)
    assert recreated.status_code == 201
    assert recreated.json()["id"] != team["id"]


def test_removed_author_loses_access_to_their_team_notes(client, auth_headers_factory):
    """Writing a team note doesn't grant access after leaving that team."""
    owner = auth_headers_factory(email="owner@example.com")
    member = auth_headers_factory(email="member@example.com")
    team = client.post("/api/v1/teams", json={"name": "T"}, headers=owner).json()
    members = f"/api/v1/teams/{team['id']}/members"
    membership = client.post(members, json={"email": "member@example.com"}, headers=owner).json()
    notes = "/api/v1/notes"
    note = client.post(notes, json={"title": "Shared", "team_id": team["id"]}, headers=member).json()
    path = f"{notes}/{note['id']}"
    assert client.delete(f"{members}/{membership['id']}", headers=owner).status_code == 204
    assert client.get(notes, headers=member).json() == []
    assert client.get(path, headers=member).status_code == 403
    assert client.get(f"{path}/history", headers=member).status_code == 403
    assert client.get(path, headers=owner).status_code == 200
