import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from mekuteriya_backend.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str | None]
    google_sub: Mapped[str | None] = mapped_column(String(255), unique=True)
    # May open the admin pages (/admin). Set only from the server's terminal
    # (python -m mekuteriya_backend.admin.make_admin create), with the admin's
    # own password: separate from the app's password_hash, which the app can
    # change or reset by email; nothing in the app can touch this one.
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    admin_password_hash: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    @property
    def has_password(self) -> bool:
        return self.password_hash is not None


class PendingSignUp(Base):
    __tablename__ = "pending_sign_ups"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str]
    code_hash: Mapped[str]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class PasswordReset(Base):
    __tablename__ = "password_resets"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), unique=True
    )
    code_hash: Mapped[str]
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(default=0)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AdminSession(Base):
    """An admin signed in on the admin pages, in a browser. The cookie holds a
    random token; only its SHA-256 is kept, so a copy of the database can't
    sign anyone in. It ends a day after signing in (expires_at)."""

    __tablename__ = "admin_sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # When the admin last typed their password (signing in counts). A change
    # asks for it again once this is older than admin.security.CONFIRM_FOR.
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AdminAction(Base):
    """What an admin did and when (signed in, edited a story...), for checking later."""

    __tablename__ = "admin_actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    # Kept when the admin's account is deleted: the record of what was done stays.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[str] = mapped_column(String(50))  # e.g. "sign-in"
    detail: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class AppInstall(Base):
    """One phone with the app, counted once however often it is opened. The id
    is a random number the app makes at its first start: no name, email or
    position. With an account if someone signed in on it (an account deleted
    later makes it one without)."""

    __tablename__ = "app_installs"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    app_version: Mapped[str | None] = mapped_column(String(32))
    platform: Mapped[str | None] = mapped_column(String(20))
    first_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    last_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class RateLimitHit(Base):
    __tablename__ = "rate_limit_hits"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(300), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


# ---------- saints and the Synaxarium ----------


class Saint(Base):
    """A saint or feast with its own page, e.g. St. Michael."""

    __tablename__ = "saints"
    __table_args__ = (
        CheckConstraint("monthly_day BETWEEN 1 AND 30", name="saints_monthly_day_range"),
        CheckConstraint(
            "also_monthly_day BETWEEN 1 AND 30", name="saints_also_monthly_day_range"
        ),
    )

    id: Mapped[str] = mapped_column(String(80), primary_key=True)  # e.g. "st-michael"
    monthly_day: Mapped[int | None] = mapped_column(unique=True)  # 12 = every 12th
    # also remembered every month on this day, beside that day's saint of the 30
    # (Abune Estinfase Kristos on the 9th, with St. Thomas)
    also_monthly_day: Mapped[int | None]
    name_am: Mapped[str | None] = mapped_column(String(200))
    name_en: Mapped[str | None] = mapped_column(String(200))
    title_am: Mapped[str | None] = mapped_column(String(300))
    title_en: Mapped[str | None] = mapped_column(String(300))
    about_am: Mapped[str | None] = mapped_column(Text)
    about_en: Mapped[str | None] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(String(500))
    major: Mapped[bool] = mapped_column(default=False)


class Feast(Base):
    """A feast on a fixed day of the year, e.g. Meskel on Meskerem 17.

    annual=True: the yearly feast (ዓመታዊ ክብረ በዓል) of a saint, e.g. ኅዳር ሚካኤል;
    the calendar marks it with a star. Feasts that move with Fasika (Hosanna,
    Siklet, Fasika ...) are not here: the app counts them from Fasika."""

    __tablename__ = "feasts"
    __table_args__ = (
        CheckConstraint("month BETWEEN 1 AND 13", name="feasts_month_range"),
        CheckConstraint("day BETWEEN 1 AND 30", name="feasts_day_range"),
        CheckConstraint("month < 13 OR day <= 6", name="feasts_pagume_day"),  # ጳጉሜን has 5 or 6 days
    )

    id: Mapped[str] = mapped_column(String(80), primary_key=True)  # e.g. "hidar-mikael"
    name_am: Mapped[str | None] = mapped_column(String(200))
    name_en: Mapped[str | None] = mapped_column(String(200))
    month: Mapped[int] = mapped_column(index=True)
    day: Mapped[int]
    annual: Mapped[bool] = mapped_column(default=False)
    # major=True: shown on the calendar; the others are on the saint's page and lists
    major: Mapped[bool] = mapped_column(default=False)
    # annual: whose yearly feast it is. Otherwise (Meskel, Genna ...): the entry
    # whose Synaxarium story on this day tells about the feast, or None.
    saint_id: Mapped[str | None] = mapped_column(
        ForeignKey("saints.id", ondelete="SET NULL")
    )
    # the entry of the day's Synaxarium list that is this feast
    # (Commemoration.position), e.g. "የጌታችን ጥምቀት" for Timket: it gets the candle
    position: Mapped[int | None]


class SynaxariumDay(Base):
    """One day of the Ethiopian year (Meskerem 1 ... Pagume 6)."""

    __tablename__ = "synaxarium_days"
    __table_args__ = (
        CheckConstraint(
            "month BETWEEN 1 AND 13 AND day BETWEEN 1 AND 30 AND (month < 13 OR day <= 6)",
            name="synaxarium_days_valid_date",
        ),
    )

    month: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[int] = mapped_column(primary_key=True)


class Commemoration(Base):
    """One entry of the Synaxarium: who or what is remembered on a day."""

    __tablename__ = "commemorations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["month", "day"],
            ["synaxarium_days.month", "synaxarium_days.day"],
            ondelete="CASCADE",
        ),
        UniqueConstraint(
            "month", "day", "position", name="commemorations_month_day_position_key"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    month: Mapped[int]
    day: Mapped[int]
    position: Mapped[int]  # order in the book: 1, 2, 3 ...
    saint_id: Mapped[str | None] = mapped_column(
        ForeignKey("saints.id", ondelete="SET NULL")
    )
    major: Mapped[bool] = mapped_column(default=False)  # star in the day's list
    name_am: Mapped[str | None] = mapped_column(Text)
    name_en: Mapped[str | None] = mapped_column(Text)
    text_am: Mapped[str | None] = mapped_column(Text)
    text_en: Mapped[str | None] = mapped_column(Text)


class SaintStory(Base):
    """What the Synaxarium tells about one of the 30 monthly saints on one day of the year:
    the saint's yearly feast (ዓመታዊ ክብረ በዓል), e.g. St. Michael on ኅዳር 12.

    On the saint's monthly day the app shows this story instead of the saint's general
    text (Saint.about); in the day's list the entry gets a candle. A row with no text
    only marks the entry (the book names the feast but tells nothing more)."""

    __tablename__ = "saint_stories"
    __table_args__ = (
        CheckConstraint(
            "month BETWEEN 1 AND 13 AND day BETWEEN 1 AND 30 AND (month < 13 OR day <= 6)",
            name="saint_stories_valid_date",
        ),
    )

    saint_id: Mapped[str] = mapped_column(
        ForeignKey("saints.id", ondelete="CASCADE"), primary_key=True
    )
    month: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[int] = mapped_column(primary_key=True)
    # the entry in the day's list (Commemoration.position); None: only in the Amharic book
    position: Mapped[int | None]
    source: Mapped[str | None] = mapped_column(String(300))  # where in the book
    about_am: Mapped[str | None] = mapped_column(Text)
    about_en: Mapped[str | None] = mapped_column(Text)


class Church(Base):
    """An Ethiopian Orthodox Tewahedo church on the map.

    Loaded from data/churches.json (made from OpenStreetMap by
    scripts/fetch_osm_churches.py), with hand fixes from data/church_overrides.json."""

    __tablename__ = "churches"
    __table_args__ = (
        CheckConstraint(
            "latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180",
            name="churches_valid_position",
        ),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # e.g. osm-w123
    source: Mapped[str] = mapped_column(String(20))  # "osm"
    source_ref: Mapped[str | None] = mapped_column(String(40))  # e.g. way/123 in OSM
    # Many churches on the map have no name yet: the app shows a general one.
    name_am: Mapped[str | None] = mapped_column(Text)
    name_en: Mapped[str | None] = mapped_column(Text)
    area_am: Mapped[str | None] = mapped_column(Text)  # neighbourhood, e.g. ቦሌ
    area_en: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str] = mapped_column(String(2))  # ISO code, e.g. ET
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    # the saint (tabot) it is dedicated to
    dedicated_to: Mapped[str | None] = mapped_column(
        ForeignKey("saints.id", ondelete="SET NULL"), index=True
    )
    image_url: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(String(50))
    website: Mapped[str | None] = mapped_column(Text)
    # Hidden by an admin: kept, but the app doesn't show it (GET /churches/{id} is 404).
    hidden: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class ChurchEdit(Base):
    """What an admin changed on a church, kept apart from the churches table so a
    new OpenStreetMap load (load_content churches) puts it back on top. No
    foreign key: it stays even while the church is out of the map data."""

    __tablename__ = "church_edits"

    church_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    # only the fields the admin changed, e.g. {"name_en": "St. Mary Church"}
    fields: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    hidden: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )


class ChurchPhoto(Base):
    """A church's photo, added by an admin. In the database, not on disk: the
    server's disk is wiped on every deploy. Always a JPEG, at most 1600 px, with
    nothing from the phone kept (no GPS position, no camera details)."""

    __tablename__ = "church_photos"

    church_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    jpeg: Mapped[bytes] = mapped_column(LargeBinary)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    # goes up with each new photo, so phones never keep showing an old one
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class TextEdit(Base):
    """One change an admin made to a saint's text or a day story: what it was and
    what it became. All of them together are the history; the newest of each
    field is put back on top of every new load from the files (load_content)."""

    __tablename__ = "text_edits"
    __table_args__ = (
        CheckConstraint("target IN ('saint', 'story', 'feast', 'fast')", name="text_edits_target"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    target: Mapped[str] = mapped_column(String(10))  # saint, story, feast or fast
    # st-michael; st-michael/4/12 (a story); meskel (a feast); abiy-tsom (a fast)
    key: Mapped[str] = mapped_column(String(120), index=True)
    field: Mapped[str] = mapped_column(String(20))  # e.g. about_am
    before: Mapped[str | None] = mapped_column(Text)
    after: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class SaintPhoto(Base):
    """A saint's picture, added by an admin (like ChurchPhoto)."""

    __tablename__ = "saint_photos"

    saint_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    jpeg: Mapped[bytes] = mapped_column(LargeBinary)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ChurchSuggestion(Base):
    """A church a signed-in user says is missing. An admin checks it before it is shown."""

    __tablename__ = "church_suggestions"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')", name="church_suggestions_status"
        ),
        CheckConstraint(
            "(latitude IS NULL) = (longitude IS NULL)", name="church_suggestions_both_or_none"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    area: Mapped[str] = mapped_column(String(200))
    city: Mapped[str] = mapped_column(String(100))
    dedicated_to: Mapped[str | None] = mapped_column(String(100))  # in the user's words
    latitude: Mapped[float | None] = mapped_column(Float)
    longitude: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(10), default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Set when an admin approves or rejects it; approved, the church it became.
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    church_id: Mapped[str | None] = mapped_column(String(80))


class Feedback(Base):
    """An idea, a problem or anything else a user sends from the app. Guests may
    send it too (user_id empty, maybe an email to answer); an admin reads it."""

    __tablename__ = "feedback"
    __table_args__ = (
        CheckConstraint("kind IN ('idea', 'problem', 'other')", name="feedback_kind"),
        CheckConstraint("language IN ('am', 'en')", name="feedback_language"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Deleting the account deletes what they sent, like the rest of their data.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(10))
    message: Mapped[str] = mapped_column(String(2000))
    language: Mapped[str] = mapped_column(String(2))
    email: Mapped[str | None] = mapped_column(String(254))  # guests only, to answer them
    app_version: Mapped[str | None] = mapped_column(String(32))
    platform: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )


class Reminder(Base):
    """A signed-in user's reminder, kept with the account so it survives a new phone.

    The phone itself shows the notifications (they work offline and with the app
    closed); the server keeps the list and works out the dates. One reminder per
    (user, kind, subject), e.g. ("saint", "st-michael").

    The user only chooses what the dates cannot tell. The rest comes from the
    calendar, every year anew (ፋሲካ, ዐቢይ ጾም, ገና ... move):

        kind    repeat   the user gives
        saint   monthly  -                (the saint's day of every month)
        saint   yearly   month
        saint   once     year, month
        feast   yearly   -                (its date in each year)
        feast   once     year
        fast    yearly   -                (the first day of the fast, each year)
        fast    once     year
        custom  daily    -                (e.g. a prayer hour)
        custom  weekly   weekday
        custom  monthly  day
        custom  yearly   month, day
        custom  once     year, month, day
    """

    __tablename__ = "reminders"
    __table_args__ = (
        CheckConstraint("kind IN ('saint', 'feast', 'fast', 'custom')", name="reminders_kind"),
        CheckConstraint(
            "repeat IN ('daily', 'weekly', 'monthly', 'yearly', 'once')", name="reminders_repeat"
        ),
        # only a reminder the user writes has its own title
        CheckConstraint("(kind = 'custom') = (title IS NOT NULL)", name="reminders_custom_title"),
        CheckConstraint("(repeat = 'weekly') = (weekday IS NOT NULL)", name="reminders_weekday"),
        CheckConstraint("(repeat = 'once') = (year IS NOT NULL)", name="reminders_once_year"),
        CheckConstraint("weekday BETWEEN 1 AND 7", name="reminders_weekday_range"),
        CheckConstraint("month BETWEEN 1 AND 13", name="reminders_month"),
        CheckConstraint("day BETWEEN 1 AND 30", name="reminders_day"),
        CheckConstraint("lead_days IN (0, 1, 3, 7)", name="reminders_lead_days"),
        CheckConstraint("hour BETWEEN 0 AND 23", name="reminders_hour"),
        CheckConstraint("minute BETWEEN 0 AND 59", name="reminders_minute"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(10), primary_key=True)
    # a saint, feast or fast id, or (custom) an id the phone makes up
    subject_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    title: Mapped[str | None] = mapped_column(String(100))  # custom reminders only
    repeat: Mapped[str] = mapped_column(String(10))
    weekday: Mapped[int | None]  # 1 = Monday ... 7 = Sunday (as in Dart)
    year: Mapped[int | None]  # Ethiopian
    month: Mapped[int | None]  # Ethiopian, 13 = ጳጉሜን
    day: Mapped[int | None]
    lead_days: Mapped[int] = mapped_column(default=0)  # 0 = on the day, 1 = the day before ...
    hour: Mapped[int] = mapped_column(default=7)  # in the phone's own time zone
    minute: Mapped[int] = mapped_column(default=0)
    enabled: Mapped[bool] = mapped_column(default=True)  # off: kept, but no notification
    # the user's own words, shown in the notification, e.g. "bring candles"
    note: Mapped[str | None] = mapped_column(String(200))
    # clock_timestamp(), not now(): the real time of each save, so "newest first"
    # also holds for saves in one transaction
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.clock_timestamp()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.clock_timestamp(),
        onupdate=func.clock_timestamp(),
    )
