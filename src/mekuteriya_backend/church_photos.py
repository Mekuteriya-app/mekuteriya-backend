"""The church photos an admin added, for the app (Church.image_url points here)."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from mekuteriya_backend.database import get_db
from mekuteriya_backend.models import ChurchPhoto

router = APIRouter(tags=["churches"])


@router.get("/church-photos/{church_id}.jpg", response_class=Response)
def church_photo(
    church_id: Annotated[str, Path(pattern=r"^[a-z]+-[A-Za-z0-9]+$", max_length=40)],
    db: Session = Depends(get_db),
) -> Response:
    photo = db.get(ChurchPhoto, church_id)
    if photo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No photo.")
    # The address changes with each new photo (?v=2), so phones may keep it for good.
    return Response(
        photo.jpeg,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )
