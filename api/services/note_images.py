"""Grant and redeem short-lived, viewer-bound URLs for private note images."""

import hmac
import time

from config import settings
from database import DbClient
from errors import PermissionDeniedError
from models.user import User
from services import image_storage, notes

IMAGE_URL_LIFETIME_SECONDS = 60


def _sign_image_url(user_id: str, note_id: str, image_id: str, expires_at: int) -> str:
    """Bind a link to one viewer, note, image, and expiration time."""
    message = f"note-image-read-v1:{user_id}:{note_id}:{image_id}:{expires_at}".encode()
    return hmac.digest(settings.jwt_secret.encode(), message, "sha256").hex()


def upload_image(db: DbClient, *, user: User, note_id: str, image_bytes: bytes) -> tuple[str, str]:
    """Check access to a live note before passing the image to storage."""
    notes.get_note(db, user=user, note_id=note_id)
    return image_storage.store_image(note_id, image_bytes)


def issue_image_url_signature(
    db: DbClient, *, user: User, note_id: str, image_id: str
) -> tuple[int, str]:
    """Check access and existence before signing a short-lived image link."""
    notes.check_history_access(db, user=user, note_id=note_id)
    image_storage.require_image(note_id, image_id)
    expires_at = int(time.time()) + IMAGE_URL_LIFETIME_SECONDS
    return expires_at, _sign_image_url(user.id, note_id, image_id, expires_at)


def read_image(
    db: DbClient, *, user: User, note_id: str, image_id: str, expires_at: int, signature: str
) -> tuple[bytes, str]:
    """Verify the link and recheck current permissions before reading bytes."""
    now = int(time.time())
    if not now < expires_at <= now + IMAGE_URL_LIFETIME_SECONDS:
        raise PermissionDeniedError("Image URL is invalid or expired")

    expected_signature = _sign_image_url(user.id, note_id, image_id, expires_at)
    if not hmac.compare_digest(signature, expected_signature):
        raise PermissionDeniedError("Image URL is invalid or expired")

    # A valid URL is not enough: the viewer may have lost team access since it was issued.
    notes.check_history_access(db, user=user, note_id=note_id)
    return image_storage.load_image(note_id, image_id)
