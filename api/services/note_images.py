"""Grant and redeem short-lived, viewer-bound URLs for private note images."""

import hmac
import time

from config import settings
from database import DbClient
from errors import PermissionDeniedError
from models.user import User
from services import image_storage, notes

URL_LIFETIME = 60


def _sign(user_id: str, note_id: str, image_id: str, expires: int) -> str:
    message = f"note-image-read-v1:{user_id}:{note_id}:{image_id}:{expires}".encode()
    return hmac.digest(settings.jwt_secret.encode(), message, "sha256").hex()


def upload(db: DbClient, *, user: User, note_id: str, data: bytes) -> tuple[str, str]:
    notes.get_note(db, user=user, note_id=note_id)
    return image_storage.store_image(note_id, data)


def authorize_url(db: DbClient, *, user: User, note_id: str, image_id: str) -> tuple[int, str]:
    notes.check_history_access(db, user=user, note_id=note_id)
    image_storage.require_image(note_id, image_id)
    expires = int(time.time()) + URL_LIFETIME
    return expires, _sign(user.id, note_id, image_id, expires)


def read(db: DbClient, *, user: User, note_id: str, image_id: str, expires: int, signature: str) -> tuple[bytes, str]:
    now = int(time.time())
    if not now < expires <= now + URL_LIFETIME or not hmac.compare_digest(signature, _sign(user.id, note_id, image_id, expires)):
        raise PermissionDeniedError("Image URL is invalid or expired")
    # Recheck access on redemption: a team removal/deletion invalidates even a
    # previously issued URL. Never redirect the browser to a MinIO bearer URL.
    notes.check_history_access(db, user=user, note_id=note_id)
    return image_storage.load_image(note_id, image_id)
