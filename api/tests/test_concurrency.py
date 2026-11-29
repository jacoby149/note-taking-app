"""Concurrency regression tests.

The note-detail view (and several others) fire two API requests at the same
time from the browser. FastAPI serves those on separate thread-pool workers,
and clickhouse-connect clients are session-scoped: two threads sharing one
client hit "Attempt to execute concurrent queries within the same session"
(500). These tests pin the thread-local client design in place.
"""

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient

from database import get_client
from main import app


def test_concurrent_queries_on_thread_local_clients():
    """Many threads querying through get_client() at once must all succeed."""

    def run(_):
        rows = get_client().query("SELECT number AS n FROM system.numbers LIMIT 5")
        return rows.result_rows

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(run, range(16)))

    assert all(r for r in results)


def test_two_concurrent_api_requests(client):
    """The actual UI pattern (note detail loads history + team list in one
    burst) must not 500 under concurrency."""
    h = client.post(
        "/api/v1/auth/register",
        json={"email": "conc@example.com", "password": "password123", "full_name": "Conc"},
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {h}"}
    note = client.post("/api/v1/notes", json={"title": "Conc", "content": "c"}, headers=headers).json()

    def fetch_history():
        with TestClient(app) as c2:
            return c2.get(f"/api/v1/notes/{note['id']}/history", headers=headers).status_code

    def fetch_teams():
        with TestClient(app) as c2:
            return c2.get("/api/v1/teams", headers=headers).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(fetch_history), pool.submit(fetch_teams)]
        codes = [f.result() for f in futures]

    assert codes == [200, 200]
