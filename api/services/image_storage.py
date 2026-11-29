"""Private storage and note-scoped Markdown references for immutable images."""

import logging
import re
from functools import lru_cache
from io import BytesIO

import urllib3
from markdown_it import MarkdownIt
from minio import Minio
from minio.error import MinioException, S3Error
from PIL import Image, ImageOps

from config import settings
from errors import BadRequestError, NotFoundError, PayloadTooLargeError, ServiceUnavailableError
from models import new_id

MAX_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 16_000_000
FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
_UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
_IMAGE_REFERENCE = re.compile(rf"note-image:(?P<note_id>{_UUID})/(?P<image_id>{_UUID})")
_MARKDOWN = MarkdownIt("commonmark").enable("table")
logger = logging.getLogger("nothing_notes.images")


@lru_cache
def _storage_client() -> Minio:
    """Reuse one object-store client, or report that storage isn't configured."""
    if not (settings.minio_endpoint and settings.minio_access_key and settings.minio_secret_key):
        raise ServiceUnavailableError("Note image storage is not configured")
    return Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
        http_client=urllib3.PoolManager(
            maxsize=16, timeout=urllib3.Timeout(connect=3, read=10), retries=False
        ),
    )


def _storage_error(operation: str, exc: Exception) -> ServiceUnavailableError:
    """Log enough to diagnose a storage failure without exposing private data."""
    # No signed URLs, credentials, image bytes, or object references in logs.
    logger.warning("Note image storage %s failed (%s)", operation, type(exc).__name__)
    return ServiceUnavailableError("Note image storage is temporarily unavailable")


def _object_key(note_id: str, image_id: str) -> str:
    """Build the storage path that keeps an image under its own note."""
    return f"notes/{note_id}/{image_id}"


def _sanitize_image(uploaded_bytes: bytes) -> tuple[bytes, str]:
    """Check image limits and re-encode the pixels without private metadata."""
    if len(uploaded_bytes) > MAX_BYTES:
        raise PayloadTooLargeError("Images must be at most 8 MiB")
    try:
        with Image.open(BytesIO(uploaded_bytes), formats=list(FORMATS)) as image:
            if image.width * image.height > MAX_PIXELS:
                raise BadRequestError("Images must be at most 16 megapixels")
            if getattr(image, "n_frames", 1) != 1:
                raise BadRequestError("Animated images are not supported")
            image_format = image.format
            # Keep the image upright, then re-encode it without metadata like GPS.
            color_mode = "RGB" if image_format == "JPEG" else "RGBA"
            pixels = ImageOps.exif_transpose(image).convert(color_mode)
            pixels.info.clear()
            with BytesIO() as encoded:
                pixels.save(encoded, format=image_format)
                sanitized_bytes = encoded.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise BadRequestError("Upload a valid JPEG, PNG, or WebP image") from exc
    if len(sanitized_bytes) > MAX_BYTES:
        raise PayloadTooLargeError("Processed image is over 8 MiB; try a smaller image")
    return sanitized_bytes, FORMATS[image_format]


def store_image(note_id: str, uploaded_bytes: bytes) -> tuple[str, str]:
    """Save a cleaned image and return the reference the note can keep."""
    image_bytes, media_type = _sanitize_image(uploaded_bytes)
    client = _storage_client()
    bucket = settings.minio_bucket
    image_id = new_id()
    try:
        if not client.bucket_exists(bucket):
            try:
                client.make_bucket(bucket)
            except S3Error as exc:
                # Another upload may have created the bucket first.
                if exc.code not in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
                    raise
        client.put_object(
            bucket,
            _object_key(note_id, image_id),
            BytesIO(image_bytes),
            len(image_bytes),
            content_type=media_type,
        )
    except (MinioException, urllib3.exceptions.HTTPError, OSError) as exc:
        raise _storage_error("upload", exc) from None
    return image_id, f"note-image:{note_id}/{image_id}"


def require_image(note_id: str, image_id: str) -> None:
    """Check that the image exists under this note without downloading it."""
    try:
        _storage_client().stat_object(settings.minio_bucket, _object_key(note_id, image_id))
    except S3Error as exc:
        if exc.code in {"NoSuchBucket", "NoSuchKey", "NoSuchObject"}:
            raise NotFoundError("Image not found on this note") from None
        raise _storage_error("lookup", exc) from None
    except (MinioException, urllib3.exceptions.HTTPError, OSError) as exc:
        raise _storage_error("lookup", exc) from None


def load_image(note_id: str, image_id: str) -> tuple[bytes, str]:
    """Read the stored image and its media type, enforcing the byte limit."""
    try:
        response = _storage_client().get_object(
            settings.minio_bucket, _object_key(note_id, image_id)
        )
        try:
            media_type = response.headers.get("Content-Type")
            if media_type not in FORMATS.values():
                raise NotFoundError("Image not found on this note")
            # Read one extra byte to tell an oversized object from one at the limit.
            image_bytes = response.read(MAX_BYTES + 1)
            if len(image_bytes) > MAX_BYTES:
                raise NotFoundError("Image not found on this note")
            return image_bytes, media_type
        finally:
            response.close()
            response.release_conn()
    except S3Error as exc:
        if exc.code in {"NoSuchBucket", "NoSuchKey", "NoSuchObject"}:
            raise NotFoundError("Image not found on this note") from None
        raise _storage_error("read", exc) from None
    except (MinioException, urllib3.exceptions.HTTPError, OSError) as exc:
        raise _storage_error("read", exc) from None


def validate_image_references(content: str, note_id: str | None) -> None:
    """Make sure each uploaded image in the text belongs to this note and still exists."""
    # Check Markdown images, not lookalike text in prose or code blocks.
    image_ids: set[str] = set()
    for block in _MARKDOWN.parse(content):
        for token in block.children or ():
            if token.type != "image":
                continue
            image_source = token.attrGet("src") or ""
            if not image_source.lower().startswith("note-image:"):
                continue
            reference = _IMAGE_REFERENCE.fullmatch(image_source)
            if not reference or reference["note_id"] != note_id:
                raise BadRequestError(
                    "An uploaded image can only be used in the note it was uploaded to"
                )
            image_ids.add(reference["image_id"])
    if len(image_ids) > 24:
        raise BadRequestError("A note can reference at most 24 uploaded images")
    for image_id in image_ids:
        try:
            require_image(note_id, image_id)
        except NotFoundError as exc:
            raise BadRequestError("An uploaded image was not found on this note") from exc
