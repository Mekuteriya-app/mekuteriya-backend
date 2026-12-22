"""The church form, shared by the Suggestions and Churches pages."""

import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from mekuteriya_backend.church_changes import EDITABLE
from mekuteriya_backend.churches_osm import position_problem
from mekuteriya_backend.models import Church, Saint


class ChurchForm(BaseModel):
    """A church as the admin checked it."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name_am: str | None = Field(None, max_length=200)
    name_en: str | None = Field(None, max_length=200)
    area_am: str | None = Field(None, max_length=200)
    area_en: str | None = Field(None, max_length=200)
    city: str | None = Field(None, max_length=100)
    country: str = Field(pattern=r"^[A-Z]{2}$")
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    dedicated_to: str | None = Field(None, max_length=80)

    @model_validator(mode="before")
    @classmethod
    def _blanks_are_none(cls, data: dict) -> dict:
        return {k: (v.strip() or None) if isinstance(v, str) else v for k, v in data.items()}

    @model_validator(mode="after")
    def _named(self) -> ChurchForm:
        if not (self.name_am or self.name_en):
            raise ValueError("Give the church a name, in Amharic or English.")
        if problem := position_problem(self.country, self.latitude, self.longitude):
            raise ValueError(problem)
        return self

    def values(self) -> dict:
        """For the database: the position rounded to about 10 cm."""
        values = self.model_dump()
        values["latitude"], values["longitude"] = round(self.latitude, 6), round(self.longitude, 6)
        return values


def form_data(**fields: str) -> dict:
    """What the admin typed, kept to show the form again after a mistake."""
    data = {f: fields.get(f, "") for f in EDITABLE}
    data["country"] = data["country"].strip().upper()
    return data


def form_from_church(church: Church) -> dict:
    return {f: "" if getattr(church, f) is None else str(getattr(church, f)) for f in EDITABLE}


def check(db: Session, data: dict) -> ChurchForm | str:
    """The checked church, or what is wrong, in words for the admin."""
    try:
        church = ChurchForm.model_validate(data)
    except ValidationError as error:
        return _first_problem(error)
    if church.dedicated_to and db.get(Saint, church.dedicated_to) is None:
        return "Choose the saint from the list."
    return church


def saints(db: Session) -> list[Saint]:
    return list(db.scalars(select(Saint).order_by(Saint.name_en, Saint.id)))


_FIELD_NAMES = {
    "name_am": "Amharic name", "name_en": "English name", "area_am": "Amharic area",
    "area_en": "English area", "city": "City", "country": "Country",
    "latitude": "Latitude", "longitude": "Longitude",
}


def _first_problem(error: ValidationError) -> str:
    first = error.errors()[0]
    field = _FIELD_NAMES.get(str(first["loc"][0]) if first["loc"] else "", "")
    if field in ("Latitude", "Longitude"):
        return f"{field}: give a number like 9.012345 (copy it from a map)."
    if field == "Country":
        return "Country: two capital letters, e.g. ET, ER, US."
    message = re.sub(r"^Value error, ", "", first["msg"])
    return f"{field}: {message}" if field else message
