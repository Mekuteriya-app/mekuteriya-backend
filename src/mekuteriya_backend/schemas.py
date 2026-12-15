import uuid
from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator


class SignUpRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class ConfirmSignUpRequest(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")


class EmailRequest(BaseModel):
    email: EmailStr


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    has_password: bool



class SignInRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=128)


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut



class VerifyResetCodeRequest(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")


class ResetTokenResponse(BaseModel):
    reset_token: str


class ResetPasswordRequest(BaseModel):
    reset_token: str
    password: str = Field(min_length=8, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class GoogleSignInRequest(BaseModel):
    id_token: str = Field(max_length=4096)


class DeleteAccountRequest(BaseModel):
    password: str | None = Field(default=None, max_length=128)
    google_id_token: str | None = Field(default=None, max_length=4096)


# ---------- saints and the Synaxarium ----------


class Localized(BaseModel):
    """Text in both app languages. null = not available yet in that language."""

    am: str | None
    en: str | None


class LanguageFlags(BaseModel):
    am: bool
    en: bool


class SaintOut(BaseModel):
    id: str
    monthly_day: int | None
    name: Localized
    title: Localized
    about: Localized  # who the saint is (general: true on every month's day)
    image_url: str | None
    major: bool


class CommemorationSummary(BaseModel):
    id: int
    position: int
    name: Localized
    major: bool
    saint_id: str | None  # set when this entry is the yearly feast of one of the 30 saints
    annual: bool  # that saint's yearly feast (ዓመታዊ ክብረ በዓል): bold, with a candle


class CommemorationOut(CommemorationSummary):
    month: int
    day: int
    text: Localized
    story: Localized | None  # for a yearly feast: the checked part of the text (also Amharic)


class DateOut(BaseModel):
    """An Ethiopian date and the same day in the Gregorian calendar."""

    year: int
    month: int
    day: int
    gregorian: date


class FeastOut(BaseModel):
    id: str
    name: Localized
    month: int
    day: int
    annual: bool  # a saint's yearly feast (ዓመታዊ ክብረ በዓል): the calendar's star
    major: bool  # shown on the calendar (the others: on the saint's page and in lists)
    saint_id: str | None


class YearFeastOut(FeastOut):
    date: DateOut  # this year's date (ገና and the feasts counted from ፋሲካ move)
    movable: bool  # counted from ፋሲካ


class FastOut(BaseModel):
    id: str
    name: Localized
    start: DateOut
    end: DateOut  # the last day of fasting
    days: int
    about: Localized  # from the Synaxarium, where the book explains the fast


class ObservancesOut(BaseModel):
    """Everything that depends on the year (ባሕረ ሐሳብ)."""

    year: int
    evangelist: str  # ዘመነ ዮሐንስ / ማቴዎስ / ማርቆስ / ሉቃስ
    fasika: DateOut
    feasts: list[YearFeastOut]
    fasts: list[FastOut]  # the Wednesday and Friday fast is marked on each calendar day


class SaintSummary(BaseModel):
    """A saint as the month calendar shows it: no long texts (those are on /saints)."""

    id: str
    monthly_day: int | None
    name: Localized
    image_url: str | None
    major: bool


class DayBase(BaseModel):
    """The fields every day has, in the month calendar and on the day page."""

    month: int
    day: int
    date: DateOut
    saint_story_today: LanguageFlags  # the book has the saint's own story for this day
    feasts: list[YearFeastOut]  # this day's feasts in this year
    fast_id: str | None  # the fasting season this day is in (texts: /observances/{year})
    wednesday_friday_fast: bool  # ጾመ ድኅነት (not in the 50 days after ፋሲካ, nor on ገና and ጥምቀት)


class CalendarDayOut(DayBase):
    """One day in /calendar/{month}: small, because a month has 30 of them."""

    saint: SaintSummary | None  # the monthly saint shown in the calendar


class SynaxariumDayOut(DayBase):
    """One day in /synaxarium/{month}/{day}: everything the day page shows."""

    saint: SaintOut | None
    # What to show about that saint on this day, per language: the book's story of this
    # day (the saint's yearly feast; saint_story_today is true in that language),
    # otherwise the saint's general text.
    saint_about: Localized | None
    fast: FastOut | None  # the fasting season this day is in, with its text
    commemorations: list[CommemorationSummary]


# ---------- churches ----------


class GeoPointOut(BaseModel):
    latitude: float
    longitude: float


class ChurchOut(BaseModel):
    id: str
    name: Localized  # both None: the map has no name yet (the app shows a general one)
    location: GeoPointOut
    area: Localized | None  # neighbourhood, e.g. ቦሌ / Bole
    city: str | None
    country: str  # ISO code, e.g. ET
    dedicated_to: str | None  # the saint's id (tabot), e.g. st-michael
    distance_km: float | None  # from the given position; None when none was given
    image_url: str | None
    phone: str | None
    website: str | None
    # where the data comes from; "osm": show "© OpenStreetMap contributors"
    source: str


class ChurchSuggestionIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)  # "  " is not a name

    name: str = Field(min_length=2, max_length=200)
    area: str = Field(min_length=1, max_length=200)  # neighbourhood or kebele
    city: str = Field(min_length=1, max_length=100)
    dedicated_to: str | None = Field(None, max_length=100)  # the saint, in the user's words
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    note: str | None = Field(None, max_length=1000)  # e.g. "behind the post office"

    @model_validator(mode="after")
    def both_or_neither(self) -> Self:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Give both latitude and longitude, or neither.")
        return self


class ChurchSuggestionOut(BaseModel):
    id: uuid.UUID
    status: str  # "pending" until an admin checks it


# ---------- reminders ----------

ReminderKind = Literal["saint", "feast", "fast", "custom"]


class ReminderIn(BaseModel):
    """A reminder as the phone sends it. Which saint, feast or fast it is for
    comes from the URL: PUT /reminders/{kind}/{subject_id}.

    Repeats: every month on `day` (month and year null; saints and custom only),
    every year on month/day (year null), or once on year/month/day.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str | None = Field(None, min_length=1, max_length=100)  # custom only, e.g. "ቅዳሴ"
    month: int | None = Field(None, ge=1, le=13)
    year: int | None = Field(None, ge=1892, le=2091)
    day: int = Field(ge=1, le=30)
    lead_days: Literal[0, 1, 3, 7] = 0  # on the day, the day before, 3 days or a week before
    hour: int = Field(7, ge=0, le=23)  # the phone's own time
    minute: int = Field(0, ge=0, le=59)
    enabled: bool = True

    @model_validator(mode="after")
    def a_real_day(self) -> Self:
        if self.year is not None and self.month is None:
            raise ValueError("A one-time reminder needs its month too.")
        if self.month == 13 and self.day > 6:
            raise ValueError("ጳጉሜን has at most 6 days.")
        return self


class ReminderOut(BaseModel):
    kind: ReminderKind
    subject_id: str
    # the saint's, feast's or fast's name; for a custom reminder, its title in both
    name: Localized
    month: int | None
    year: int | None
    day: int
    lead_days: int
    hour: int
    minute: int
    enabled: bool
    updated_at: datetime
