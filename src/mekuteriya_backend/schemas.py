import uuid
from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class SignUpRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class ConfirmSignUpRequest(BaseModel):
    email: EmailStr
    code: str = Field(pattern=r"^\d{6}$")
    # The password chosen at sign-up, sent again: the code proves who owns
    # the inbox, the password proves who chose it.
    password: str = Field(max_length=128)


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


class MonthDay(BaseModel):
    month: int
    day: int


class AboutFrom(BaseModel):
    """The day in each book that a saint's About text comes from (null: the saint's
    own text, or no text). The story says "on this day", so the app names its day."""

    am: MonthDay | None
    en: MonthDay | None


class SaintOut(BaseModel):
    id: str
    monthly_day: int | None
    # not one of the 30, but remembered on this day of every month too
    # (Abune Estinfase Kristos on the 9th)
    also_monthly_day: int | None
    name: Localized
    title: Localized
    about: Localized  # who the saint is (general: true on every month's day)
    about_from: AboutFrom
    image_url: str | None
    major: bool


class CommemorationSummary(BaseModel):
    id: int
    position: int
    name: Localized
    major: bool
    saint_id: str | None  # set when this entry is the yearly feast of one of the 30 saints
    annual: bool  # that saint's yearly feast (ዓመታዊ ክብረ በዓል)
    # a feast: one the book names so ("… በዓል", "Festival of …"), or a saint's
    # yearly feast (annual). Shown bold, with a candle.
    feast: bool
    # Which languages have the book's text: the Amharic book gives only the names,
    # so a name with no text in the reader's language is not a link.
    has_text: LanguageFlags


class CommemorationFoundOut(CommemorationSummary):
    """A search result: who is remembered, and on which day of the year."""

    month: int
    day: int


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
    # annual: whose feast it is; otherwise the entry whose story that day tells about it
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


class DailyOut(BaseModel):
    """One day for the phone's morning "today's saint" notification."""

    date: DateOut
    saint: SaintSummary | None  # the monthly saint of this day
    # Everyone the Synaxarium remembers on this day, in the book's order (names only)
    remembered: list[CommemorationSummary]
    feasts: list[YearFeastOut]  # this day's feasts in this year
    fast: Localized | None  # the name of the fasting season this day is in
    wednesday_friday_fast: bool


class SynaxariumDayOut(DayBase):
    """One day in /synaxarium/{month}/{day}: everything the day page shows."""

    saint: SaintOut | None
    # What to show about that saint on this day, per language: the book's story of this
    # day (the saint's yearly feast; saint_story_today is true in that language),
    # otherwise the saint's general text.
    saint_about: Localized | None
    fast: FastOut | None  # the fasting season this day is in, with its text
    # also remembered every month on this day, beside the day's saint (shown
    # after it, in the day's list)
    also_monthly: list[SaintSummary]
    commemorations: list[CommemorationSummary]


# ---------- churches ----------


class GeoPointOut(BaseModel):
    latitude: float
    longitude: float


class ChurchHereOut(BaseModel):
    """Another church in the same place (one compound with two tabots, or the
    same church mapped twice)."""

    id: str
    name: Localized
    dedicated_to: str | None
    saint_name: Localized | None


class ChurchOut(BaseModel):
    id: str
    name: Localized  # both None: the map has no name yet (the app shows a general one)
    location: GeoPointOut
    area: Localized | None  # neighbourhood, e.g. ቦሌ / Bole
    city: str | None
    country: str  # ISO code, e.g. ET
    dedicated_to: str | None  # the saint's id (tabot), e.g. st-michael
    # that saint's name, so the app can name the church in either language
    saint_name: Localized | None = None
    # the other churches within 150 m: shown on this church's card, not as cards of their own
    also_here: list[ChurchHereOut] = []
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


# ---------- feedback ----------

FEEDBACK_MAX_LENGTH = 2000  # characters (Unicode code points; an emoji may be 2 or more)



def _lower_platform(value: object) -> object:
    """Flutter names platforms "android", "iOS", "macOS": one spelling here."""
    return value.lower() if isinstance(value, str) else value

class FeedbackIn(BaseModel):
    """What the app's feedback form sends. Guests may add an email to be answered."""

    model_config = ConfigDict(str_strip_whitespace=True)

    kind: Literal["idea", "problem", "other"]
    message: str = Field(min_length=1, max_length=FEEDBACK_MAX_LENGTH)
    language: Literal["am", "en"]
    email: EmailStr | None = Field(None, max_length=254)
    app_version: str | None = Field(None, max_length=32, pattern=r"^[0-9A-Za-z.+\-]+$")  # "1.0.0+3"
    platform: str | None = Field(None, max_length=20, pattern=r"^[a-z]+$")  # "android"
    _platform = field_validator("platform", mode="before")(_lower_platform)

    @field_validator("email", mode="before")
    @classmethod
    def _empty_email_is_none(cls, email: object) -> object:
        return None if isinstance(email, str) and not email.strip() else email


class FeedbackOut(BaseModel):
    id: uuid.UUID


# ---------- app opens (counting phones) ----------


class AppOpenIn(BaseModel):
    """Sent by the app when it opens: its install id, a random UUID it made at
    its first start and keeps (no name, email or position)."""

    install_id: uuid.UUID
    app_version: str | None = Field(None, max_length=32, pattern=r"^[0-9A-Za-z.+\-]+$")
    platform: str | None = Field(None, max_length=20, pattern=r"^[a-z]+$")
    _platform = field_validator("platform", mode="before")(_lower_platform)


# ---------- reminders ----------

ReminderKind = Literal["saint", "feast", "fast", "custom"]
ReminderRepeat = Literal["daily", "weekly", "monthly", "yearly", "once"]


NOTE_MAX_LENGTH = 200  # the app's limit too (Reminder.noteMaxLength)


class ReminderIn(BaseModel):
    """A reminder as the phone sends it. What it is for comes from the URL:
    PUT /reminders/{kind}/{subject_id}. Which of weekday/year/month/day to give
    depends on kind and repeat (see models.Reminder); the server works out the
    rest from the calendar."""

    model_config = ConfigDict(str_strip_whitespace=True)

    repeat: ReminderRepeat
    title: str | None = Field(None, min_length=1, max_length=100)  # custom only, e.g. "ቅዳሴ"
    weekday: int | None = Field(None, ge=1, le=7)  # 1 = Monday ... 7 = Sunday
    year: int | None = Field(None, ge=1892, le=2091)  # Ethiopian
    month: int | None = Field(None, ge=1, le=13)
    day: int | None = Field(None, ge=1, le=30)
    lead_days: Literal[0, 1, 3, 7] = 0  # on the day, the day before, 3 days or a week before
    hour: int = Field(7, ge=0, le=23)  # the phone's own time
    minute: int = Field(0, ge=0, le=59)
    enabled: bool = True
    # The user's own words for the notification. Empty or left out: no note.
    note: str | None = Field(None, max_length=NOTE_MAX_LENGTH)

    @field_validator("note")
    @classmethod
    def _empty_note_is_none(cls, note: str | None) -> str | None:
        return note or None


class ReminderOut(BaseModel):
    kind: ReminderKind
    subject_id: str
    # the saint's, feast's or fast's name; for a custom reminder, its title in both
    name: Localized
    repeat: ReminderRepeat
    weekday: int | None
    year: int | None
    month: int | None
    day: int | None
    lead_days: int
    hour: int
    minute: int
    enabled: bool
    note: str | None
    updated_at: datetime
    # The next days this reminder is FOR (the notification comes lead_days before,
    # at hour:minute), from the calendar of each year. Empty once a one-time
    # reminder is past. The phone schedules its notifications from these.
    next_dates: list[DateOut]
