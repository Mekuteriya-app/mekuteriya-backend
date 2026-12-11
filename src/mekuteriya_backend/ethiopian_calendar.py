"""The Ethiopian calendar and the feasts and fasts that change every year (ባሕረ ሐሳብ).

- A year has 12 months of 30 days and ጳጉሜን (5 days, 6 in ዘመነ ሉቃስ).
- ፋሲካ (Easter) moves every year; many feasts and fasts are counted from it.
- ገና is always on 7 January: ታኅሣሥ 29, or ታኅሣሥ 28 in ዘመነ ዮሐንስ (the year after
  a ጳጉሜን 6).

Dates are converted through the Julian Day Number, like the Flutter app does.
"""

from dataclasses import dataclass
from datetime import date, timedelta

PAGUME = 13
EVANGELISTS = ("ዮሐንስ", "ማቴዎስ", "ማርቆስ", "ሉቃስ")  # year % 4 = 0, 1, 2, 3

_EPOCH = 1723856  # Julian Day Number offset of the Amete Mihret era
_ORDINAL_TO_JDN = 1721425  # date.toordinal() + this = Julian Day Number


@dataclass(frozen=True, order=True)
class EthiopianDate:
    year: int
    month: int
    day: int

    def __post_init__(self) -> None:
        if not 1 <= self.month <= 13 or not 1 <= self.day <= days_in_month(self.year, self.month):
            raise ValueError(f"no such Ethiopian date: {self}")

    @classmethod
    def from_gregorian(cls, d: date) -> "EthiopianDate":
        jdn = d.toordinal() + _ORDINAL_TO_JDN
        r = (jdn - _EPOCH) % 1461
        n = r % 365 + 365 * (r // 1460)
        year = 4 * ((jdn - _EPOCH) // 1461) + r // 365 - r // 1460
        return cls(year, n // 30 + 1, n % 30 + 1)

    def to_gregorian(self) -> date:
        jdn = _EPOCH + 365 + 365 * (self.year - 1) + self.year // 4 + 30 * self.month + self.day - 31
        return date.fromordinal(jdn - _ORDINAL_TO_JDN)

    def plus(self, days: int) -> "EthiopianDate":
        return EthiopianDate.from_gregorian(self.to_gregorian() + timedelta(days=days))


def days_in_month(year: int, month: int) -> int:
    if month < PAGUME:
        return 30
    return 6 if year % 4 == 3 else 5  # ጳጉሜን 6 in ዘመነ ሉቃስ


def evangelist(year: int) -> str:
    """ዘመነ ዮሐንስ / ማቴዎስ / ማርቆስ / ሉቃስ."""
    return EVANGELISTS[year % 4]


def fasika(year: int) -> EthiopianDate:
    """ፋሲካ of an Ethiopian year: the same day as Orthodox Easter.

    Julian computus (Meeus); the Julian date is moved to the Gregorian calendar
    by adding 13 days (right for 1900-2099, Ethiopian years 1892-2091)."""
    g = year + 8  # ፋሲካ of 2017 is in April 2025
    a, b, c = g % 4, g % 7, g % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month, day = divmod(d + e + 114, 31)
    return EthiopianDate.from_gregorian(date(g, month, day + 1) + timedelta(days=13))


def genna(year: int) -> EthiopianDate:
    """ገና: 7 January, which is ታኅሣሥ 28 in ዘመነ ዮሐንስ and ታኅሣሥ 29 otherwise."""
    return EthiopianDate(year, 4, 28 if year % 4 == 0 else 29)


def gehad(year: int) -> EthiopianDate:
    """The day of the ገሀድ fast (fasting until evening before ጥምቀት).

    The Synaxarium, ጥር 10: it is ጥር 10; but when ጥር 10 is a Saturday or a Sunday
    one cannot fast until evening, so the fast is kept on the Friday before
    ("በዋዜማው ዓርብ እስከ ምሽት ይጹሙ"), and on ጥር 10 itself only animal food
    (ጥሉላት) is not eaten. (The English translation says Wednesday; we follow the
    Amharic book.)"""
    tir_10 = EthiopianDate(year, 5, 10)
    weekday = tir_10.to_gregorian().weekday()  # Saturday = 5, Sunday = 6
    return tir_10.plus(-(weekday - 4)) if weekday >= 5 else tir_10


# ---------- the year's feasts and fasts ----------


@dataclass(frozen=True)
class Movable:
    id: str
    name_am: str
    name_en: str
    days_from_fasika: int


# Feasts counted from ፋሲካ
MOVABLE_FEASTS = [
    Movable("hosanna", "ሆሣዕና", "Hosanna (Palm Sunday)", -7),
    Movable("siklet", "ስቅለት", "Siklet (Good Friday)", -2),
    Movable("fasika", "ፋሲካ (ትንሣኤ)", "Fasika (Easter)", 0),
    Movable("erget", "ዕርገት", "Erget (Ascension)", 39),
    Movable("paraclete", "ጰራቅሊጦስ", "Paraclete (Pentecost)", 49),
]


@dataclass(frozen=True)
class Fast:
    id: str
    name_am: str
    name_en: str
    start: EthiopianDate
    end: EthiopianDate  # the last day of fasting

    def contains(self, d: EthiopianDate) -> bool:
        return self.start <= d <= self.end


def fasts(year: int) -> list[Fast]:
    """The fasting seasons of one Ethiopian year, in date order. (The Wednesday
    and Friday fast is separate: see `is_wednesday_friday_fast`.)"""
    easter = fasika(year)
    christmas = genna(year)
    seasons = [
        # 15 ኅዳር to the eve of ገና
        Fast("tsome-nebiyat", "ጾመ ነቢያት", "Fast of the Prophets",
             EthiopianDate(year, 3, 15), christmas.plus(-1)),
        # the eve of ጥምቀት (the Friday before, when ጥር 10 is a weekend)
        Fast("gehad", "ጾመ ገሀድ", "Gehad (Eve of Timket)", gehad(year), gehad(year)),
        # Monday to Wednesday, two weeks before ዐቢይ ጾም
        Fast("tsome-nenewe", "ጾመ ነነዌ", "Fast of Nineveh", easter.plus(-69), easter.plus(-67)),
        # 55 days: from the Monday 8 weeks before ፋሲካ to the Saturday before it
        Fast("abiy-tsom", "ዐቢይ ጾም", "Great Lent", easter.plus(-55), easter.plus(-1)),
        # from the Monday after ጰራቅሊጦስ to ሐምሌ 4 (ሐምሌ 5 is ጴጥሮስ ወጳውሎስ)
        Fast("tsome-hawariat", "ጾመ ሐዋርያት", "Apostles' Fast",
             easter.plus(50), EthiopianDate(year, 11, 4)),
        # ነሐሴ 1 to 15
        Fast("tsome-filseta", "ጾመ ፍልሰታ", "Fast of the Assumption",
             EthiopianDate(year, 12, 1), EthiopianDate(year, 12, 15)),
    ]
    return sorted(seasons, key=lambda f: f.start)


def is_wednesday_friday_fast(d: EthiopianDate) -> bool:
    """ጾመ ድኅነት: every Wednesday and Friday, except in the fifty days from ፋሲካ
    to ጰራቅሊጦስ and on ገና and ጥምቀት."""
    weekday = d.to_gregorian().weekday()  # Monday = 0
    if weekday not in (2, 4):
        return False
    since_easter = (d.to_gregorian() - fasika(d.year).to_gregorian()).days
    if 0 <= since_easter <= 49:
        return False
    return d not in (genna(d.year), EthiopianDate(d.year, 5, 11))
