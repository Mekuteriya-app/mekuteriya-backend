"""Search as people type names: the same rules as the app's search
(mekuteriya-frontend lib/core/utils/search_text.dart), so a search on the
server finds what the app would find.

- Amharic letters that sound the same match each other (ሀ ሐ ኀ ኸ, ሰ ሠ, አ ዐ,
  ጸ ፀ), and so do a letter's vowel forms: «ስላሴ» finds «ሥላሴ».
- Case, spaces and dots do not count: "st michael" finds "St. Michael".
- Each word may match a different field, in any order: "michael yeka".
- The usual Latin spellings of a saint's name find each other: "mikael" finds
  St. Michael.
- Words every church or saint has ("St", "church", «ቅዱስ», …) are skipped,
  unless they are all the user typed.
"""

import re
from collections.abc import Iterable

from mekuteriya_backend.churches_osm import latin_letters, skeleton

_SPELLINGS = [
    ["michael", "mikael", "mikiel", "michel", "mikail"],
    ["gabriel", "gebriel", "gebreal", "gabreal", "gebrael"],
    ["george", "giorgis", "giyorgis", "georgis", "giorgies"],
    ["mary", "mariam", "maryam", "maria", "mariyam"],
    ["trinity", "selassie", "selasie", "silassie", "sillase", "sellassie", "selase"],
    ["uriel", "urael", "uraeel"],
    ["raphael", "rufael", "rafael", "roufael"],
    ["emmanuel", "amanuel", "emanuel", "amanual"],
    ["medhanealem", "medhanialem", "medhanyalem", "saviouroftheworld", "saviour", "savior"],
    ["stephen", "estifanos", "istifanos"],
    ["kirkos", "qirqos", "cherkos", "chirkos", "cyriacus"],
    ["teklehaymanot", "teklehaimanot", "teklehayimanot"],
    ["johnthebaptist", "yohannes", "john"],
    ["arsema", "arsima", "arsemah"],
    ["abo", "abune", "abuna"],
]


def _key(word: str) -> str:
    return f"{skeleton(word)}|{latin_letters(word)}"


_FILLER = {
    _key(w)
    for w in ["st", "saint", "kidus", "church", "cathedral", "ቅዱስ", "ቅድስት", "ቅ", "ቤተ",
              "ክርስቲያን", "ቤተክርስቲያን", "ካቴድራል"]
}


def _alike(letters: str) -> set[str]:
    """[letters] and the other spellings of its name; a beginning of 4 letters
    or more counts ("mika" is Mikael's start)."""
    out = {letters}
    if len(letters) < 3:
        return out
    for group in _SPELLINGS:
        if any(g == letters or (len(letters) >= 4 and g.startswith(letters)) for g in group):
            out.update(group)
    return out


def query_words(query: str) -> list[str]:
    """The words to look for; empty when nothing was typed."""
    words = [w for w in re.split(r"[\s.,·/\-]+", query) if skeleton(w) or latin_letters(w)]
    meaningful = [w for w in words if _key(w) not in _FILLER]
    return meaningful or words


# A field ready to compare: its Amharic skeletons and its Latin letters.
Forms = tuple[tuple[str, ...], tuple[str, ...]]
# A typed word ready to compare: its Amharic skeleton and its Latin spellings.
WordForms = list[tuple[str, set[str]]]


def field_forms(fields: Iterable[str | None]) -> Forms:
    """[fields] made ready once, so a search does not redo it for each church."""
    values = [f or "" for f in fields]
    return tuple(skeleton(f) for f in values), tuple(latin_letters(f) for f in values)


def word_forms(words: list[str]) -> WordForms:
    """The typed [words] made ready once per search."""
    out: WordForms = []
    for word in words:
        letters = latin_letters(word)
        out.append((skeleton(word), _alike(letters) if letters else set()))
    return out


def forms_match(words: WordForms, forms: Forms) -> bool:
    """Whether every word is found in one of the fields."""
    am, en = forms
    return all(
        (a and any(a in f for f in am)) or any(s in f for s in spellings for f in en)
        for a, spellings in words
    )


def matches(words: list[str], fields: Iterable[str | None]) -> bool:
    """Whether every word is found in one of [fields]."""
    return forms_match(word_forms(words), field_forms(fields))
