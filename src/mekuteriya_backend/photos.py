"""The photos an admin added, for the app: churches' (Church.image_url) and
saints' (Saint.image_url) point here."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from mekuteriya_backend.database import get_db
from mekuteriya_backend.models import ChurchPhoto, SaintPhoto

router = APIRouter(tags=["photos"])


def _jpeg(photo: ChurchPhoto | SaintPhoto | None) -> Response:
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


@router.get("/church-photos/{church_id}.jpg", response_class=Response)
def church_photo(
    church_id: Annotated[str, Path(pattern=r"^[a-z]+-[A-Za-z0-9]+$", max_length=40)],
    db: Session = Depends(get_db),
) -> Response:
    return _jpeg(db.get(ChurchPhoto, church_id))


@router.get("/saint-photos/{saint_id}.jpg", response_class=Response)
def saint_photo(
    saint_id: Annotated[str, Path(pattern=r"^[a-z0-9-]+$", max_length=80)],
    db: Session = Depends(get_db),
) -> Response:
    return _jpeg(db.get(SaintPhoto, saint_id))
