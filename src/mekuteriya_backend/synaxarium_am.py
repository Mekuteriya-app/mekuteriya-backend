"""The Amharic Synaxarium: from the scanned book's OCR text to review files,
and from the corrected review files to days and entries.

The scanned book (ethiopianorthodox.org) prints Ge'ez and Amharic side by side.
The OCR step keeps only the Amharic column. Every day starts with the same words:

    አንድ ፡ አምላክ ፡ በሆነ ፡ በአብ ፡ በወልድ ፡ በመንፈስ ፡ ቅዱስ ፡ ስም ፡ ጥር ፡ ሁለት ...

and every entry starts with "በዚች ዕለት" / "በዚችም ቀን" ("On this day").

For now the app shows only the Amharic NAMES of a day's commemorations (the 30
monthly saints get their own "about" text in data/monthly_saints.json).
OCR makes mistakes, so nothing goes into the app before people check it:
1. `make_review_files` writes one text file per month: the days, and for each entry
   a suggested name (its first sentence, read by OCR) next to the English name.
2. Reviewers correct the names and write `reviewed: yes` on each finished day.
3. `read_review_file` reads only the reviewed days, for the loader.

The book separates words with "፡"; the app uses spaces, as Amharic is written today.
"""

import re
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field
from pathlib import Path

MONTH_NAMES = [
    "መስከረም", "ጥቅምት", "ኅዳር", "ታኅሣሥ", "ጥር", "የካቲት", "መጋቢት",
    "ሚያዝያ", "ግንቦት", "ሰኔ", "ሐምሌ", "ነሐሴ", "ጳጉሜን",
]
FILE_NAMES = [
    "meskerem", "tikimt", "hidar", "tahsas", "tir", "yekatit", "megabit",
    "miyazia", "ginbot", "sene", "hamle", "nehase", "pagume",
]
# number words as the book writes the day ("ጥር ሁለት", "ሃያ አንድ")
# (first two letters only: the OCR often misreads the last one, e.g. "ሁለተ")
_UNITS = {
    "አን": 1, "ሁለ": 2, "ሦስ": 3, "ሶስ": 3, "አራ": 4, "አም": 5,
    "ስድ": 6, "ሰባ": 7, "ስምን": 8, "ዘጠ": 9,  # not "ስም": that is the word "name"
}
_TENS = {
    "ዐሥራ": 10, "አሥራ": 10, "አስራ": 10, "ዐሥር": 10, "አሥር": 10, "አስር": 10,
    "ሃያ": 20, "ሀያ": 20, "ኻያ": 20, "ሠላሳ": 30, "ሰላሳ": 30, "ሠላሣ": 30,
}
_GEEZ_DIGITS = {**{c: i for i, c in enumerate("፩፪፫፬፭፮፯፰፱", 1)}, "፲": 10, "፳": 20, "፴": 30}

_SEPARATOR = "[፡፣፤፥:;,.]"
# "... በአብ ፡ በወልድ ፡ በመንፈስ ቅዱስ ስም": the part the OCR reads best
_DAY_OPENING = re.compile(r"በአብ\W{0,6}በወል")
# "በዚች ዕለት", "በዚችም ቀን", "ዳግመኛም በዚች ቀን" (with the OCR's usual slips)
_ENTRY_START = re.compile(r"(?:ዳግመኛም\s*፡?\s*)?[በባ][ዚዛ]ህ?[ችትቾ]ም?\s*፡?\s*(?:ዕለት|ተ?[ቀተኮ]ን)")
_ALSO = re.compile(r"ዳግመኛም\s*፡?\s*(?![በባ][ዚዛ])")  # "ዳግመኛም" not followed by "በዚች"
_ETHIOPIC = re.compile(r"[ሀ-፿]")
_PAGE_HEADER = re.compile(r"ስን[ክከ]ሳር|ዘወር[ኀኅሀ]|^\W*ወር[ኀኅሀ]\W*\S+\W*$")
_HEADER_MAX = 40  # a page header is a short line; a sentence may also say "ስንክሳር"


@dataclass
class AmEntry:
    position: int  # the English entry it matches (the same order in both books)
    name: str
    text: str = ""  # the entry's full text: optional, the app shows names for now


@dataclass
class AmDay:
    month: int
    day: int
    entries: list[AmEntry] = field(default_factory=list)
    reviewed: bool = False


# ---------- 1. OCR text -> days ----------


def read_ocr_pages(folder: Path) -> list[tuple[str, bool]]:
    """One month's pages in book order ("007-0.txt", "007-1.txt", "008-0.txt" ...) as
    (text, corrected). A page checked against the scan, in folder/corrected/, replaces
    the raw OCR page."""
    pages = []
    for page in sorted(folder.glob("[0-9][0-9][0-9]-[0-9].txt")):
        corrected = folder / "corrected" / page.name
        source = corrected if corrected.exists() else page
        pages.append((source.read_text(encoding="utf-8"), corrected.exists()))
    return pages


def read_ocr_folder(folder: Path) -> str:
    return "\n".join(text for text, _ in read_ocr_pages(folder))


def month_text(folder: Path) -> tuple[str, list[tuple[int, int]]]:
    """The month's cleaned text, and where in it the raw (not yet corrected) pages are."""
    text, raw_spans = "", []
    for page, corrected in read_ocr_pages(folder):
        piece = clean_lines(page)
        if not piece:
            continue
        # a word broken over two pages is joined without a space
        gap = " " if text and re.search(rf"{_SEPARATOR}|።|\s$", text[-1]) else ""
        start = len(text) + len(gap)
        text += gap + piece
        if not corrected:
            raw_spans.append((start, len(text)))
    return text, raw_spans


def checked_days(text: str, days: list[tuple[int, str, bool]], raw_spans: list[tuple[int, int]]) -> set[int]:
    """The days whose whole text comes from pages corrected against the scan."""
    checked = set()
    for day, day_text, _ in days:
        start = text.find(day_text)
        end = start + len(day_text)
        if start >= 0 and not any(a < end and start < b for a, b in raw_spans):
            checked.add(day)
    return checked


def clean_lines(text: str) -> str:
    """Joins the column's lines into running text, dropping page headers and noise."""
    out = ""
    for raw in text.splitlines():
        line = re.sub("[፣፤፥]", "፡", raw).strip().strip("|[]›‹«»\"'”“")
        if not line or (len(line) <= _HEADER_MAX and _PAGE_HEADER.search(line)):
            continue
        letters = [c for c in line if not c.isspace()]
        if len(_ETHIOPIC.findall(line)) < max(3, len(letters) // 2):
            continue  # mostly not Ethiopic: page numbers, smudges
        if out and not re.search(rf"{_SEPARATOR}|።|\s$", out[-1]):
            out += line  # a word broken over two lines: no space
        else:
            out += (" " if out else "") + line
    out = re.sub(rf"\s*(?:{_SEPARATOR}\s*)*፡(?:\s*{_SEPARATOR})*\s*", " ፡ ", out)
    return re.sub(r"\s+", " ", out).strip()


def modern_spacing(text: str) -> str:
    """"ቅዱስ ፡ ሚካኤል ፡ ከበረ።" -> "ቅዱስ ሚካኤል ከበረ።" (the word separator becomes a space)."""
    return re.sub(r"\s+", " ", re.sub(r"\s*፡\s*", " ", text)).strip()


def _day_number(words: str) -> int | None:
    """"ሁለት" -> 2, "ሃያ አንድ" -> 21, "፳፩" -> 21."""
    total = 0
    for word in re.findall(r"[\u1200-\u135A\u1369-\u137C]+", words)[:3]:
        if word[0] in _GEEZ_DIGITS:
            return sum(_GEEZ_DIGITS.get(c, 0) for c in word) or None
        tens_word = next((k for k in _TENS if word.startswith(k)), "")
        rest = word[len(tens_word) :]  # "ዐሥራአምስት" -> "አምስት"
        units = next((v for k, v in _UNITS.items() if rest.startswith(k)), 0) if rest else 0
        if not tens_word and not units:
            break
        total += _TENS.get(tens_word, 0) + units
    return total or None


def _stated_day(opening: str) -> int | None:
    """The day the opening names: "በአብ በወልድ በመንፈስ ቅዱስ ስም ጥር ሁለት በዚች" -> 2.

    The month's name is often misread, so we take the first number word after "ቅዱስ".
    Day 1 opens differently: "... ስም የተባረከ የጥቅምት ወር የቀኑ ሰዓት ዐሥራ አንድ ነው"
    (that "eleven" is the hours of daylight, not the day)."""
    if "የተባረከ" in opening:
        return 1
    words = re.findall(r"[\u1200-\u135A\u1369-\u137C]+", re.split("[በባ][ዚዛ]", opening)[0])[4:]  # after "... ቅዱስ"
    for i, word in enumerate(words):
        number = _day_number(" ".join(words[i : i + 2]))
        if number:
            return number if number <= 30 else None
    return None


def split_entries(day_text: str) -> list[str]:
    """Cuts one day's text where an entry starts: a sentence starting with "በዚች ዕለት",
    any "በዚችም ቀን" ("and on this day"), or a short "ዳግመኛም ... መታሰቢያ ነው"
    ("also ... is commemorated") at the end of the day."""
    starts = [0]
    candidates = [(m.start(), "ም" in m.group()) for m in _ENTRY_START.finditer(day_text)]
    for m in _ALSO.finditer(day_text):
        if "መታሰቢያ" in day_text[m.start() : m.start() + 150].split("።")[0]:
            candidates.append((m.start(), False))
    for at, also in sorted(candidates):
        before = day_text[max(0, at - 12) : at]
        if "።" in before:
            cut = at - len(before) + before.rfind("።") + 1
        elif also or not before.strip():
            cut = at
        else:
            continue  # "በዚች ቀን" inside a sentence of the story
        if cut - starts[-1] > 80:  # not a tiny piece
            starts.append(cut)
    pieces = [day_text[a:b].strip(" ፡") for a, b in zip(starts, [*starts[1:], len(day_text)])]
    return [p for p in pieces if p]


def split_days(month: int, text: str) -> list[tuple[int, str, bool]]:
    """[(day, text, sure)] for one month's cleaned OCR text. The day number the book
    states is used when it can be read; otherwise days are counted in order.
    sure=False asks the reviewer to check the number."""
    # a real opening goes on "... ስም ጥር ሁለት በዚች ቀን"; the same blessing inside a
    # story (a baptism) does not
    openings = [
        m for m in _DAY_OPENING.finditer(text)
        if re.search(r"[በባ][ዚዛ]ህ?[ችትቾ]", text[m.end() : m.end() + 110])
    ]
    starts = [_opening_start(text, m.start()) for m in openings]
    days: list[tuple[int, str, bool]] = []
    if not openings or starts[0] > 200:
        days.append((1, text[: starts[0] if starts else len(text)].strip(), False))
    for n, match in enumerate(openings):
        end = starts[n + 1] if n + 1 < len(starts) else len(text)
        stated = _stated_day(text[match.start() : match.start() + 140])
        guess = days[-1][0] + 1 if days else 1
        day = stated if stated and (not days or stated > days[-1][0]) else guess
        sure = day == stated
        days.append((day, text[starts[n] : end].strip(), sure))
    return days


def _opening_start(text: str, at: int) -> int:
    """Where "አንድ ፡ አምላክ ..." begins: at "አንድ", else after the "።" / "አሜን" before it."""
    before = text[max(0, at - 70) : at]
    if (one := before.rfind("አን")) >= len(before) - 40:
        return at - len(before) + one
    for mark in ("።", "አሜን"):
        if mark in before:
            return at - len(before) + before.rfind(mark) + len(mark)
    return max(0, at - 30)


def headline(text: str, limit: int = 120) -> str:
    """The entry's first sentence (cut at `limit`), as a starting name.
    The day's opening blessing is skipped: the name starts at "በዚች ቀን"."""
    if _DAY_OPENING.search(text[:150]) and (start := _ENTRY_START.search(text)):
        text = text[start.start() :]
    sentence = modern_spacing(re.sub(r"^[\u1369-\u137C\s፡]+", "", text.split("።")[0]))  # no "፲፬ ፡"
    return sentence if len(sentence) <= limit else sentence[:limit].rsplit(" ", 1)[0] + " …"


# ---------- 2. review files ----------

REVIEW_HELP = """\
# ስንክሳር: the Amharic names of each day's commemorations, from the scanned book
# (ethiopianorthodox.org). The suggested names were read by OCR and may have mistakes.
# HOW TO CORRECT:
#   - "--- 2 | name: ... | en: ...": 2 = the English entry this matches (shown after "en:").
#     Change the number if it matches another one; write "new" if it matches none.
#   - name: the short name shown in the day's list, as the book writes it
#     (e.g. ቅዱስ እስጢፋኖስ). Words are separated by spaces, not "፡".
#   - Keep every line that starts with ### or ---. Delete a --- line that is not a real entry.
#   - When a whole day is correct, change "reviewed: no" to "reviewed: yes".
#     Only reviewed days go into the app.
#   - "check the day number": the OCR could not read it; fix the number if it is wrong.
#   - "a day may be missing here": the OCR did not find where the next day starts, so
#     some of these entries may belong to it. Add its own line where it starts,
#     e.g.  ### መስከረም 13 | reviewed: no
"""


def review_text(
    month: int,
    days: list[tuple[int, str, bool]],
    english: dict[tuple[int, int], list[str]],
    checked: AbstractSet[int] = frozenset(),
    names: dict[tuple[int, int], list[str]] | None = None,
    keep: dict[int, str] | None = None,
) -> str:
    """The review file of one month. `names`: short names chosen for some days;
    `keep`: blocks of days already reviewed, copied unchanged."""
    parts = [REVIEW_HELP]
    for day, text, sure in days:
        if keep and day in keep:
            parts.append(keep[day])
            continue
        en_names = english.get((month, day), [])
        entries = split_entries(text)
        note = "" if sure else " | check the day number"
        if len(entries) > len(en_names) + 2:
            note += " | a day may be missing here"
        if day in checked:
            note = " | corrected from the scan: please confirm"
        parts.append(f"\n### {MONTH_NAMES[month - 1]} {day} | reviewed: no{note}\n")
        short = (names or {}).get((month, day), [])
        for position, entry in enumerate(entries, start=1):
            en = en_names[position - 1] if position <= len(en_names) else "?"
            name = short[position - 1] if position <= len(short) else headline(entry)
            parts.append(f"--- {position} | name: {name} | en: {en}\n")
    return "".join(parts)


def review_file_name(month: int) -> str:
    return f"{month:02d}-{FILE_NAMES[month - 1]}.txt"


_DAY_LINE = re.compile(r"^###\s*(\S+)\s+(\d{1,2})\s*\|\s*reviewed:\s*(\w+)", re.MULTILINE)
_ENTRY_LINE = re.compile(r"^---\s*(\d+|new)\s*\|\s*name:\s*(.*?)\s*(?:\|\s*en:.*)?$", re.MULTILINE)


def reviewed_blocks(path: Path) -> dict[int, str]:
    """{day: its whole block} for the days marked "reviewed: yes" in a review file."""
    text = path.read_text(encoding="utf-8")
    matches = list(_DAY_LINE.finditer(text))
    blocks = {}
    for n, match in enumerate(matches):
        if match.group(3).lower() == "yes":
            end = matches[n + 1].start() if n + 1 < len(matches) else len(text)
            blocks[int(match.group(2))] = "\n" + text[match.start() : end].strip() + "\n"
    return blocks


def read_review_file(path: Path) -> list[AmDay]:
    """The days of one review file (all of them; check `reviewed`)."""
    text = path.read_text(encoding="utf-8")
    days: list[AmDay] = []
    day_matches = list(_DAY_LINE.finditer(text))
    for n, match in enumerate(day_matches):
        if match.group(1) not in MONTH_NAMES:
            raise ValueError(f"{path.name}: unknown month {match.group(1)!r} in {match.group(0)!r}")
        month = MONTH_NAMES.index(match.group(1)) + 1
        body_end = day_matches[n + 1].start() if n + 1 < len(day_matches) else len(text)
        body = text[match.end() : body_end]
        day = AmDay(month, int(match.group(2)), reviewed=match.group(3).lower() == "yes")
        entry_matches = list(_ENTRY_LINE.finditer(body))
        next_new = 1000  # entries with no English match go after the English ones
        for k, entry in enumerate(entry_matches):
            entry_end = entry_matches[k + 1].start() if k + 1 < len(entry_matches) else len(body)
            if entry.group(1) == "new":
                position, next_new = next_new, next_new + 1
            else:
                position = int(entry.group(1))
            entry_text = modern_spacing(body[entry.end() : entry_end])  # optional
            day.entries.append(AmEntry(position, modern_spacing(entry.group(2)), entry_text))
        days.append(day)
    return days
