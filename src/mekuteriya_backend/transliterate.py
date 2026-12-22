"""A church's name or area in the other script, as a suggestion for the admin
to check (the Churches and Suggestions forms): «ቅዱስ ሚካኤል ቤተ ክርስቲያን» gives
"St. Michael Church", "Bole Medhane Alem" gives «ቦሌ መድኃኔ ዓለም».

The usual church words and saints' names come from a list (their usual
spelling, never a guess); other words, such as places, are written letter by
letter. Latin letters don't show every Amharic sound (e is ኧ or ኤ, t is ተ or
ጠ ...), so a word made from Latin letters is only a first draft. This is for
church names, never for the books' texts (which are never translated)."""

import re

# Amharic and its usual English, most words first ("ቤተ ክርስቲያን" before "ቤተ").
WORDS = [
    ("ቤተ ክርስቲያን", "Church"), ("ቤተክርስቲያን", "Church"), ("ካቴድራል", "Cathedral"),
    ("ገዳም", "Monastery"), ("ቅዱስ", "St."), ("ቅድስት", "St."), ("ቅዱሳን", "Saints"),
    ("መድኃኔ ዓለም", "Medhane Alem"), ("መድኃኔዓለም", "Medhane Alem"), ("መድሃኔዓለም", "Medhane Alem"),
    ("መድሃኔ ዓለም", "Medhane Alem"), ("መድሀኔ ዓለም", "Medhane Alem"),
    ("ኪዳነ ምሕረት", "Kidane Mihret"), ("ኪዳነ ምህረት", "Kidane Mihret"),
    ("ተክለ ሃይማኖት", "Tekle Haymanot"), ("ተክለ ሀይማኖት", "Tekle Haymanot"),
    ("ገብረ መንፈስ ቅዱስ", "Gebre Menfes Kidus"), ("ሥላሴ", "Selassie"), ("ስላሴ", "Selassie"),
    ("ሚካኤል", "Michael"), ("ገብርኤል", "Gabriel"), ("ጊዮርጊስ", "George"), ("ማርያም", "Mary"),
    ("ዮሐንስ", "John"), ("ዮሃንስ", "John"), ("ኡራኤል", "Uriel"), ("ዑራኤል", "Uriel"),
    ("ራጉኤል", "Raguel"), ("ሩፋኤል", "Raphael"), ("አማኑኤል", "Emmanuel"), ("ኢየሱስ", "Iyesus"),
    ("ቂርቆስ", "Kirkos"), ("እስጢፋኖስ", "Stephen"), ("ጴጥሮስ", "Peter"), ("ጳውሎስ", "Paul"),
    ("ልደታ", "Lideta"), ("አርሴማ", "Arsema"), ("ሐና", "Hanna"), ("ፋኑኤል", "Fanuel"),
    ("አቡነ", "Abune"), ("አቦ", "Abo"), ("ደብረ", "Debre"), ("መስቀል", "Meskel"),
    ("ሰዓሊተ ምሕረት", "Sealite Mihret"), ("መርቆሬዎስ", "Merkorios"), ("ቶማስ", "Thomas"),
]
# English spellings the other way (letters only, lower case), also the usual variants.
ENGLISH = {
    "church": "ቤተ ክርስቲያን", "cathedral": "ካቴድራል", "monastery": "ገዳም", "st": "ቅዱስ",
    "saint": "ቅዱስ", "kidus": "ቅዱስ", "qidus": "ቅዱስ",
    "kidist": "ቅድስት", "kiddist": "ቅድስት", "qidist": "ቅድስት", "saints": "ቅዱሳን", "michael": "ሚካኤል", "mikael": "ሚካኤል",
    "gabriel": "ገብርኤል", "gebriel": "ገብርኤል", "george": "ጊዮርጊስ", "giorgis": "ጊዮርጊስ",
    "giyorgis": "ጊዮርጊስ", "mary": "ማርያም", "mariam": "ማርያም", "maryam": "ማርያም",
    "john": "ዮሐንስ", "yohannes": "ዮሐንስ", "uriel": "ኡራኤል", "raguel": "ራጉኤል",
    "raphael": "ሩፋኤል", "emmanuel": "አማኑኤል", "amanuel": "አማኑኤል", "iyesus": "ኢየሱስ",
    "kirkos": "ቂርቆስ", "stephen": "እስጢፋኖስ", "estifanos": "እስጢፋኖስ", "peter": "ጴጥሮስ",
    "paul": "ጳውሎስ", "lideta": "ልደታ", "arsema": "አርሴማ", "hanna": "ሐና", "fanuel": "ፋኑኤል",
    "abune": "አቡነ", "abo": "አቦ", "debre": "ደብረ", "meskel": "መስቀል", "selassie": "ሥላሴ",
    "trinity": "ሥላሴ", "merkorios": "መርቆሬዎስ", "thomas": "ቶማስ",
}
ENGLISH_PAIRS = {
    ("medhane", "alem"): "መድኃኔ ዓለም", ("kidane", "mihret"): "ኪዳነ ምሕረት",
    ("tekle", "haymanot"): "ተክለ ሃይማኖት", ("tekle", "haimanot"): "ተክለ ሃይማኖት",
    ("holy", "trinity"): "ቅድስት ሥላሴ",
}
# After "St." a saint has the English name (St. Michael); on its own, as in a
# church named after its place, the Ethiopian one (Yeka Mikael, Entoto Maryam).
ON_ITS_OWN = {
    "Michael": "Mikael", "Gabriel": "Gebriel", "George": "Giyorgis", "Mary": "Maryam",
    "John": "Yohannes", "Raphael": "Rufael", "Emmanuel": "Amanuel", "Stephen": "Estifanos",
    "Peter": "Petros", "Paul": "Pawlos",
}
# Saints whose "St." is ቅድስት (a woman), not ቅዱስ.
FEMININE = {"ማርያም", "አርሴማ", "ሐና", "ሥላሴ"}

# The first letter of each row of the Ethiopic table and its Latin sound.
_ROWS = {
    "ሀ": "h", "ለ": "l", "ሐ": "h", "መ": "m", "ሠ": "s", "ረ": "r", "ሰ": "s", "ሸ": "sh", "ቀ": "k",
    "በ": "b", "ቨ": "v", "ተ": "t", "ቸ": "ch", "ኀ": "h", "ነ": "n", "ኘ": "ny", "አ": "", "ከ": "k",
    "ኸ": "h", "ወ": "w", "ዐ": "", "ዘ": "z", "ዠ": "zh", "የ": "y", "ደ": "d", "ጀ": "j", "ገ": "g",
    "ጠ": "t", "ጨ": "ch", "ጰ": "p", "ጸ": "ts", "ፀ": "ts", "ፈ": "f", "ፐ": "p",
}
_VOWELS = ["e", "u", "i", "a", "e", "", "o", "wa"]  # the 8 forms of a row
_ETHIOPIC = re.compile(r"[ሀ-፿]")


def _latin_word(word: str) -> str:
    out = []
    for i, ch in enumerate(word):
        code = ord(ch)
        if not 0x1200 <= code <= 0x137F:
            out.append(ch)
            continue
        first = chr(code - (code - 0x1200) % 8)
        consonant = _ROWS.get(first)
        if consonant is None:
            continue  # numbers and marks of the Ethiopic block
        vowel = _VOWELS[(code - 0x1200) % 8]
        if consonant == "" and vowel in ("", "e"):
            # አ starts "Addis", እ "Entoto"
            vowel = "a" if (code - 0x1200) % 8 == 0 else "e"
        elif vowel == "" and i == 0 and len(word) > 1:
            vowel = "i"  # ቅዱስ: Kidus, not Kdus
        out.append(consonant + vowel)
    latin = "".join(out)
    return latin[:1].upper() + latin[1:]


def to_english(text: str) -> str:
    """Amharic church name or area -> English letters (the usual words first)."""
    words = text.split()
    out: list[str] = []
    i = 0
    while i < len(words):
        for amharic, english in WORDS:
            parts = amharic.split()
            if words[i : i + len(parts)] == parts:
                after_saint = bool(out) and out[-1] == "St."
                out.append(english if after_saint else ON_ITS_OWN.get(english, english))
                i += len(parts)
                break
        else:
            out.append(_latin_word(words[i]) if _ETHIOPIC.search(words[i]) else words[i])
            i += 1
    return " ".join(out)


# Latin letters -> Ethiopic, the longest sounds first.
_CONSONANTS = [
    ("sh", "ሸ"), ("ch", "ቸ"), ("ts", "ጸ"), ("ny", "ኘ"), ("zh", "ዠ"), ("ph", "ፈ"), ("kh", "ኸ"),
    ("h", "ሀ"), ("l", "ለ"), ("m", "መ"), ("r", "ረ"), ("s", "ሰ"), ("q", "ቀ"), ("b", "በ"),
    ("v", "ቨ"), ("t", "ተ"), ("n", "ነ"), ("k", "ከ"), ("c", "ከ"), ("w", "ወ"), ("z", "ዘ"),
    ("y", "የ"), ("d", "ደ"), ("j", "ጀ"), ("g", "ገ"), ("p", "ፐ"), ("f", "ፈ"), ("x", "ክሰ"),
]
_FORMS = [("ie", 4), ("ee", 4), ("a", 3), ("e", 0), ("u", 1), ("i", 2), ("o", 6)]


def _form(letter: str, order: int) -> str:
    return letter[:-1] + chr(ord(letter[-1]) + order)


def _amharic_word(word: str) -> str:
    w = re.sub(r"([b-df-hj-np-tv-z])\1", r"\1", word.lower())  # Piassa: one s
    w = re.sub(r"i(?=[aeou])", "iy", w)  # Piasa: Pi-ya-sa
    out = []
    i = 0
    while i < len(w):
        consonant = next(((latin, eth) for latin, eth in _CONSONANTS if w.startswith(latin, i)), None)
        if consonant is not None:
            i += len(consonant[0])
            letter = consonant[1]
        elif w[i] in "aeiou":
            letter = "አ"  # a vowel on its own: አ, ኡ, ኢ ...
        else:
            out.append(w[i])
            i += 1
            continue
        vowel = next(((latin, order) for latin, order in _FORMS if w.startswith(latin, i)), None)
        if vowel is None:
            out.append(_form(letter, 5))  # no vowel after it: the 6th form (ብ, ል ...)
        else:
            order = vowel[1]
            if letter == "አ":
                order = {"a": 0, "e": 5, "i": 2, "o": 6, "u": 1}.get(vowel[0], order)  # አዲስ, እንጦጦ
            elif vowel[0] == "e" and i + 1 == len(w):
                order = 4  # an e at the end: Bole is ቦሌ
            out.append(_form(letter, order))
            i += len(vowel[0])
    return "".join(out)


def to_amharic(text: str) -> str:
    """English church name or area -> Amharic letters (the usual words first)."""
    words = [w for w in re.split(r"\s+", text.strip()) if w]
    keys = [re.sub(r"[^a-z]", "", w.lower()) for w in words]
    out: list[str] = []
    i = 0
    while i < len(words):
        if (pair := ENGLISH_PAIRS.get(tuple(keys[i : i + 2]))) and i + 1 < len(words):
            out.append(pair)
            i += 2
            continue
        known = ENGLISH.get(keys[i])
        if known is not None:
            out.append(known)
        elif _ETHIOPIC.search(words[i]) or not keys[i]:
            out.append(words[i])
        else:
            out.append(_amharic_word(keys[i]))
        i += 1
    # ቅዱስ ማርያም -> ቅድስት ማርያም
    for i in range(len(out) - 1):
        if out[i] == "ቅዱስ" and out[i + 1] in FEMININE:
            out[i] = "ቅድስት"
    return " ".join(out)
