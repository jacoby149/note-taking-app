"""Upload and read images under a note, never from a global media library."""

from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from config import settings
from database import DbClient
from errors import PayloadTooLargeError
from services import note_images, notes
from services.auth import CurrentUser
from services.image_storage import MAX_BYTES

router = APIRouter(prefix="/notes/{note_id}/images", tags=["note images"])
_NO_STORE = {"Cache-Control": "private, no-store"}


@router.post("", status_code=201)
async def upload_image(
    note_id: UUID, request: Request, user: CurrentUser, db: DbClient
) -> dict[str, str]:
    """The body is raw JPEG/PNG/WebP bytes (max 8 MiB), not multipart or a URL."""
    # Check access before reading the body. The service checks again before saving.
    await run_in_threadpool(notes.get_note, db, user=user, note_id=str(note_id))
    image_bytes = bytearray()
    async for chunk in request.stream():
        if len(image_bytes) + len(chunk) > MAX_BYTES:
            raise PayloadTooLargeError("Images must be at most 8 MiB")
        image_bytes.extend(chunk)
    image_id, reference = await run_in_threadpool(
        note_images.upload_image,
        db,
        user=user,
        note_id=str(note_id),
        image_bytes=bytes(image_bytes),
    )
    return {"image_id": image_id, "reference": reference}


@router.get("/{image_id}/url")
def image_url(
    note_id: UUID, image_id: UUID, response: Response, user: CurrentUser, db: DbClient
) -> dict[str, str | int]:
    """Give this viewer a short-lived URL for a private note image."""
    expires_at, signature = note_images.issue_image_url_signature(
        db, user=user, note_id=str(note_id), image_id=str(image_id)
    )
    response.headers.update(_NO_STORE)
    path = f"{settings.api_v1_prefix}/notes/{note_id}/images/{image_id}/content"
    return {"url": f"{path}?expires={expires_at}&signature={signature}", "expires_at": expires_at}


@router.get("/{image_id}/content")
def image_content(
    note_id: UUID,
    image_id: UUID,
    user: CurrentUser,
    db: DbClient,
    expires: int = Query(ge=0),
    signature: str = Query(pattern=r"^[0-9a-f]{64}$"),
) -> Response:
    """Serve image bytes only if the link and the viewer's access are still valid."""
    image_bytes, media_type = note_images.read_image(
        db,
        user=user,
        note_id=str(note_id),
        image_id=str(image_id),
        expires_at=expires,
        signature=signature,
    )
    return Response(
        image_bytes,
        media_type=media_type,
        headers={
            **_NO_STORE,
            "X-Content-Type-Options": "nosniff",
            "Cross-Origin-Resource-Policy": "same-origin",
        },
    )
