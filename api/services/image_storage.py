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
_REFERENCE = re.compile(rf"note-image:({_UUID})/({_UUID})")
_MARKDOWN = MarkdownIt("commonmark").enable("table")
logger = logging.getLogger("nothing_notes.images")


@lru_cache
def _client() -> Minio:
    if not (settings.minio_endpoint and settings.minio_access_key and settings.minio_secret_key):
        raise ServiceUnavailableError("Note image storage is not configured")
    return Minio(
        settings.minio_endpoint, access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key, secure=settings.minio_secure,
        http_client=urllib3.PoolManager(maxsize=16, timeout=urllib3.Timeout(connect=3, read=10), retries=False),
    )


def _storage_error(operation: str, exc: Exception) -> ServiceUnavailableError:
    # No signed URLs, credentials, image bytes, or object references in logs.
    logger.warning("Note image storage %s failed (%s)", operation, type(exc).__name__)
    return ServiceUnavailableError("Note image storage is temporarily unavailable")


def _key(note_id: str, image_id: str) -> str:
    return f"notes/{note_id}/{image_id}"


def _normalize(raw: bytes) -> tuple[bytes, str]:
    if len(raw) > MAX_BYTES:
        raise PayloadTooLargeError("Images must be at most 8 MiB")
    try:
        with Image.open(BytesIO(raw), formats=list(FORMATS)) as image:
            if image.width * image.height > MAX_PIXELS:
                raise BadRequestError("Images must be at most 16 megapixels")
            if getattr(image, "n_frames", 1) != 1:
                raise BadRequestError("Animated images are not supported")
            fmt = image.format
            # Decode and write fresh raster data rather than serving submitted
            # bytes. Apply orientation, then drop EXIF/GPS and other metadata.
            pixels = ImageOps.exif_transpose(image).convert("RGB" if fmt == "JPEG" else "RGBA")
            pixels.info.clear()
            with BytesIO() as encoded:
                pixels.save(encoded, format=fmt)
                data = encoded.getvalue()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise BadRequestError("Upload a valid JPEG, PNG, or WebP image") from exc
    if len(data) > MAX_BYTES:
        raise PayloadTooLargeError("Processed image is over 8 MiB; try a smaller image")
    return data, FORMATS[fmt]


def store_image(note_id: str, raw: bytes) -> tuple[str, str]:
    data, media_type = _normalize(raw)
    client = _client()
    bucket = settings.minio_bucket
    image_id = new_id()
    try:
        if not client.bucket_exists(bucket):
            try:
                client.make_bucket(bucket)
            except S3Error as exc:
                if exc.code not in {"BucketAlreadyOwnedByYou", "BucketAlreadyExists"}:
                    raise
        client.put_object(bucket, _key(note_id, image_id), BytesIO(data), len(data), content_type=media_type)
    except (MinioException, urllib3.exceptions.HTTPError, OSError) as exc:
        raise _storage_error("upload", exc) from None
    return image_id, f"note-image:{note_id}/{image_id}"


def require_image(note_id: str, image_id: str) -> None:
    try:
        _client().stat_object(settings.minio_bucket, _key(note_id, image_id))
    except S3Error as exc:
        if exc.code in {"NoSuchBucket", "NoSuchKey", "NoSuchObject"}:
            raise NotFoundError("Image not found on this note") from None
        raise _storage_error("lookup", exc) from None
    except (MinioException, urllib3.exceptions.HTTPError, OSError) as exc:
        raise _storage_error("lookup", exc) from None


def load_image(note_id: str, image_id: str) -> tuple[bytes, str]:
    try:
        response = _client().get_object(settings.minio_bucket, _key(note_id, image_id))
        try:
            media_type = response.headers.get("Content-Type")
            if media_type not in FORMATS.values():
                raise NotFoundError("Image not found on this note")
            data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise NotFoundError("Image not found on this note")
            return data, media_type
        finally:
            response.close()
            response.release_conn()
    except S3Error as exc:
        if exc.code in {"NoSuchBucket", "NoSuchKey", "NoSuchObject"}:
            raise NotFoundError("Image not found on this note") from None
        raise _storage_error("read", exc) from None
    except (MinioException, urllib3.exceptions.HTTPError, OSError) as exc:
        raise _storage_error("read", exc) from None


def validate_references(content: str, note_id: str | None) -> None:
    # Parse image destinations (including reference-style images and tables),
    # not raw prose or code fences. Serving also checks scope independently.
    ids: set[str] = set()
    for block in _MARKDOWN.parse(content):
        for token in block.children or ():
            if token.type != "image":
                continue
            src = token.attrGet("src") or ""
            if not src.lower().startswith("note-image:"):
                continue
            match = _REFERENCE.fullmatch(src)
            if not match or match[1] != note_id:
                raise BadRequestError("An uploaded image can only be used in the note it was uploaded to")
            ids.add(match[2])
    if len(ids) > 24:
        raise BadRequestError("A note can reference at most 24 uploaded images")
    for image_id in ids:
        try:
            require_image(note_id, image_id)
        except NotFoundError as exc:
            raise BadRequestError("An uploaded image was not found on this note") from exc
