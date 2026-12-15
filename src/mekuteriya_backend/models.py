import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from mekuteriya_backend.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str | None]
    google_sub: Mapped[str | None] = mapped_column(String(255), unique=True)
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
    )

    id: Mapped[str] = mapped_column(String(80), primary_key=True)  # e.g. "st-michael"
    monthly_day: Mapped[int | None] = mapped_column(unique=True)  # 12 = every 12th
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
    saint_id: Mapped[str | None] = mapped_column(
        ForeignKey("saints.id", ondelete="SET NULL")
    )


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
