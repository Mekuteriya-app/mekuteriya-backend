import math
from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.orm import Session

from mekuteriya_backend import rate_limit
from mekuteriya_backend.churches_osm import SAME_PLACE_KM, km_between
from mekuteriya_backend.database import get_db
from mekuteriya_backend.dependencies import (
    cache_for_one_hour,
    cache_privately_for_one_hour,
    get_current_user,
)
from mekuteriya_backend.models import Church, ChurchSuggestion, Saint, User
from mekuteriya_backend.schemas import (
    ChurchHereOut,
    ChurchOut,
    ChurchSuggestionIn,
    ChurchSuggestionOut,
    GeoPointOut,
    Localized,
)
from mekuteriya_backend.search_cache import names_to_search
from mekuteriya_backend.search_text import forms_match, query_words, word_forms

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


SaintNames = dict[str, Localized]


def saint_names(db: Session, churches: list[Church]) -> SaintNames:
    """The names of the saints [churches] are dedicated to, by saint id."""
    ids = {c.dedicated_to for c in churches if c.dedicated_to is not None}
    if not ids:
        return {}
    rows = db.execute(select(Saint.id, Saint.name_am, Saint.name_en).where(Saint.id.in_(ids)))
    return {id_: Localized(am=am, en=en) for id_, am, en in rows}


def _position(church: Church) -> dict:
    return {"latitude": church.latitude, "longitude": church.longitude}


def _names_count(church: Church) -> int:
    """In how many languages the church is named (0, 1 or 2)."""
    return (church.name_am is not None) + (church.name_en is not None)


def group_same_place(rows: list[tuple[Church, float]]) -> list[list[tuple[Church, float]]]:
    """Puts churches within 150 m of each other on one card: a compound with two
    tabots (e.g. Arsema and Abune Gebre Menfes Kidus side by side), or a church
    mapped twice. [rows] are nearest first, and so are the groups (by the
    distance of the church that stands for each). That church is the same from
    every side: one named in both languages first, then one named in one (Bole
    Medhane Alem leads, not its second pin "St. Madihanialem" with no Amharic
    name), then by id, never the nearer one. Otherwise
    the card's name and distance would change with where the user stands."""
    groups: list[list[tuple[Church, float]]] = []
    for church, km in rows:
        # Only a group starting at most 150 m nearer can be within 150 m.
        place = next(
            (
                group
                for group in reversed(groups)
                if group[0][1] >= km - SAME_PLACE_KM
                and km_between(_position(group[0][0]), _position(church)) <= SAME_PLACE_KM
            ),
            None,
        )
        if place is None:
            groups.append([(church, km)])
        else:
            place.append((church, km))
    steady = [sorted(group, key=lambda row: (-_names_count(row[0]), row[0].id)) for group in groups]
    return sorted(steady, key=lambda group: (group[0][1], group[0][0].id))


def church_out(
    church: Church,
    km: float | None,
    saints: SaintNames | None = None,
    also_here: Sequence[Church] = (),
) -> ChurchOut:
    saints = saints or {}
    has_area = church.area_am is not None or church.area_en is not None
    return ChurchOut(
        id=church.id,
        name=Localized(am=church.name_am, en=church.name_en),
        location=GeoPointOut(latitude=church.latitude, longitude=church.longitude),
        area=Localized(am=church.area_am, en=church.area_en) if has_area else None,
        city=church.city,
        country=church.country,
        dedicated_to=church.dedicated_to,
        saint_name=saints.get(church.dedicated_to) if church.dedicated_to else None,
        also_here=[
            ChurchHereOut(
                id=other.id,
                name=Localized(am=other.name_am, en=other.name_en),
                dedicated_to=other.dedicated_to,
                saint_name=saints.get(other.dedicated_to) if other.dedicated_to else None,
            )
            # unnamed ones are the same church mapped twice: nothing to add
            for other in also_here
            if _names_count(other)
        ],
        distance_km=round(km, 2) if km is not None else None,
        image_url=church.image_url,
        phone=church.phone,
        website=church.website,
        source=church.source,
    )


# Never more rows than this for one list (there are ~5,400 churches in all).
NEARBY_MAX_ROWS = 8000


def _nearest_groups(db: Session, query: Select, limit: int) -> list[list[tuple[Church, float]]]:
    """The [limit] nearest cards, each with all its churches. Extra rows are read
    (some join a nearer church's card), and more again while a row not read yet
    could still join one of the cards: many pins in one compound."""
    fetch = limit * 3
    while True:
        rows = [(church, distance) for church, distance in db.execute(query.limit(fetch))]
        groups = group_same_place(rows)[:limit]
        if len(rows) < fetch or fetch >= NEARBY_MAX_ROWS:
            return groups
        # A church not read yet is at least as far as the last row read: it can
        # only join a card whose churches start within 150 m of it.
        if len(groups) == limit and rows[-1][1] > max(g[0][1] for g in groups) + SAME_PLACE_KM:
            return groups
        fetch *= 4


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
    starts from the centre of Addis Ababa and has no distances. Churches within
    150 m of each other come as one, with the others in `also_here`."""
    if (lat is None) != (lng is None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Give both lat and lng, or neither."
        )
    origin = (lat, lng) if lat is not None and lng is not None else ADDIS_ABABA
    km = distance_km(*origin).label("km")
    query = select(Church, km).where(Church.hidden.is_(False)).order_by(km, Church.id)
    if saint is not None:
        query = query.where(Church.dedicated_to == saint)
    if lat is not None:
        query = query.where(km <= MAX_DISTANCE_KM)
    groups = _nearest_groups(db, query, limit)
    saints = saint_names(db, [church for group in groups for church, _ in group])
    return [
        church_out(
            group[0][0],
            group[0][1] if lat is not None else None,
            saints,
            [church for church, _ in group[1:]],
        )
        for group in groups
    ]


SEARCH_RESULTS = 50


@router.get("/search", dependencies=[Depends(cache_privately_for_one_hour)])
def search(
    request: Request,
    q: Annotated[str, Query(min_length=2, max_length=80, description="church, saint, area or city")],
    lat: Annotated[float | None, Query(ge=-90, le=90, description="the phone's position")] = None,
    lng: Annotated[float | None, Query(ge=-180, le=180)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = SEARCH_RESULTS,
    db: Session = Depends(get_db),
) -> list[ChurchOut]:
    """Every church in the app, at any distance (the nearby list stops at 100 km),
    whose name, saint, area or city has the words of [q], as the app's own search
    finds them. Nearest first when the position is given, else by name."""
    if (lat is None) != (lng is None):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Give both lat and lng, or neither."
        )
    rate_limit.limit(db, f"church-search:{rate_limit.client_ip(request)}", rate_limit.SEARCHES_PER_IP)
    db.commit()
    words = query_words(q)
    if not words:
        return []
    # Only the words are compared here: whole churches are read just for the ones found.
    ready = word_forms(words)
    found = [church_id for church_id, forms in names_to_search(db) if forms_match(ready, forms)]
    if not found:
        return []
    found = found[:2000]  # "st" alone matches nearly every church: enough to sort
    if lat is not None and lng is not None:
        km = distance_km(lat, lng).label("km")
        rows = db.execute(
            select(Church, km)
            .where(Church.id.in_(found), Church.hidden.is_(False))  # hidden just now: still out
            .order_by(km, Church.id)
            .limit(limit)
        ).all()
    else:
        order = func.coalesce(Church.name_en, Church.name_am).nulls_last()
        rows = [(c, None) for c in db.scalars(
            select(Church)
            .where(Church.id.in_(found), Church.hidden.is_(False))
            .order_by(order, Church.id)
            .limit(limit)
        )]
    names = saint_names(db, [church for church, _ in rows])
    return [church_out(church, distance, names) for church, distance in rows]


@router.get("/{church_id}", dependencies=[Depends(cache_for_one_hour)])
def get_church(church_id: str, db: Session = Depends(get_db)) -> ChurchOut:
    church = db.get(Church, church_id)
    if church is None or church.hidden:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Church not found.")
    # The churches in the same place (about 0.0015 degrees is 150 m or more).
    box = 0.0015 / max(0.1, math.cos(math.radians(church.latitude)))
    around = db.scalars(
        select(Church)
        .where(
            Church.id != church.id,
            Church.hidden.is_(False),
            Church.latitude.between(church.latitude - 0.0015, church.latitude + 0.0015),
            Church.longitude.between(church.longitude - box, church.longitude + box),
        )
        .order_by(Church.id)
    ).all()
    also_here = [
        other
        for other in around
        if km_between(_position(church), _position(other)) <= SAME_PLACE_KM
    ]
    return church_out(church, None, saint_names(db, [church, *also_here]), also_here)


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
