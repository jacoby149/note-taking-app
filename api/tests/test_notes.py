"""Tests for note CRUD and the sharing/access model (the heart of ADR-1)."""

from uuid import uuid4

from database import schema_statements
from services import notes as note_service


def _register(client, email, full_name="User"):
    """Register a note user and return their Bearer headers."""
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "password123", "full_name": full_name},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _make_team(client, owner_headers, name="T"):
    """Create a team as the owner supplied by the test."""
    return client.post("/api/v1/teams", json={"name": name}, headers=owner_headers).json()


# --- Creation --------------------------------------------------------------- #


def test_create_personal_note(client):
    """A note is private by default when no team is chosen."""
    author_headers = _register(client, "a@b.com")
    response = client.post(
        "/api/v1/notes", json={"title": "Mine", "content": "only me"}, headers=author_headers
    )
    assert response.status_code == 201
    assert response.json()["team_id"] is None


def test_create_note_requires_auth(client):
    """An anonymous request cannot save a note."""
    assert client.post("/api/v1/notes", json={"title": "X"}).status_code == 401


def test_create_team_note_requires_membership(client):
    """An outsider cannot post a new note to someone else's team."""
    owner_headers = _register(client, "a@b.com")
    team = _make_team(client, owner_headers)
    outsider_headers = _register(client, "b@b.com")
    response = client.post(
        "/api/v1/notes",
        json={"title": "X", "content": "y", "team_id": team["id"]},
        headers=outsider_headers,
    )
    assert response.status_code == 403


def test_create_team_note_unknown_team_404(client):
    """An unknown team ID returns not found instead of saving the note."""
    author_headers = _register(client, "a@b.com")
    response = client.post(
        "/api/v1/notes",
        json={"title": "X", "content": "y", "team_id": "no-such-team"},
        headers=author_headers,
    )
    assert response.status_code == 404


# --- Access model ----------------------------------------------------------- #


def test_team_note_visible_to_member(client):
    """Joining a team lets a member read a note saved by another member."""
    owner_headers = _register(client, "a@b.com")
    team = _make_team(client, owner_headers)
    member_headers = _register(client, "b@b.com")
    client.post(
        f"/api/v1/teams/{team['id']}/members", json={"email": "b@b.com"}, headers=owner_headers
    )

    note = client.post(
        "/api/v1/notes",
        json={"title": "Shared", "content": "hi", "team_id": team["id"]},
        headers=owner_headers,
    ).json()

    response = client.get(f"/api/v1/notes/{note['id']}", headers=member_headers)
    assert response.status_code == 200
    assert response.json()["title"] == "Shared"


def test_personal_note_hidden_from_others(client):
    """Knowing a personal note's ID doesn't let another user read it."""
    author_headers = _register(client, "a@b.com")
    outsider_headers = _register(client, "b@b.com")
    note = client.post(
        "/api/v1/notes", json={"title": "Secret", "content": "x"}, headers=author_headers
    ).json()
    assert client.get(f"/api/v1/notes/{note['id']}", headers=outsider_headers).status_code == 403


def test_get_missing_note_404(client):
    """Reading an ID with no saved revisions returns not found."""
    reader_headers = _register(client, "a@b.com")
    assert client.get("/api/v1/notes/99999", headers=reader_headers).status_code == 404


# --- Listing ---------------------------------------------------------------- #


def test_team_library_handles_old_and_projected_parts(client, _ch):
    """Existing data stays visible, newer edits win, and deletes don't expose old versions."""
    owner = _register(client, "owner@example.com")
    member = _register(client, "member@example.com")
    team_id = _make_team(client, owner)["id"]
    member_id = client.get("/api/v1/auth/me", headers=member).json()["id"]
    assert client.post(
        f"/api/v1/teams/{team_id}/members", json={"email": "member@example.com"}, headers=owner
    ).is_success
    params = {"team_id": team_id}
    _ch.command("SYSTEM STOP MERGES notes")
    try:
        _ch.command("ALTER TABLE notes DROP PROJECTION team_current_notes")
        saved = []
        for title in ("Edit me", "Delete me", "Keep me"):
            created = client.post("/api/v1/notes", json={"title": title, "team_id": team_id}, headers=owner)
            assert created.status_code == 201, created.text
            saved.append(created.json()["id"])
        projection_ddl = next(s for s in schema_statements() if "ADD PROJECTION" in s)
        _ch.command(projection_ddl)
        _ch.command(projection_ddl)  # Restarting after an upgrade is safe.
        assert len(client.get("/api/v1/notes", params=params, headers=member).json()) == 3

        edited, deleted, kept = saved
        assert client.put(f"/api/v1/notes/{edited}", json={"title": "New title"}, headers=member).status_code == 200
        assert client.delete(f"/api/v1/notes/{deleted}", headers=owner).status_code == 204
        listing = client.get("/api/v1/notes", params=params, headers=member)
        assert listing.status_code == 200, listing.text
        assert [(row["id"], row["title"]) for row in listing.json()] == [(edited, "New title"), (kept, "Keep me")]
        assert len(client.get(f"/api/v1/notes/{deleted}/history", headers=member).json()) == 2

        assert client.delete(f"/api/v1/teams/{team_id}/members/{member_id}", headers=owner).status_code == 204
        assert client.get("/api/v1/notes", params=params, headers=member).status_code == 403
    finally:
        _ch.command("SYSTEM START MERGES notes")
    _ch.command("ALTER TABLE notes MATERIALIZE PROJECTION team_current_notes SETTINGS mutations_sync = 1")
    assert client.get("/api/v1/notes", params=params, headers=owner).json() == listing.json()


def test_team_library_query_uses_projection_and_prunes_other_teams(_ch):
    """Check the exact app query, not a simplified stand-in for its plan."""
    _ch.command("""
        INSERT INTO notes (note_id, revision, event, title, team_id)
        SELECT toString(number % 50000), toInt64(intDiv(number, 50000) + 1),
               'updated', 'Seeded note', concat('team-', toString(number % 100))
        FROM numbers(500000)
    """)
    parameters = {"team_id": "team-1", "deleted_event": "deleted"}
    sql = note_service._TEAM_LIBRARY_SQL
    result = _ch.query(sql, parameters=parameters)
    assert len(result.result_rows) == 500
    assert {row[2] for row in result.result_rows} == {10}
    plan = "\n".join(row[0] for row in _ch.query(
        f"EXPLAIN indexes = 1, projections = 1 {sql}", parameters=parameters
    ).result_rows)
    raw = _ch.query(sql, parameters=parameters, settings={"optimize_use_projections": 0})
    raw_plan = "\n".join(row[0] for row in _ch.query(
        f"EXPLAIN indexes = 1, projections = 1 {sql}", parameters=parameters,
        settings={"optimize_use_projections": 0},
    ).result_rows)
    assert "ReadFromMergeTree (team_current_notes)" in plan, plan
    assert "Granules: 1/" in plan, plan
    assert result.result_rows == raw.result_rows
    assert int(result.summary["read_rows"]) * 10 < int(raw.summary["read_rows"])
    print(f"Team Library rows read: {raw.summary['read_rows']} → {result.summary['read_rows']}\n{plan}\n{raw_plan}")


def test_list_notes_personal_and_team(client):
    """An unfiltered list includes both personal notes and accessible team notes."""
    owner_headers = _register(client, "a@b.com")
    client.post("/api/v1/notes", json={"title": "P1", "content": "p"}, headers=owner_headers)
    team = _make_team(client, owner_headers)
    client.post(
        "/api/v1/notes",
        json={"title": "T1", "content": "t", "team_id": team["id"]},
        headers=owner_headers,
    )

    titles = {note["title"] for note in client.get("/api/v1/notes", headers=owner_headers).json()}
    assert titles == {"P1", "T1"}


def test_list_notes_excludes_other_people_teams(client):
    """A team note must not show up in a list requested by an outsider."""
    outsider_headers = _register(client, "a@b.com")
    owner_headers = _register(client, "b@b.com")
    team = _make_team(client, owner_headers)
    client.post(
        "/api/v1/notes",
        json={"title": "B-Note", "content": "x", "team_id": team["id"]},
        headers=owner_headers,
    )
    assert client.get("/api/v1/notes", headers=outsider_headers).json() == []


def test_list_notes_filter_by_team(client):
    """Choosing one team filters out notes from other teams the user can see."""
    owner_headers = _register(client, "a@b.com")
    selected_team = _make_team(client, owner_headers, name="T1")
    other_team = _make_team(client, owner_headers, name="T2")
    client.post(
        "/api/v1/notes",
        json={"title": "InT1", "content": "x", "team_id": selected_team["id"]},
        headers=owner_headers,
    )
    client.post(
        "/api/v1/notes",
        json={"title": "InT2", "content": "x", "team_id": other_team["id"]},
        headers=owner_headers,
    )

    response = client.get(
        "/api/v1/notes", params={"team_id": selected_team["id"]}, headers=owner_headers
    )
    titles = {note["title"] for note in response.json()}
    assert titles == {"InT1"}


def test_list_notes_search_matches_all_whole_words_across_title_and_content(client):
    """Search combines title and body and matches whole words regardless of case."""
    author_headers = _register(client, "a@b.com")
    for title, content in (
        ("Sprint planning", "Review—CAFÉ menu"),
        ("Sprint planning follow-up", "Review cafés"),
        ("Groceries", "Café menu"),
    ):
        response = client.post(
            "/api/v1/notes", json={"title": title, "content": content}, headers=author_headers
        )
        assert response.status_code == 201

    response = client.get("/api/v1/notes", params={"q": "café, PLANNING"}, headers=author_headers)
    assert response.status_code == 200, response.text
    assert [note["title"] for note in response.json()] == ["Sprint planning"]

    # A partial word and punctuation alone should not match.
    for search_query in ("plan", "%_!"):
        response = client.get("/api/v1/notes", params={"q": search_query}, headers=author_headers)
        assert response.status_code == 200, response.text
        assert response.json() == []
    assert len(client.get("/api/v1/notes", params={"q": "  "}, headers=author_headers).json()) == 3


def test_list_notes_search_checks_latest_revision_and_tombstone(client):
    """An old match must not bring a changed or deleted note back into results."""
    author_headers = _register(client, "a@b.com")
    note = client.post(
        "/api/v1/notes", json={"title": "Old", "content": "planning"}, headers=author_headers
    ).json()
    note_url = f"/api/v1/notes/{note['id']}"

    # Search should not find text that only appears in an older revision.
    assert (
        client.put(note_url, json={"content": "launch"}, headers=author_headers).status_code == 200
    )
    assert client.get("/api/v1/notes?q=planning", headers=author_headers).json() == []
    search_results = client.get("/api/v1/notes?q=launch", headers=author_headers).json()
    assert [result["id"] for result in search_results] == [note["id"]]

    assert client.delete(note_url, headers=author_headers).status_code == 204
    assert client.get("/api/v1/notes?q=launch", headers=author_headers).json() == []


def test_list_notes_search_respects_team_filter_and_membership(client):
    """Search follows the same team access rules as note listing, even after removal."""
    owner_headers = _register(client, "a@b.com")
    member_headers = _register(client, "b@b.com")
    team_id = _make_team(client, owner_headers)["id"]
    members_url = f"/api/v1/teams/{team_id}/members"
    assert (
        client.post(members_url, json={"email": "b@b.com"}, headers=owner_headers).status_code
        == 201
    )
    for body in ({"title": "Private launch"}, {"title": "Team launch", "team_id": team_id}):
        assert client.post("/api/v1/notes", json=body, headers=owner_headers).status_code == 201

    member_results = client.get("/api/v1/notes?q=launch", headers=member_headers).json()
    assert [result["title"] for result in member_results] == ["Team launch"]
    team_search_url = f"/api/v1/notes?q=launch&team_id={team_id}"
    team_results = client.get(team_search_url, headers=owner_headers).json()
    assert [result["title"] for result in team_results] == ["Team launch"]

    member_id = client.get("/api/v1/auth/me", headers=member_headers).json()["id"]
    assert client.delete(f"{members_url}/{member_id}", headers=owner_headers).status_code == 204
    assert client.get("/api/v1/notes?q=launch", headers=member_headers).json() == []
    assert client.get(team_search_url, headers=member_headers).status_code == 403


def test_list_notes_search_uses_text_index_and_finds_existing_notes(client, _ch, monkeypatch):
    """Find notes on both sides of the index upgrade and prove the API used the index."""
    author_headers = _register(client, "a@b.com")
    _ch.command("ALTER TABLE notes DROP INDEX notes_text_idx")
    assert (
        client.post(
            "/api/v1/notes", json={"title": "Legacy café"}, headers=author_headers
        ).status_code
        == 201
    )
    for statement in schema_statements():
        _ch.command(statement)
    assert (
        client.post("/api/v1/notes", json={"title": "New café"}, headers=author_headers).status_code
        == 201
    )

    # EXPLAIN doesn't show the candidate IN subquery's index. Check that the
    # actual API query read postings from the text index instead.
    marker = uuid4().hex

    def query_with_marker(db, sql, parameters):
        """Tag the API query so the test can find its counters in the server log."""
        result = db.query(sql, parameters=parameters, settings={"log_comment": marker})
        return [dict(zip(result.column_names, row)) for row in result.result_rows]

    monkeypatch.setattr(note_service, "query_rows", query_with_marker)
    response = client.get("/api/v1/notes", params={"q": "CAFÉ"}, headers=author_headers)
    assert response.status_code == 200, response.text
    assert {note["title"] for note in response.json()} == {"Legacy café", "New café"}
    _ch.command("SYSTEM FLUSH LOGS query_log")
    postings = _ch.query(
        "SELECT ProfileEvents['TextIndexUsedEmbeddedPostings'] FROM system.query_log "
        "WHERE type = 'QueryFinish' AND log_comment = %(marker)s",
        parameters={"marker": marker},
    ).result_rows
    assert postings and postings[0][0] > 0, postings


def test_list_notes_filter_by_team_requires_membership(client):
    """An explicit team filter must not let an outsider list private team notes."""
    owner_headers = _register(client, "a@b.com")
    outsider_headers = _register(client, "b@b.com")
    team = _make_team(client, owner_headers)
    assert (
        client.get(f"/api/v1/notes?team_id={team['id']}", headers=outsider_headers).status_code
        == 403
    )


# --- Update / delete -------------------------------------------------------- #


def test_update_note(client):
    """Editing only the title should keep the note's existing body."""
    author_headers = _register(client, "a@b.com")
    note = client.post(
        "/api/v1/notes", json={"title": "Old", "content": "c"}, headers=author_headers
    ).json()
    response = client.put(
        f"/api/v1/notes/{note['id']}", json={"title": "New"}, headers=author_headers
    )
    assert response.status_code == 200
    assert response.json()["title"] == "New"
    assert response.json()["content"] == "c"


def test_team_member_can_update_team_note(client):
    """Team membership allows edits even when someone else created the note."""
    owner_headers = _register(client, "a@b.com")
    team = _make_team(client, owner_headers)
    member_headers = _register(client, "b@b.com")
    client.post(
        f"/api/v1/teams/{team['id']}/members", json={"email": "b@b.com"}, headers=owner_headers
    )
    note = client.post(
        "/api/v1/notes",
        json={"title": "T", "content": "c", "team_id": team["id"]},
        headers=owner_headers,
    ).json()
    response = client.put(
        f"/api/v1/notes/{note['id']}", json={"content": "edited by b"}, headers=member_headers
    )
    assert response.status_code == 200
    assert response.json()["content"] == "edited by b"


def test_cannot_update_note_you_cannot_access(client):
    """An outsider cannot overwrite another user's private note."""
    author_headers = _register(client, "a@b.com")
    outsider_headers = _register(client, "b@b.com")
    note = client.post(
        "/api/v1/notes", json={"title": "S", "content": "c"}, headers=author_headers
    ).json()
    response = client.put(
        f"/api/v1/notes/{note['id']}", json={"title": "hacked"}, headers=outsider_headers
    )
    assert response.status_code == 403


def test_delete_note(client):
    """A successful delete makes the note unavailable through its live URL."""
    author_headers = _register(client, "a@b.com")
    note = client.post(
        "/api/v1/notes", json={"title": "D", "content": "c"}, headers=author_headers
    ).json()
    note_url = f"/api/v1/notes/{note['id']}"
    assert client.delete(note_url, headers=author_headers).status_code == 204
    assert client.get(note_url, headers=author_headers).status_code == 404


def test_team_revision_history_records_editor_and_selected_base(client):
    """Keep editor credit and the chosen starting version in protected history."""
    author = _register(client, "a@b.com", "Alice Author")
    editor = _register(client, "b@b.com", "Ben Editor")
    outsider = _register(client, "c@b.com", "Outside Reader")
    team_id = _make_team(client, author)["id"]
    members_url = f"/api/v1/teams/{team_id}/members"
    added = client.post(members_url, json={"email": "b@b.com"}, headers=author)
    assert added.status_code == 201
    editor_id = added.json()["id"]
    created = client.post(
        "/api/v1/notes",
        json={"title": "First title", "content": "First body", "team_id": team_id},
        headers=author,
    )
    assert created.status_code == 201
    url = f"/api/v1/notes/{created.json()['id']}"
    history_url = f"{url}/history"
    original = client.get(url, headers=author)
    assert original.status_code == 200

    assert client.put(url, json={"title": "Second title"}, headers=author).status_code == 200
    assert client.put(url, json={"title": "Third title"}, headers=editor).status_code == 200
    assert client.put(url, json={"title": "Fourth title"}, headers=author).status_code == 200
    assert (
        client.put(
            url, json={"base_revision": 99, "content": "Invalid"}, headers=editor
        ).status_code
        == 400
    )
    latest = client.put(url, json={"base_revision": 2, "content": "Fifth body"}, headers=editor)
    assert latest.status_code == 200, latest.text
    assert latest.json()["title"] == "Second title"
    assert latest.json()["content"] == "Fifth body"
    assert latest.json()["created_at"] == original.json()["created_at"]

    assert client.delete(url, headers=editor).status_code == 204
    assert client.put(url, json={"base_revision": 2}, headers=author).status_code == 404
    assert client.delete(f"{members_url}/{editor_id}", headers=author).status_code == 204
    assert client.get(history_url, headers=editor).status_code == 403
    assert client.get(history_url, headers=outsider).status_code == 403
    history = client.get(history_url, headers=author)
    assert history.status_code == 200, history.text
    rows = history.json()
    assert [revision["revision"] for revision in rows] == [1, 2, 3, 4, 5, 6]
    assert [revision["base_revision"] for revision in rows] == [None, 1, 2, 3, 2, None]
    assert [revision["title"] for revision in rows[2:4]] == ["Third title", "Fourth title"]
    assert all(revision["created_by_name"] == "Alice Author" for revision in rows)
    assert [revision["actor_name"] for revision in rows] == [
        "Alice Author",
        "Alice Author",
        "Ben Editor",
        "Alice Author",
        "Ben Editor",
        "Ben Editor",
    ]
    assert rows[4]["actor_id"] == rows[5]["actor_id"] == editor_id
    assert rows[5]["event"] == "deleted"


def test_merge_records_both_historical_sources_without_changing_snapshots(client):
    """Reject invalid merge sources and save a valid merge as a new snapshot."""
    author = _register(client, "a@b.com")
    note = client.post(
        "/api/v1/notes", json={"title": "First", "content": "A"}, headers=author
    ).json()
    url = f"/api/v1/notes/{note['id']}"
    assert client.put(url, json={"content": "B"}, headers=author).status_code == 200
    assert client.put(url, json={"content": "C"}, headers=author).status_code == 200

    for fields in (
        {"merge_revision": 1, "content": "A+B"},
        {"base_revision": 1, "merge_revision": 1, "content": "A+B"},
        {"base_revision": 1, "merge_revision": 99, "content": "A+B"},
        {"base_revision": 99, "merge_revision": 1, "content": "A+B"},
        {"base_revision": 1, "merge_revision": 2},
    ):
        assert client.put(url, json=fields, headers=author).status_code == 400

    merged = client.put(
        url, json={"base_revision": 1, "merge_revision": 2, "content": "A+B"}, headers=author
    )
    assert merged.status_code == 200, merged.text
    assert merged.json()["id"] == note["id"]
    rows = client.get(f"{url}/history", headers=author).json()
    assert [row["content"] for row in rows] == ["A", "B", "C", "A+B"]
    assert [row["merge_revision"] for row in rows] == [None, None, None, 2]
    assert rows[-1]["base_revision"] == 1


def test_legacy_history_does_not_guess_update_actor_or_base(client, _ch):
    """Leave missing editor and source information unknown on old revisions."""
    author = _register(client, "a@b.com", "Alice Author")
    note = client.post("/api/v1/notes", json={"title": "First"}, headers=author).json()
    _ch.command("ALTER TABLE notes DROP PROJECTION team_current_notes")
    _ch.command(
        "ALTER TABLE notes DROP COLUMN actor_id, DROP COLUMN base_revision, DROP COLUMN merge_revision"
    )
    _ch.command(
        "INSERT INTO notes SELECT note_id, 2, 'updated', 'Legacy edit', content, "
        "team_id, created_by, created_at, occurred_at FROM notes"
    )
    for statement in schema_statements():
        _ch.command(statement)

    history = client.get(f"/api/v1/notes/{note['id']}/history", headers=author)
    assert history.status_code == 200, history.text
    created, updated = history.json()
    assert created["actor_name"] == "Alice Author"
    assert created["actor_id"] == note["created_by"]
    assert updated["created_by_name"] == "Alice Author"
    assert updated["actor_name"] is updated["actor_id"] is updated["base_revision"] is None
    assert updated["merge_revision"] is None
