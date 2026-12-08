"""Reads the English Synaxarium (Budge's translation) into days and entries.

The text comes from the PDF with the `pdftotext` tool. Every day looks like:

    Meskerem 09
    (September 19)
    IN THE NAME OF THE FATHER AND THE SON AND THE HOLY SPIRIT,
    ONE GOD. AMEN.
    On this day ...                  <- entry 1
    And on this day also ...         <- entry 2
    Glory be to God Who is glorified in His Saints. Amen.

The book's own words are kept: we only cut the text into days and entries.
"""

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

# The book spells some month names in more than one way.
MONTHS = {
    "MESKEREM": 1,
    "TEKEMT": 2,
    "HEDAR": 3,
    "TAHISAS": 4,
    "TAHSAS": 4,
    "TIR": 5,
    "YEKATIT": 6,
    "MEGABIT": 7,
    "MIYAZIA": 8,
    "GINBOT": 9,
    "SENNE": 10,
    "HAMLE": 11,
    "NEHASSE": 12,
    "PAGUMEN": 13,
    "PAGUEMEN": 13,
}
GREGORIAN_MONTHS = (
    "January|February|March|April|May|June|July|August|September|October|"
    "November|December"
)

_DAY_HEADING = re.compile(r"^\s*([A-Za-z]+)\s+0?(\d{1,2})\s*$")
_GREGORIAN_LINE = re.compile(rf"^\s*\(({GREGORIAN_MONTHS})\s+\d{{1,2}}\)\s*$")
_PAGE_NOISE = re.compile(
    r"^\s*(THE ETHIOPIAN SYNAXARIUM|THE \w+ MONTH|\d{1,4})\s*$", re.IGNORECASE
)
_OPENING = re.compile(
    r"^\s*IN THE NAME OF THE FATHER AND THE SON AND THE HOLY SPIRIT,?\s*"
    r"ONE GOD\.?\s*AMEN\.?\s*",
    re.IGNORECASE,
)
_CLOSING = re.compile(
    r"\s*Glory be to God,? Who is glorified in His Saints\.?\s*Amen\.?\s*$",
    re.IGNORECASE,
)
# A new entry starts where a sentence begins with "On this day" or "And on this day".
_ENTRY_START = re.compile(r"(?:(?<=^)|(?<=[.!?\]”\"]\s))(?=(?:And o|O)n this day)")
_FIRST_SENTENCE = re.compile(r"^(.+?[.!?])(?=\s+[A-Z“\"‘(\[]|\s*$)")


@dataclass
class Entry:
    position: int
    headline: str
    text: str
    names: list[str] = field(default_factory=list)  # short names from the index

    @property
    def name(self) -> str:
        """Short name for lists: the index names, or else the first sentence."""
        return "; ".join(self.names) if self.names else self.headline


@dataclass
class Day:
    month: int
    day: int
    entries: list[Entry] = field(default_factory=list)


INDEX_TITLE = "LIST OF THE SAINTS, MARTYRS, AND EVENTS COMMEMORATED"


def pdf_to_text(pdf_path: Path, layout: bool = False) -> str:
    """Runs `pdftotext` (from the poppler-utils package) on the PDF."""
    command = ["pdftotext", *(["-layout"] if layout else []), str(pdf_path), "-"]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    return result.stdout


def _join_lines(lines: list[str]) -> str:
    text = ""
    for raw in lines:
        line = raw.strip()
        if not line or _PAGE_NOISE.match(line):
            continue
        if text.endswith("-") and line[:1].islower() and not text.endswith("--"):
            text = text[:-1] + line  # a word broken over two lines
        else:
            text = f"{text} {line}" if text else line
    return re.sub(r"\s+", " ", text).strip()


def headline_of(text: str) -> str:
    """The entry's first sentence, in the book's own words."""
    match = _FIRST_SENTENCE.match(text)
    return (match.group(1) if match else text).strip()


def _split_entries(body: str) -> list[Entry]:
    body = _CLOSING.sub("", _OPENING.sub("", body)).strip()
    parts = [p.strip() for p in _ENTRY_START.split(body) if p.strip()]
    return [
        Entry(position=i, headline=headline_of(part), text=part)
        for i, part in enumerate(parts, start=1)
    ]


def parse_days(text: str) -> list[Day]:
    """The book's days and their entries (the index at the end is left out)."""
    text = text.split(INDEX_TITLE)[0]
    lines = text.replace("\f", "\n").split("\n")
    headings: list[tuple[int, int, int]] = []  # (line index, month, day)
    for i, line in enumerate(lines):
        match = _DAY_HEADING.match(line)
        if not match or match.group(1).upper() not in MONTHS:
            continue
        following = [x for x in lines[i + 1 : i + 4] if x.strip()]
        if following and _GREGORIAN_LINE.match(following[0]):
            headings.append((i, MONTHS[match.group(1).upper()], int(match.group(2))))

    days: dict[tuple[int, int], Day] = {}
    for n, (start, month, day) in enumerate(headings):
        end = headings[n + 1][0] if n + 1 < len(headings) else len(lines)
        if (month, day) in days:
            continue  # the book prints one day twice; keep the first copy
        body_lines = [ln for ln in lines[start + 1 : end] if not _GREGORIAN_LINE.match(ln)]
        days[(month, day)] = Day(month, day, _split_entries(_join_lines(body_lines)))
    return sorted(days.values(), key=lambda d: (d.month, d.day))


# ---------- the index: short names for each day ----------

_INDEX_MONTH = re.compile(rf"^\s*({'|'.join(MONTHS)})\s*$")
_INDEX_DAY = re.compile(r"^(\s*)(\d{1,2})(\s+)(\S.*)$")
_INDEX_NOISE = re.compile(r"^\s*(Index\b.*|The Ethiopian Synaxarium.*|DAY|\d{1,4})\s*$")


def parse_index(layout_text: str) -> dict[tuple[int, int], list[str]]:
    """{(month, day): [name, ...]} from the index, read with `pdftotext -layout`."""
    if INDEX_TITLE not in layout_text:
        return {}
    lines = layout_text.split(INDEX_TITLE, 1)[1].replace("\f", "\n").split("\n")
    names: dict[tuple[int, int], list[str]] = {}
    month = day = 0
    column = 0  # where the names of the current day start
    for line in lines:
        if not line.strip():
            continue
        if month_match := _INDEX_MONTH.match(line):
            month, day = MONTHS[month_match.group(1)], 0
            continue
        if day_match := _INDEX_DAY.match(line):
            day = int(day_match.group(2))
            column = len(day_match.group(1) + day_match.group(2) + day_match.group(3))
            names.setdefault((month, day), []).append(day_match.group(4).strip())
            continue
        if _INDEX_NOISE.match(line) or not month or not day:
            continue
        indent = len(line) - len(line.lstrip())
        text = line.strip()
        if indent > column + 2 and names.get((month, day)):
            names[(month, day)][-1] += " " + text  # a long name that wrapped
        else:
            names.setdefault((month, day), []).append(text)
    return {key: [n.rstrip(".").strip() for n in value] for key, value in names.items()}


_COMMON_WORDS = {
    "the", "and", "of", "his", "her", "their", "death", "festival", "saint",
    "abba", "archbishop", "bishop", "martyr", "martyrs", "monk", "with", "in",
    "a", "an", "to", "at", "from", "body", "translation", "church", "holy",
    "father", "mother", "son", "sons", "wife", "king", "two", "certain",
}


def _words(text: str) -> set[str]:
    """Important words, cut to 5 letters: old names are spelled in several ways
    (Fasiladas / Fasiledes), and the first letters usually agree."""
    return {
        w[:5]
        for w in re.findall(r"[A-Za-z’'‘]{3,}", text.lower())
        if w not in _COMMON_WORDS
    }


def attach_index_names(days: list[Day], index: dict[tuple[int, int], list[str]]) -> None:
    """Gives each entry the index names that best match the start of its text."""
    for day in days:
        for name in index.get((day.month, day.day), []):
            wanted = _words(name)
            scores = [len(wanted & _words(entry.text[:800])) for entry in day.entries]
            if scores and max(scores) > 0:
                day.entries[scores.index(max(scores))].names.append(name)


def parse_synaxarium(text: str, layout_text: str = "") -> list[Day]:
    days = parse_days(text)
    attach_index_names(days, parse_index(layout_text))
    return days
