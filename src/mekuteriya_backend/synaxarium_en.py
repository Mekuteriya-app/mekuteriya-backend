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


_SECTION_MARK = re.compile(r"\.\s+[IVXL]+$")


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
    # a name can end with the index's section mark, e.g. "Miriam, sister of Aaron. IX"
    return {
        key: [_SECTION_MARK.sub("", n).rstrip(".").strip() for n in value]
        for key, value in names.items()
    }


_COMMON_WORDS = {
    "the", "and", "of", "his", "her", "their", "death", "festival", "saint",
    "abba", "archbishop", "bishop", "martyr", "martyrs", "monk", "with", "in",
    "a", "an", "to", "at", "from", "body", "translation", "church", "holy",
    "father", "mother", "son", "sons", "wife", "king", "two", "certain",
}

0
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


# ---------- mistakes in this copy of the book ----------
# Found by comparing every day's text with the book's own index (see
# tests/test_synaxarium_en.py). We never type missing text ourselves.
0
# Days whose pages are a copy of another day: {copied day: the day it copies}.
# Their real English text is missing, so they keep only the index names.
COPIED_DAYS = {
    (2, 10): (3, 10),
    (3, 11): (3, 10),
    (4, 20): (4, 19),
    (4, 30): (4, 29),
    (6, 20): (6, 19),
    (8, 11): (8, 19),
    (8, 28): (8, 24),
    (8, 29): (8, 24),
    (10, 21): (10, 28),
    (11, 4): (11, 11),
}
# Days with another day's entries copied onto their end: {day: real entries}.
EXTRA_ENTRIES = {(12, 24): 3}  # the last two are መስከረም 27 #3 and #4
# Days where the word matching gives the index names to the wrong entries, written
# out in the book's order. An entry with no text is one the index names but this
# copy of the book does not print (the Amharic book has it in the same place).
FIXED_NAMES = {
    (3, 21): [
        ("Festival of the Virgin Mary", None),
        ("Gregory the Thaumaturge (i.e. the Theologian)", "And on this day also died Saint Gregory"),
        ("Archbishop Cosmas", "And on this day also died the holy father Abba Cosmas"),
        ("Alphaeus, Zacchaeus, Romanus, John, Thomas, Victor, Isaac of Eshmunen",
         "And on this day also are commemorated the holy martyrs Alphaeus"),
        ("John of Asyut", "And on this day also died Abba John of the city of Asyut"),
        ("Translation of the body of Deborah (Tchebare)",
         "And on this day took place the translation of the body of Saint Deborah"),
    ],
}


# Entries the index gives no short name, so their list name would be a whole
# sentence. Each short name uses only words from that sentence.
SHORT_NAMES = {
    (1, 1, 1): "Maskaram, the first month of the year",
    (1, 6, 2): "The holy woman Baslantya",
    (1, 7, 4): "Fasiladas and two thousand companions",
    (1, 8, 3): "Dimasyos (Dimasius) the martyr",
    (1, 11, 5): "Saint Theodora",
    (1, 12, 2): "Michael sent to Isaiah the prophet",
    (1, 14, 3): "Abba Degana the priest",
    (1, 16, 1): "Consecration of the Church of the grave of our Lord in Jerusalem",
    (1, 18, 5): "Festival of the Honorable and Life-giving Cross",
    (1, 20, 2): "The holy virgin Malidama",
    (1, 23, 1): "Eunabius and Andreas",
    (1, 23, 2): "Eustathius, his son and his wife",
    (1, 24, 2): "Bedratos (Quadratus), one of the seventy-two disciples",
    (1, 28, 2): "Sosena",
    (2, 1, 1): "The holy woman Anastasia",
    (2, 2, 1): "Abba Severus, Archbishop of Antioch, comes to Egypt",
    (2, 3, 2): "The new Saint George",
    (2, 4, 2): "Ananias the preacher",
    (2, 6, 6): "\u2018Entona (Antonius), Bishop of Bana",
    (2, 7, 1): "Abba Pawli of Tamaw",
    (2, 8, 1): "Metra the old man and the martyrs with him",
    (2, 8, 2): "Bacchus and Pelagia",
    (2, 8, 3): "Abba Hor the martyr",
    (2, 9, 2): "Abba Athanasius, Archbishop of Antioch",
    (2, 9, 4): "A marvelous thing in the days of Abba Cyril",
    (2, 11, 1): "Hannah, mother of the Virgin Mary",
    (2, 11, 2): "Archelaus, Elisa, Pachomius, Minas and Urania",
    (2, 12, 2): "Michael sent to Samuel the prophet",
    (2, 12, 3): "Michael helps David slay Goliath",
    (2, 13, 2): "Abba Zachariah the monk",
    (2, 14, 4): "Aragawi, surnamed ZaMikael",
    (2, 15, 2): "The 560 companions of Pantaleon",
    (2, 16, 2): "Macrobius, \u2018Eblo (Apollo) and Peter",
    (2, 17, 1): "Filias the martyr, bishop of Tamias",
    (2, 17, 2): "Gregory, the brother of Basil",
    (2, 17, 3): "Dioscorus, thirty-first Archbishop of Alexandria",
    (2, 18, 2): "Romanus the martyr",
    (2, 19, 4): "The righteous men of Al-Matra",
    (2, 24, 3): "Eusia (Ausia) and Constantine",
    (2, 28, 3): "Abba Yam\u2019ata, one of the Nine Saints",
    (2, 29, 2): "Demetrius the martyr",
    (3, 2, 2): "Abba Peter, twenty-seventh Archbishop of Alexandria",
    (3, 4, 4): "Zachariah",
    (3, 4, 5): "Abba \u2018Abaydo, Abba John and a company of martyrs",
    (3, 7, 2): "Abba Nahrew",
    (3, 8, 5): "484 martyrs of the company of Isidore",
    (3, 14, 3): "Abba John of Bizan",
    (3, 15, 2): "Abba Minas the Second, Archbishop of Alexandria",
    (3, 15, 3): "Beginning of the fast of Soma Gena",
    (3, 16, 3): "Xystus the bishop",
    (3, 16, 5): "Daniel the monk and the Emperor Honorius",
    (3, 18, 2): "Philip the apostle",
    (3, 19, 2): "Beginning of the Nativity fast in Rome, Syria and Armenia",
    (3, 19, 3): "Bartholomew the apostle",
    (3, 22, 1): "Cosmas, Damianus, their brethren and their mother Theodata",
    (3, 25, 2): "Acarius and Romanus",
    (3, 27, 3): "Philemon the apostle",
    (3, 30, 3): "Anianus of Amid and Peter",
    (4, 2, 4): "Abba Hor the monk",
    (4, 12, 2): "Michael and the Three Children in the fiery furnace",
    (4, 12, 7): "\u2018Eusis the martyr, Abba Antonius and John the Confessor",
    (4, 14, 4): "190,000 martyrs, soldiers of the King of Athor",
    (4, 22, 2): "The church of the angel in Danah",
    (4, 24, 5): "Those who died in one day",
    (4, 29, 6): "The men of Akmim",
    (5, 8, 3): "Abba Benjamin, thirty-eighth Archbishop of Alexandria",
    (5, 10, 1): "Fast on this day until the evening",
    (5, 11, 2): "Our Lord revealed Himself to the children of Israel",
    (5, 12, 2): "Michael sent to Jacob-Israel",
    (5, 14, 4): "\u2018Emrais the martyr",
    (5, 16, 4): "Soldiers who were companions of Cyriacus and Julitta",
    (5, 24, 2): "Abba Absadi",
    (5, 24, 4): "The righteous men who pleased God",
    (5, 25, 3): "\u2018Askel the martyr",
    (5, 27, 3): "Suriel, who is called Safori",
    (5, 29, 4): "Festival of the Birth of our Lord",
    (5, 30, 6): "Abba \u2018Akresteros (Christopher) the fighter",
    (6, 2, 1): "Abba Longinus of Zegag",
    (6, 2, 2): "Abba Pawli (Paul) of the desert",
    (6, 2, 3): "A miracle of Thomas",
    (6, 3, 1): "Jacob the monk",
    (6, 3, 2): "Translation of the body of Ephraim the Syrian",
    (6, 3, 3): "Abba Ebelo, chief of the anchorites",
    (6, 3, 4): "Zenon, the worker of wonders",
    (6, 7, 3): "Abraken, Abadir, Abarianus and Nebdalms",
    (6, 21, 1): "The Virgin Mary",
    (6, 22, 1): "Abba Maruna the bishop",
    (7, 11, 1): "Tewokanitos the martyr",
    (7, 14, 2): "Abba Barles",
    (7, 24, 2): "The Council of the Jews against our Lord",
    (7, 30, 4): "Abba Gabra Manfas Kedus",
    (8, 26, 3): "Sebbidoras, Serga, Dereys and Says",
    (9, 6, 4): "Amon the Just",
    (9, 11, 2): "Pafnotyos (Paphnutius) the bishop",
    (9, 11, 5): "Arsema",
    (9, 12, 5): "Jared, the son of Mahalaleel",
    (9, 12, 6): "Translation of the body of Tekle Haimanot",
    (9, 19, 3): "85,007 martyrs with Isidore",
    (9, 22, 2): "Jacob Sharakawi",
    (9, 24, 3): "Abba Abkuelta",
    (9, 28, 4): "Amette Christos",
    (10, 1, 3): "Thomas, Archbishop of Alexandria",
    (10, 1, 5): "Consecration of the first church of Bifamon",
    (10, 5, 3): "Bifamon the martyr",
    (10, 5, 5): "Mark, martyred by drowning",
    (10, 7, 2): "1600 martyrs under Herminius",
    (10, 8, 2): "1002 martyrs",
    (10, 16, 2): "The angel tells Joseph to return to Israel",
    (11, 1, 4): "\u2018Agnatyos (Ignatius) the Archbishop",
    (11, 5, 2): "Paul, the tongue of oil",
    (11, 8, 4): "Abba Mesael, buried by Abba Kiros",
    (11, 10, 1): "Theodore, Bishop of Pentapolis",
    (11, 12, 2): "Abba Hor",
    (11, 25, 10): "7300 martyrs",
    (11, 25, 12): "The Seven Thousand Martyrs of Athribis, Amon and Mary",
    (12, 10, 2): "Christopher",
    (12, 17, 2): "\u2018Akrates, the brother of Antaeus",
    (12, 24, 1): "Abuna Takla Haimanot",
    (12, 25, 1): "Andrianus and twenty-four others",
    (12, 28, 2): "Isaac, the son of Abraham",
    (12, 28, 3): "Jacob, whom God called Israel",
    (13, 3, 4): "King Zara Ya\u2019akob",
    (13, 5, 4): "Abba Magder",
    (13, 6, 1): "Reading for the sixth day of Paguemen",
}


def _names_only(names: list[str]) -> list[Entry]:
    return [Entry(i, name, "", [name]) for i, name in enumerate(names, start=1)]


def fix_known_mistakes(days: list[Day], index: dict[tuple[int, int], list[str]]) -> None:
    for day in days:
        key = (day.month, day.day)
        if key in COPIED_DAYS:
            day.entries = _names_only(index.get(key, []))
        elif key in EXTRA_ENTRIES:
            day.entries = day.entries[: EXTRA_ENTRIES[key]]
        elif key in FIXED_NAMES:
            texts = {e.text: e for e in day.entries}
            entries = []
            used = set()
            for position, (name, start) in enumerate(FIXED_NAMES[key], start=1):
                found = next((e for t, e in texts.items() if start and t.startswith(start)), None)
                if start and found is None:
                    raise ValueError(f"{key}: no entry starts with {start!r}")
                if found:
                    used.add(found.text)
                text, headline = (found.text, found.headline) if found else ("", name)
                entries.append(Entry(position, headline, text, [name]))
            # an entry FIXED_NAMES does not list would be lost without a word
            left = [e.headline for e in day.entries if e.text not in used]
            if left:
                raise ValueError(f"{key}: FIXED_NAMES does not list {left}")
            day.entries = entries
        for entry in day.entries:
            short = SHORT_NAMES.get((day.month, day.day, entry.position))
            if short and not entry.names:  # only where the name would be a sentence
                entry.names = [short]


def unused_short_names(days: list[Day]) -> list[tuple[int, int, int]]:
    """SHORT_NAMES keys that no longer change anything (e.g. the parser now
    finds an index name there): old entries to remove from the table."""
    names = {(d.month, d.day, e.position): e.names for d in days for e in d.entries}
    return [key for key, short in SHORT_NAMES.items() if names.get(key) != [short]]


def parse_synaxarium(text: str, layout_text: str = "") -> list[Day]:
    days = parse_days(text)
    index = parse_index(layout_text)
    attach_index_names(days, index)
    fix_known_mistakes(days, index)
    return days
