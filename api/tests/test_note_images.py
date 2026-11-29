"""Exercise the HTTP authorization boundary, optionally against real MinIO."""

import os
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit
from uuid import uuid4

import httpx
import pytest
from minio.error import S3Error
from PIL import Image

from config import settings
from services import image_storage, note_images


@pytest.fixture
def store(monkeypatch):
    """Give each test an isolated bucket or an in-memory stand-in."""
    monkeypatch.setattr(settings, "minio_bucket", f"images-test-{uuid4()}")
    endpoint = os.getenv("NOTES_TEST_MINIO_ENDPOINT")
    if endpoint:
        monkeypatch.setattr(settings, "minio_endpoint", endpoint)
        monkeypatch.setattr(settings, "minio_access_key", os.environ["NOTES_TEST_MINIO_ACCESS_KEY"])
        monkeypatch.setattr(settings, "minio_secret_key", os.environ["NOTES_TEST_MINIO_SECRET_KEY"])
        monkeypatch.setattr(settings, "minio_secure", False)
        image_storage._storage_client.cache_clear()
        yield
        client = image_storage._storage_client()
        bucket = settings.minio_bucket
        if client.bucket_exists(bucket):
            for obj in client.list_objects(bucket, recursive=True):
                client.remove_object(bucket, obj.object_name)
            client.remove_bucket(bucket)
        image_storage._storage_client.cache_clear()
        return

    objects = {}

    def read(bucket, key):
        """Look up test bytes and raise the same missing-key error as MinIO."""
        if (bucket, key) not in objects:
            raise S3Error(response=None, code="NoSuchKey", message="Absent", resource=key, request_id=None, host_id=None)
        return objects[bucket, key]

    def get_object(bucket, key):
        """Wrap test bytes in a stream with the headers the API expects."""
        body, media_type = read(bucket, key)
        stream = BytesIO(body)
        stream.headers = {"Content-Type": media_type}
        stream.release_conn = lambda: None
        return stream

    client = SimpleNamespace(
        bucket_exists=lambda _: True,
        put_object=lambda bucket, key, data, length, content_type: objects.update({(bucket, key): (data.read(length), content_type)}),
        stat_object=read,
        get_object=get_object,
    )
    monkeypatch.setattr(image_storage, "_storage_client", lambda: client)
    yield


def make_note(client, headers, team_id=None):
    """Save a note and return the API path used by its image routes."""
    response = client.post("/api/v1/notes", json={"title": "Note", "team_id": team_id}, headers=headers)
    assert response.status_code == 201, response.text
    return f"/api/v1/notes/{response.json()['id']}"


def png():
    """Build a small blue PNG with a predictable pixel for read-back checks."""
    encoded = BytesIO()
    Image.new("RGB", (8, 8), "blue").save(encoded, "PNG")
    return encoded.getvalue()


def upload(client, path, headers):
    """Upload a test PNG and return the ID and reference issued by the API."""
    response = client.post(f"{path}/images", content=png(), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def grant(client, path, image_id, headers):
    """Request an image link and check that the response can't be cached."""
    response = client.get(f"{path}/images/{image_id}/url", headers=headers)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "private, no-store"
    return response.json()["url"]


def test_personal_image_url_is_authenticated_note_and_viewer_bound(client, auth_headers_factory, store, monkeypatch):
    """Only the intended viewer can read this note's image before the link expires."""
    owner = auth_headers_factory("owner@example.com")
    outsider = auth_headers_factory("outsider@example.com")
    a = make_note(client, owner)
    b = make_note(client, owner)
    image = upload(client, a, owner)
    other_image = upload(client, a, owner)
    url = grant(client, a, image["image_id"], owner)
    response = client.get(url, headers=owner)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert Image.open(BytesIO(response.content)).getpixel((0, 0)) == (0, 0, 255, 255)
    assert client.get(url).status_code == 401
    assert client.get(url, headers=outsider).status_code == 403
    if os.getenv("NOTES_TEST_MINIO_ENDPOINT"):
        key = f"notes/{a.rsplit('/', 1)[-1]}/{image['image_id']}"
        anonymous = httpx.get(f"http://{settings.minio_endpoint}/{settings.minio_bucket}/{key}")
        assert anonymous.status_code == 403
    assert client.get(f"{a}/images/{image['image_id']}/url", headers=outsider).status_code == 403
    assert client.post(f"{a}/images", content=png(), headers=outsider).status_code == 403
    assert client.get(f"{b}/images/{image['image_id']}/url", headers=owner).status_code == 404
    assert client.get(url.replace(a, b), headers=owner).status_code == 403
    assert client.get(url.replace(image["image_id"], other_image["image_id"]), headers=owner).status_code == 403
    parsed = urlsplit(url)
    params = parse_qs(parsed.query)
    expires = int(params["expires"][0])
    params["expires"] = [str(expires - 1)]
    assert client.get(urlunsplit(parsed._replace(query=urlencode(params, doseq=True))), headers=owner).status_code == 403
    monkeypatch.setattr(note_images, "time", SimpleNamespace(time=lambda: expires))
    assert client.get(url, headers=owner).status_code == 403


def test_same_note_can_save_reference_but_cross_note_copy_cannot(client, auth_headers_factory, store):
    """Keep an image in its own note, including after the note is deleted."""
    owner = auth_headers_factory()
    a = make_note(client, owner)
    b = make_note(client, owner)
    image = upload(client, a, owner)
    source = f"![photo]({image['reference']})"
    assert client.put(a, json={"content": source}, headers=owner).status_code == 200
    for body in (source, f"![photo][p]\n\n[p]: {image['reference']}", f"| Header |\n| --- |\n| {source} |"):
        assert client.put(b, json={"content": body}, headers=owner).status_code == 400
    assert client.post("/api/v1/notes", json={"title": "Copied", "content": source}, headers=owner).status_code == 400
    own_scope_forgery = source.replace(a.split('/')[-1], b.split('/')[-1])
    assert client.put(b, json={"content": own_scope_forgery}, headers=owner).status_code == 400
    assert client.get(b, headers=owner).json()["content"] == ""
    # The uploaded object outlives edits and tombstones just like the text log.
    assert client.put(a, json={"content": "Removed from latest"}, headers=owner).status_code == 200
    assert client.delete(a, headers=owner).status_code == 204
    assert client.get(a, headers=owner).status_code == 404
    assert client.get(grant(client, a, image["image_id"], owner), headers=owner).status_code == 200
    assert client.post(f"{a}/images", content=png(), headers=owner).status_code == 404


def test_team_revocation_rechecks_an_already_signed_url(client, auth_headers_factory, store):
    """A signed link stops working after the viewer is removed or the team is deleted."""
    owner = auth_headers_factory("owner@example.com")
    member = auth_headers_factory("member@example.com")
    team = client.post("/api/v1/teams", json={"name": "Team"}, headers=owner).json()
    team_path = f"/api/v1/teams/{team['id']}"
    member_id = client.get("/api/v1/auth/me", headers=member).json()["id"]
    assert client.post(f"{team_path}/members", json={"email": "member@example.com"}, headers=owner).status_code in {200, 201, 204}
    note = make_note(client, owner, team["id"])
    image = upload(client, note, member)
    signed = grant(client, note, image["image_id"], member)
    assert client.get(signed, headers=member).status_code == 200
    assert client.get(signed, headers=owner).status_code == 403  # owner needs their own URL
    assert client.delete(f"{team_path}/members/{member_id}", headers=owner).status_code == 204
    assert client.get(signed, headers=member).status_code == 403
    assert client.get(f"{note}/images/{image['image_id']}/url", headers=member).status_code == 403
    assert client.post(f"{note}/images", content=png(), headers=member).status_code == 403
    owner_url = grant(client, note, image["image_id"], owner)
    assert client.delete(team_path, headers=owner).status_code == 204
    assert client.get(owner_url, headers=owner).status_code == 403


def test_upload_checks_bytes_and_limit(client, auth_headers_factory, store):
    """Reject oversized images and uploads mislabeled as an allowed format."""
    owner = auth_headers_factory()
    path = make_note(client, owner)
    assert client.post(f"{path}/images", content=b"<svg xmlns='http://www.w3.org/2000/svg'/>", headers={**owner, "Content-Type": "image/png"}).status_code == 400
    assert client.post(f"{path}/images", content=b"0" * (image_storage.MAX_BYTES + 1), headers=owner).status_code == 413


def test_multiple_images_can_be_loaded_in_parallel(client, auth_headers_factory, store):
    """Loading several note images at once must not cause request failures."""
    owner = auth_headers_factory()
    path = make_note(client, owner)
    ids = [upload(client, path, owner)["image_id"] for _ in range(4)]

    def read(image_id):
        """Request and use one link, the same two steps the browser takes."""
        return client.get(grant(client, path, image_id, owner), headers=owner).status_code

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert list(pool.map(read, ids * 3)) == [200] * 12
