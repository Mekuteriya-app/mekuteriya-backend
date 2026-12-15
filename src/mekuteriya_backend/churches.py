from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from mekuteriya_backend import rate_limit
from mekuteriya_backend.database import get_db
from mekuteriya_backend.dependencies import (
    cache_for_one_hour,
    cache_privately_for_one_hour,
    get_current_user,
)
from mekuteriya_backend.models import Church, ChurchSuggestion, User
from mekuteriya_backend.schemas import (
    ChurchOut,
    ChurchSuggestionIn,
    ChurchSuggestionOut,
    GeoPointOut,
    Localized,
)

router = APIRouter(prefix="/churches", tags=["churches"])

# Where the list starts when the phone does not send its position (the app's
# GeoPoint.addisAbaba).
ADDIS_ABABA = (9.0108, 38.7613)
EARTH_RADIUS_KM = 6371.0
# Churches farther than this are not "nearby": the list is empty instead, and the
# app can ask the user to suggest a church.
MAX_DISTANCE_KM = 100.0


def distance_km(lat: float, lng: float) -> ColumnElement[float]:
    """Distance from (lat, lng) to each church, in km, computed by PostgreSQL
    (the haversine formula: the shortest way over the earth's surface)."""
    dlat = func.radians(Church.latitude - lat)
    dlng = func.radians(Church.longitude - lng)
    a = func.power(func.sin(dlat / 2), 2) + func.cos(func.radians(lat)) * func.cos(
        func.radians(Church.latitude)
    ) * func.power(func.sin(dlng / 2), 2)
    # least(1, a): rounding must never give asin a number above 1
    return 2 * EARTH_RADIUS_KM * func.asin(func.sqrt(func.least(1.0, a)))


def church_out(church: Church, km: float | None) -> ChurchOut:
    has_area = church.area_am is not None or church.area_en is not None
    return ChurchOut(
        id=church.id,
        name=Localized(am=church.name_am, en=church.name_en),
        location=GeoPointOut(latitude=church.latitude, longitude=church.longitude),
        area=Localized(am=church.area_am, en=church.area_en) if has_area else None,
        city=church.city,
        country=church.country,
        dedicated_to=church.dedicated_to,
        distance_km=round(km, 2) if km is not None else None,
        image_url=church.image_url,
        phone=church.phone,
        website=church.website,
        source=church.source,
    )


@router.get("/nearby", dependencies=[Depends(cache_privately_for_one_hour)])
def nearby(
    lat: Annotated[float | None, Query(ge=-90, le=90, description="the phone's position")] = None,
    lng: Annotated[float | None, Query(ge=-180, le=180)] = None,
    saint: Annotated[
        str | None, Query(max_length=80, description="only churches of this saint, e.g. st-michael")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 10,
    db: Session = Depends(get_db),
) -> list[ChurchOut]:
    """The nearest churches first, up to 100 km away. Without a position the list
    starts from the centre of Addis Ababa and has no distances."""
    if (lat is None) != (lng is None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Give both lat and lng, or neither."
        )
    origin = (lat, lng) if lat is not None and lng is not None else ADDIS_ABABA
    km = distance_km(*origin).label("km")
    query = select(Church, km).order_by(km, Church.id).limit(limit)
    if saint is not None:
        query = query.where(Church.dedicated_to == saint)
    if lat is not None:
        query = query.where(km <= MAX_DISTANCE_KM)
    return [
        church_out(church, distance if lat is not None else None)
        for church, distance in db.execute(query)
    ]


@router.get("/{church_id}", dependencies=[Depends(cache_for_one_hour)])
def get_church(church_id: str, db: Session = Depends(get_db)) -> ChurchOut:
    church = db.get(Church, church_id)
    if church is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Church not found.")
    return church_out(church, None)


@router.post("/suggestions", status_code=status.HTTP_201_CREATED)
def suggest_church(
    body: ChurchSuggestionIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChurchSuggestionOut:
    """A church that is missing from the map. It waits for an admin's check."""
    rate_limit.limit(db, f"church-suggestion:{user.id}", rate_limit.CHURCH_SUGGESTIONS)
    suggestion = ChurchSuggestion(user_id=user.id, **body.model_dump())
    db.add(suggestion)
    db.commit()
    return ChurchSuggestionOut(id=suggestion.id, status=suggestion.status)
