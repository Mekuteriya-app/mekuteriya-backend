"""Turns OpenStreetMap (OSM) places of worship into our church records.

Only plain functions on plain data (no database, no files), so every rule is easy
to test. scripts/fetch_osm_churches.py reads the map file and calls church_from_osm;
load_content loads the result into the database.

OSM data is © OpenStreetMap contributors, under the ODbL licence: the app must
show that line wherever it shows these churches.
"""

import math
import re

ETHIOPIA = "ET"
# Where the Orthodox Tewahedo church is the country's own church: a tag saying
# "ours" is trusted there, whatever the name.
HOME_COUNTRIES = {ETHIOPIA, "ER"}

# ---------- which places are ours ----------

OUR_DENOMINATIONS = {"ethiopian_orthodox", "eritrean_orthodox"}
# Other Orthodox churches that really exist in Ethiopia (e.g. the Greek and the
# Armenian church in Addis). Any other "…orthodox…" there is ours, even a typo.
OTHER_ORTHODOX = ("coptic", "greek", "armenian", "russian", "syriac")
# Places with no denomination (or no religion at all) are judged by their names:
# not ours with OTHER_CHURCH_WORDS; ours with a saint's name, OUR_CHURCH_WORDS or an
# ORTHODOX_SIGN. When unsure, not ours: we must never send anyone to another church.
# Words of other churches' names (Protestant, Catholic...) and of mosques.
OTHER_CHURCH_WORDS = re.compile(
    r"kale.?h[iey]*w[eoa]t|qaal[ia]|\bkhc\b|m[ae]kan[aei]*\W*(?:[ie]*y*[ie]*sus|jesus)"
    r"|mulu.?w[eo]u?n?g[ea]l|w[eo]u?ng[ea]l|gospel|baptist|bible|bethel|evangel|pentecost"
    r"|protestant|catholic|katolik|misiyon|adventist|latter|witness|lutheran|apost[io]?l|mennonite"
    r"|meserete|\bmkc\b|eecmy|assembl|believers|reformation|frairy|friary|convent|parish"
    r"|amanuel\W*hibret|h[iy]*w[eo]t\W*b[ei]rh?an|fellowship|ministr|international|church of god"
    r"|christian cent|revival|faith|grace|hal+e?luy?ah|el ?shad+ai|rhema|winners|harvest"
    r"|victory|word of life|addis kidan|united church|mission|anglican|presbyter|methodist|fullness"
    r"|mosque|masjid|mes[gj]id|mesged|islam"
    r"|ቃለ ?ሕይወት|ቃለ ?ህይወት|ቃለ ?ሂወት|መካ[ነና] ?[ኢእ]የሱስ|[ኣአ]ማኑኤል [ሕህኅ]ብረት|ሕይወት ብርሃን"
    r"|ህይወት ብርሀን|ወንጌል|ካቶሊ|ሐዋርያዊ|ሓዋርያዊ|መሠረተ ?ክርስቶስ|መሰረተ ?ክርስቶስ|ቤቴል|አድቬንቲስት"
    r"|ዘፀዓት|አዲስ ኪዳን|አገልግሎት|ሚኒስትሪ|ኢንተርናሽናል|ሃሌሉያ|ሀሌሉያ|ኤልሻዳይ|ሚሽን|ቸርች"
    r"|ሉተራን|ሉተረን|ፕሮቴስታን|ፕሮቴስተን|ኢቫን[ጀጄ]ሊ|ኤቫን[ጀጄ]ሊ|[ጴጰፔ]ን[ጤቴ]|ባፕቲስ|ባብቲስ|የኋለኛው ቀን"
    r"|መስጊድ|መስጅድ|ኢስላም",
    re.IGNORECASE,
)
# Names only another church has, even when a tag says ours ("Baptist" and "Parish"
# are not here: St. John the Baptist and Medhane Alem Parish are ours; in Amharic
# he is መጥምቁ ዮሐንስ, so ባፕቲስት is only in OTHER_CHURCH_WORDS to be careful).
CLEARLY_ANOTHER_CHURCH = re.compile(
    r"catholic|katolik|ካቶሊ|protestant|evangel|lutheran|m[ae]kan[aei]*\W*(?:[ie]*y*[ie]*sus|jesus)"
    r"|መካ[ነና] ?[ኢእ]የሱስ|kale.?h[iey]*w[eoa]t|ቃለ ?ሕይወት|ቃለ ?ህይወት|pentecost|adventist|misiyon"
    r"|ሉተራን|ሉተረን|ፕሮቴስታን|ፕሮቴስተን|ኢቫን[ጀጄ]ሊ|ኤቫን[ጀጄ]ሊ|[ጴጰፔ]ን[ጤቴ]|latter.?day saints|የኋለኛው ቀን ቅዱሳን"
    r"|mosque|masjid|መስጊድ|መስጅድ",
    re.IGNORECASE,
)
# "Orthodox Tewahedo": the name says it (Tewahedo is our church's own word).
OUR_CHURCH_WORDS = re.compile(
    r"orth?h?odo(?:x|ks)|ortoodoks|tewah[ei]do|tawahidoo|ኦርቶዶክስ|ተዋሕዶ|ተዋህዶ", re.IGNORECASE
)
# Tewahedo spelled out (Tewahdo, Tewahido, Tewadeho...): "Ooltewah" is a US town and
# "Tewah" a word in an Indonesian Pentecostal church's name.
ABROAD_TEWAHEDO = re.compile(r"\bt[ae]wa(?:h[aei]?d|deh)|ተዋሕዶ|ተዋህዶ", re.IGNORECASE)
# Names of the other Orthodox churches (Coptic is "Koptyjski" in Polish...)
OTHER_ORTHODOX_NAMES = re.compile(
    r"\b(?:copt|kopt|greek|greece|grec|griech|armen|russia|syria|serb|romanian|rumän|bulgar|ukrain)"
    r"|ግሪክ|ግረክ|ግሪኮች|አርመን|ኮፕት|ቅብጥ|ሩሲያ|ራሽያ",
    re.IGNORECASE,
)
# Ethiopian/Eritrean in other languages too (Äthiopisch, Ethiopische, Éthiopienne...)
ABROAD_OURS = re.compile(r"ethiopi|[äa]thiopi|éthiopi|etiop|eritre|érythr|ኢትዮጵያ|ኤርትራ", re.IGNORECASE)
# Words only Orthodox church names use: ደብረ (mount), ገዳም (monastery), ቅዱስ (saint),
# አቡነ (our father), ጸበል (holy water), and saints we have no page for yet.
ORTHODOX_SIGNS_AM = [
    "ደብረ",
    "ገዳም",
    "ቅዱስ",
    "ቅድስት",
    "አቡነ",
    "ጸበል",
    "ፋኑኤል",
    "ሊባኖስ",
    "ፊልጶስ",
    "ጽዮን",
    "ያሬድ",
    "ገሪማ",
    "ይምርሀነ ክርስቶስ",
]
ORTHODOX_SIGNS_EN = re.compile(
    r"\b(debre|gedam[e]?|kidus|kidist|kedus|abune|tsebel|fanuel|libanos|filipos|tsion"
    r"|tseyon|yared|yemrehane)\b",
    re.IGNORECASE,
)
# Towns and districts named like a church ("Debre Zeit", "Kirkos", "Lideta"): a church
# named after its town is not shown to be ours by that, so they are taken out first.
PLACE_NAMES = re.compile(
    r"debre\W*(?:berh?an|birh?an|markos|tabor|zeit|sina|work|elias)|bishoftu"
    r"|\b(?:kirkos|lideta|ledeta|arada|yeka|bole|gulele|kolfe|akaki|nifas silk|bulgaria)\b"
    r"|ደብረ ?(?:ብርሃን|ብርሀን|ማርቆስ|ታቦር|ዘይት|ሲና|ወርቅ|ኤልያስ)|ቂርቆስ ክፍለ ከተማ|ልደታ ክፍለ ከተማ|ቡልጋሪያ",
    re.IGNORECASE,
)
# Protestant churches are named Amanuel too: that name alone is not enough.
NOT_ENOUGH_ALONE = {"amanuel"}
# English names as every church writes them ("St. Mary", "St. George", "Trinity"):
# Catholic and Protestant churches have them too. Only the Ethiopian forms count
# (Mariam, Giyorgis, Mikael, Selassie...) when the name has no Ge'ez letters.
WESTERN_SAINT_NAMES = re.compile(
    r"\b(?:mary|merry|virgin|george|michael|gabriel|mark|john|joseph|peter|paul|stephen"
    r"|thomas|elijah|trinity|emmanuel|immanuel|holy savio(?:u)?r|saviou?r of the world)\b",
    re.IGNORECASE,
)
# Map objects that can be a church: a place of worship or a monastery (ገዳም), a church
# building, or a church compound whose name says it is a church.
CHURCH_BUILDINGS = {"church", "cathedral", "chapel"}
CHURCH_PLACE_WORDS = re.compile(r"church|monast|gedam|ቤተ ?ክርስቲያን|ቤተክርስትያን|ቤ/ክ|ገዳም", re.IGNORECASE)
# A graveyard, or a Timket ground (ጥምቀተ ባህር): the tabot visits, people don't gather
# there. Nor a museum, or the Church's office ("Ethiopian Orthodox church Bahrdar Office").
NOT_A_CHURCH = re.compile(r"grave|cemet|timket|ጥምቀተ|ታቦት ማደሪያ|መቃብር|museum|ሙዚየም|\boffice\b|ጽ/ቤት|ጽሕፈት ቤት|ጽህፈት ቤት", re.IGNORECASE)


def _names(tags: dict[str, str]) -> str:
    return " ".join(v for k, v in tags.items() if k == "name" or k.startswith("name:"))


def is_church_place(tags: dict[str, str]) -> bool:
    """Could this map object be a church at all (whatever its religion)?"""
    amenity = tags.get("amenity")
    names = _names(tags)
    if NOT_A_CHURCH.search(names):
        return False
    if amenity in ("place_of_worship", "monastery"):
        return True
    if amenity or tags.get("shop") or tags.get("office") or tags.get("landuse") == "cemetery":
        return False  # a graveyard, school, office... (even a church's)
    if tags.get("building") in CHURCH_BUILDINGS:
        return True
    # Some big churches are drawn only as a building ("building=yes"): St. George
    # Cathedral in Piassa is tagged Ethiopian Orthodox, others say church in their name.
    if tags.get("building") in ("yes", "religious") and not tags.get("tourism"):
        if tags.get("denomination", "").lower() in OUR_DENOMINATIONS:
            return True
        if CHURCH_PLACE_WORDS.search(names):
            return True
    return tags.get("landuse") == "religious" and bool(CHURCH_PLACE_WORDS.search(names))


def _has_orthodox_signs(tags: dict[str, str]) -> bool:
    names = PLACE_NAMES.sub(" ", _names(tags))
    am = skeleton(names)
    if OUR_CHURCH_WORDS.search(names) or ORTHODOX_SIGNS_EN.search(names):
        return True
    if any(skeleton(sign) in am for sign in ORTHODOX_SIGNS_AM):
        return True
    if not ETHIOPIC.search(names):
        names = WESTERN_SAINT_NAMES.sub(" ", names)
    saint = guess_saint(names)
    return saint is not None and saint not in NOT_ENOUGH_ALONE


def _shows_ethiopian(tags: dict[str, str]) -> bool:
    """Something in the name is Ethiopian: the word, Tewahedo, Ge'ez letters, or an
    Ethiopian saint or church word (Mariam, Medhane Alem, Debre...)."""
    names = _names(tags)
    return bool(
        ABROAD_OURS.search(names)
        or ABROAD_TEWAHEDO.search(names)
        or ETHIOPIC.search(names)
        or _has_orthodox_signs(tags)
    )


def is_our_church(tags: dict[str, str], country: str) -> bool:
    """An Ethiopian (or Eritrean) Orthodox Tewahedo church?"""
    if not is_church_place(tags):
        return False
    religion = tags.get("religion", "").lower()
    if religion and religion != "christian" and not re.search(r"orthodox|tewah", religion):
        return False  # a mosque, synagogue...
    denomination = tags.get("denomination", "").lower()
    names = _names(tags)
    home = country in HOME_COUNTRIES
    # Another Orthodox church's name wins over the tag, everywhere ("Koptyjski Kościół"
    # tagged ours, the Greek church in Addis tagged "orthodox"), unless the name says
    # Tewahedo. Place names go first: "Bulgaria" is a neighbourhood in Addis.
    without_places = PLACE_NAMES.sub(" ", names)
    if OTHER_ORTHODOX_NAMES.search(without_places) and not ABROAD_TEWAHEDO.search(names):
        return False
    # A tag of ours on a name of another church: the name wins, as a wrong tag must
    # not send anyone there ("Yek'Idist Terez Yekatolik Misiyon", a Catholic mission).
    if CLEARLY_ANOTHER_CHURCH.search(without_places) and not ABROAD_TEWAHEDO.search(names):
        return False
    if denomination in OUR_DENOMINATIONS or re.search(r"orthodox|tewah", religion):
        # trust the tag ("St John the Baptist" is ours). Abroad a church building of
        # another church may be tagged ours ("Kuratie Heilig Geist"): there the name
        # must show something Ethiopian too (a building with no name shows nothing).
        return home or (bool(names) and _shows_ethiopian(tags))
    in_ethiopia = country == ETHIOPIA
    if in_ethiopia and (denomination == "eotc" or "orthodox" in denomination):
        return not any(other in denomination for other in OTHER_ORTHODOX)  # "orthodox_coptic"
    # A plain "orthodox" tag abroad may be Greek or Russian: the name decides (below).
    if (denomination and denomination != "orthodox") or OTHER_CHURCH_WORDS.search(names):
        return False
    # No denomination: only when the name says so. Outside Ethiopia a saint's name
    # is not enough (Catholic churches are named after St Michael too).
    if in_ethiopia:
        return _has_orthodox_signs(tags)
    # Abroad "Orthodox" alone may be Greek or Russian, "Ethiopian" alone Protestant:
    # the name must say Tewahedo, or Ethiopian/Eritrean together with Orthodox, or be
    # an Amharic name that would count in Ethiopia ("ደብረ ሰላም ቅዱስ ሚካኤል").
    name_am, _ = split_name(tags)
    return bool(
        ABROAD_TEWAHEDO.search(names)
        or (ABROAD_OURS.search(names) and OUR_CHURCH_WORDS.search(names))
        or (name_am and _has_orthodox_signs({"name": name_am}))
    )


# ---------- names ----------

ETHIOPIC = re.compile(r"[ሀ-፿]")
LATIN = re.compile(r"[A-Za-z]")
# "… በ፲፱፻፴፰ ዓ.ም ተመሠረተ" (founded in 1938 E.C.): a note, not part of the name
FOUNDED = re.compile(r"\s*በ?\s*[፩-፼0-9]+.*ተመ[ሠሰ]ረተ\.?\s*$")


def _clean(text: str) -> str | None:
    text = FOUNDED.sub("", text)
    text = re.sub(r"\s+", " ", text).strip(" ,.-።፡")
    return text or None


def _words(text: str) -> list[str]:
    """The words of [text]. A word joining both scripts with "-" is two words
    ("Shiromeda-ሽሮሜዳ"); other hyphens stay ("Debre-Libanos")."""
    words = []
    for word in text.split():
        if ETHIOPIC.search(word) and LATIN.search(word):
            words += [w for w in word.split("-") if w]
        else:
            words.append(word)
    return words


def split_name(tags: dict[str, str]) -> tuple[str | None, str | None]:
    """(Amharic name, English name). OSM often puts both in one `name`, or several
    names joined with ";": the Ethiopic words are the Amharic name, the Latin ones
    the English name. name:am and name:en win when they are set. Some mappers
    type the Amharic name into name:en (or another name:xx): with no other
    Amharic name, that one is used."""
    am = en = None
    for part in tags.get("name", "").split(";"):
        words = _words(part)
        if am is None and any(ETHIOPIC.search(w) for w in words):
            am = _clean(" ".join(w for w in words if ETHIOPIC.search(w)))
        if en is None and any(LATIN.search(w) and not ETHIOPIC.search(w) for w in words):
            en = _clean(" ".join(w for w in words if not ETHIOPIC.search(w)))
    if tags.get("name:am") and ETHIOPIC.search(tags["name:am"]):
        # only its Ethiopic words: "Aynalem ዓይኒ ዓለም" typed into name:am is ዓይኒ ዓለም
        am = _clean(" ".join(w for w in _words(tags["name:am"]) if ETHIOPIC.search(w)))
    if tags.get("name:en") and not ETHIOPIC.search(tags["name:en"]):
        en = _clean(tags["name:en"])
    if am is None:
        typed_elsewhere = (v for k, v in tags.items() if k.startswith("name:") and ETHIOPIC.search(v))
        if found := next(typed_elsewhere, None):
            am = _clean(" ".join(w for w in _words(found) if ETHIOPIC.search(w)))
    return am, en


# ---------- which saint (tabot) ----------

# Letters that sound the same are written in several ways (ሐ ኀ ሀ, ሠ ሰ, ዐ አ, ፀ ጸ),
# and the vowel changes the letter (ማርያም / ማሪያም). So Amharic names are compared
# by their "skeleton": every letter becomes the first form of its row, e.g.
# መድኃኔ ዓለም and መድሀኒአለም both become መደሀነአለመ.
SAME_SOUND = {"ሐ": "ሀ", "ኀ": "ሀ", "ኸ": "ሀ", "ሠ": "ሰ", "ዐ": "አ", "ፀ": "ጸ"}


def skeleton(text: str) -> str:
    out = []
    for ch in text:
        code = ord(ch)
        if 0x1200 <= code <= 0x135A:
            first = chr(code - (code - 0x1200) % 8)
            out.append(SAME_SOUND.get(first, first))
    return "".join(out)


def latin_letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


# Most specific first: "ኪዳነ ምሕረት" and "ልደታ ለማርያም" also contain Mary's name,
# and "ገብረ መንፈስ ቅዱስ" must not be read as Gabriel.
# (saint id, Amharic spellings, English pattern on the letters only)
SAINT_NAMES: list[tuple[str, list[str], str]] = [
    ("kidane-mihret", ["ኪዳነ ምሕረት"], r"kidanem"),
    ("lideta", ["ልደታ"], r"lideta|ledeta"),
    ("baata", ["በዓታ ለማርያም", "በዓታ ማርያም"], r"baata|beata|baeta"),  # "በዓታ" alone hides in "በኢትዮጵያ"
    ("habte-mariam", ["ሀብተ ማርያም"], r"habtemar"),
    ("gebre-menfes-kidus", ["ገብረ መንፈስ ቅዱስ"], r"gebrem[ae]n[ie]?f[ae]s|gabramanfas"),
    ("bale-wold", ["ባለ ወልድ"], r"b[ae]+l[ae]?w[oe]ld"),
    ("egziabher-ab", ["እግዚአብሔር አብ"], r"egziabherab"),
    ("medhane-alem", ["መድኃኔ ዓለም"], r"med[ie]?h?an[iey]+alem|saviou?rofthe?world"),
    ("tekle-haymanot", ["ተክለ ሃይማኖት"], r"tek[ea]?l[ea]h?a[iy]m[ae]?no?t"),
    ("hanna-iyakem", ["ኢያቄም"], r"iyakem|joachim"),
    ("selassie", ["ሥላሴ"], r"[sc][ei]l+as+[ie]|trinity"),
    ("st-george", ["ጊዮርጊስ"], r"g[iy]*[eo]+rg"),
    ("st-gabriel", ["ገብርኤል"], r"g[ae]b[aei]?r[iae]*l"),
    ("st-michael", ["ሚካኤል"], r"mi(k|ch|c)[aie]+l"),
    ("st-uriel", ["ዑራኤል"], r"ur[ia]el"),
    ("amanuel", ["አማኑኤል"], r"[ae]m+an+[uo]e?a?l"),
    ("kirkos", ["ቂርቆስ", "ጨርቆስ"], r"kirkos|qirqos|cherkos|chirkos"),
    ("estifanos", ["እስጢፋኖስ"], r"estifanos|istifanos|stephen"),
    ("ewostatewos", ["ኤዎስጣቴዎስ"], r"ewostat"),
    ("aregawi", ["አረጋዊ"], r"aregawi"),
    ("merkorios", ["መርቆሬዎስ"], r"merkor|mercur"),
    ("elias", ["ኤልያስ"], r"elias|elijah|eliyas|elyas"),
    ("thaddeus", ["ታዴዎስ"], r"thadd|tadewos"),
    ("markos", ["ማርቆስ"], r"markos|stmark"),
    ("arsema", ["አርሴማ"], r"arsema|arsima|hripsime"),
    ("st-raguel", ["ራጉኤል"], r"ragu[ae]l"),
    ("st-rufael", ["ሩፋኤል"], r"r[ua](?:ph|f)ael"),
    ("petros-paulos", ["ጴጥሮስ", "ጳውሎስ"], r"petros|paulos|peterandpaul"),
    ("thomas", ["ቅዱስ ቶማስ"], r"thomas|tomas"),  # "ቶማስ" alone hides in "ተመሠረተ"
    ("yohannes", ["ዮሐንስ"], r"yohan|john|jhon"),
    ("kiros", ["አባ ኪሮስ", "አቡነ ኪሮስ"], r"kiros"),  # "ኪሮስ" alone hides in "ክርስቶስ"
    ("meskel", ["መስቀል"], r"meskel|maskal|holycross"),
    ("iyesus", ["ኢየሱስ"], r"iyesus|eyesus|jesus"),
    ("st-mary", ["ማርያም"], r"mar+[iy]+am|maariyaam|mary|merry|virgin"),
]
# Short names that count only as a whole word ("አቦ" is Abune Gebre Menfes Kidus).
WHOLE_WORDS = {"gebre-menfes-kidus": {"አቦ", "abo"}}
_AM_SKELETONS = [(sid, [skeleton(n) for n in names]) for sid, names, _ in SAINT_NAMES]
_EN_PATTERNS = [(sid, re.compile(pattern)) for sid, _, pattern in SAINT_NAMES]


def guess_saint(*names: str | None) -> str | None:
    """The saint a church is dedicated to, guessed from its names; None when unclear.
    A guess only: wrong ones are fixed in data/church_overrides.json."""
    text = " ".join(n for n in names if n)
    am = skeleton(text)
    en = latin_letters(text)
    words = set(re.sub(r"[^\w\s]", " ", text.lower()).split())
    for (saint_id, skeletons), (_, pattern) in zip(_AM_SKELETONS, _EN_PATTERNS, strict=True):
        if (
            any(s in am for s in skeletons)
            or pattern.search(en)
            or WHOLE_WORDS.get(saint_id, set()) & words
        ):
            return saint_id
    return None


# ---------- one record ----------


def _localized(value: str | None) -> tuple[str | None, str | None]:
    """A place name into (Amharic, English) by its script; one typed in both
    ("Aynalem ዓይኒ ዓለም") gives each language its own words."""
    if not value:
        return None, None
    value = value.strip()
    if ETHIOPIC.search(value) and LATIN.search(value):
        return split_name({"name": value})
    return (value, None) if ETHIOPIC.search(value) else (None, value)


def church_from_osm(
    osm_type: str, osm_id: int, lat: float, lon: float, tags: dict[str, str], country: str
) -> dict | None:
    """One of our church records (as in data/churches.json), or None if not ours."""
    if not is_our_church(tags, country):
        return None
    name_am, name_en = split_name(tags)
    area_am, area_en = _localized(
        tags.get("addr:suburb") or tags.get("addr:neighbourhood") or tags.get("addr:district")
    )
    return {
        "id": f"osm-{osm_type[0]}{osm_id}",  # e.g. osm-w123 for way 123
        "source_ref": f"{osm_type}/{osm_id}",  # https://www.openstreetmap.org/way/123
        "name_am": name_am,
        "name_en": name_en,
        "area_am": area_am,
        "area_en": area_en,
        "city": tags.get("addr:city"),
        "country": country,
        "latitude": round(lat, 6),
        "longitude": round(lon, 6),
        "dedicated_to": guess_saint(name_am, name_en),
        "phone": tags.get("phone") or tags.get("contact:phone"),
        "website": tags.get("website") or tags.get("contact:website"),
    }


# ---------- the same church twice ----------

SAME_PLACE_KM = 0.15
SAME_NAME_KM = 0.5  # the same name this close: one church mapped twice


# (south, north, west, east), a little wider than each country.
COUNTRY_BOXES = {"ET": (3.3, 15.0, 32.9, 48.1), "ER": (12.3, 18.1, 36.4, 43.2)}


def position_problem(country: str, lat: float, lng: float) -> str | None:
    """Why a typed position can't be right for a church in [country], or None.
    Catches latitude and longitude typed the wrong way round (38.7, 9.0 is in
    the Mediterranean, nowhere near Addis Ababa's 9.0, 38.7)."""
    box = COUNTRY_BOXES.get(country)
    if box is None:
        return None

    def inside(la: float, ln: float) -> bool:
        return box[0] <= la <= box[1] and box[2] <= ln <= box[3]

    if inside(lat, lng):
        return None
    if inside(lng, lat):
        return "Latitude and longitude look swapped (Addis Ababa is about 9.0, 38.7)."
    return f"That position is not in {'Ethiopia' if country == 'ET' else 'Eritrea'}: check it on a map."


def km_between(a: dict, b: dict) -> float:
    """Distance between two records, in km (haversine, like the API)."""
    lat1, lon1, lat2, lon2 = map(
        math.radians, (a["latitude"], a["longitude"], b["latitude"], b["longitude"])
    )
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371.0 * math.asin(math.sqrt(min(1.0, h)))


def _named(c: dict) -> bool:
    return bool(c["name_am"] or c["name_en"])


def _name_key(c: dict) -> str:
    return skeleton(c["name_am"] or "") + latin_letters(c["name_en"] or "")


def _same_church(a: dict, b: dict) -> bool:
    """OSM often has a church twice: a pin and the building's outline. Two records
    this close are one church when one has no name or both have the same saint;
    with the same name they may be a bit further apart."""
    km = km_between(a, b)
    if _named(a) and _named(b) and _name_key(a) == _name_key(b):
        return km <= SAME_NAME_KM
    if km > SAME_PLACE_KM:
        return False
    if not _named(a) or not _named(b):
        return True
    return a["dedicated_to"] is not None and a["dedicated_to"] == b["dedicated_to"]


def _richness(c: dict) -> tuple[int, str]:
    # the record with more details wins; then the smaller id, so re-runs keep the same id
    return (-sum(v is not None for v in c.values()), c["id"])


def merge_duplicates(churches: list[dict]) -> list[dict]:
    """One record per church: the richest one, with empty fields filled from the other."""
    # Look only at neighbours: records are put in squares of about 1 km.
    squares: dict[tuple[int, int], list[dict]] = {}
    out: list[dict] = []
    for church in sorted(churches, key=_richness):
        key = (int(church["latitude"] * 100), int(church["longitude"] * 100))
        nearby = [
            kept
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
            for kept in squares.get((key[0] + dx, key[1] + dy), [])
        ]
        twin = next((kept for kept in nearby if _same_church(kept, church)), None)
        if twin is None:
            squares.setdefault(key, []).append(church)
            out.append(church)
        else:
            for field, value in church.items():
                if twin.get(field) is None:
                    twin[field] = value
    return sorted(out, key=lambda c: c["id"])


# ---------- the area of churches with no address ----------

# How far (km) a place's name reaches: a neighbourhood is small, a town big.
# No place=locality: in Ethiopia those are mostly old imported points for streams
# ("... Shet'"), hills, plateaus, old provinces and single buildings, not areas
# where people live, so they gave many churches a wrong area.
PLACE_REACH_KM = {
    "neighbourhood": 1.5,
    "quarter": 2.0,
    "hamlet": 2.0,
    "suburb": 3.0,
    "village": 4.0,
    "town": 7.0,
    "city": 10.0,
}


# A place point named after one building or site is not an area to show under a
# church: "Lideta Gebri'El Bete Kristiyan", "Bole Lemi Industrial Park",
# "Adigrat Polis T'Abiya", "EECMY Residential Area". Nor is a stream or river
# imported as a neighbourhood: "Kurtume Stream" (ኩርቱሜ ምንጭ) stood for Ayer Tena,
# "Ghiliffalegn Stream" for Bole Medhane Alem.
NOT_AN_AREA = re.compile(
    r"bete\W*kristiyan|church|ቤተ ?ክርስቲያን|ቤተክርስትያን|ቤ/ክ|eecmy|industrial|ኢንዳስትሪያል"
    r"|faberika|factory|\bpolis\b|police|mengist|plateau"
    r"|\bstream\b|\briver\b|\bwenz\b|\bshet'?(?!\w)",
    re.IGNORECASE,
)


def _place_name(name: str | None) -> str | None:
    """A place's name without a mapper's note: "Rufa'El (1)", "Kuter (Total)" and
    "/ Zenzelma" become "Rufa'El", "Kuter" and "Zenzelma"."""
    if not name:
        return None
    name = re.sub(r"\s*\([^)]*\)$", "", name).strip(" /,.-;:")
    return name or None


def place_from_osm(lat: float, lon: float, tags: dict[str, str]) -> dict | None:
    """A named neighbourhood, village or town, or None."""
    reach = PLACE_REACH_KM.get(tags.get("place", ""))
    name_am, name_en = (_place_name(n) for n in split_name(tags))
    if reach is None or not (name_am or name_en):
        return None
    if NOT_AN_AREA.search(f"{name_am or ''} {name_en or ''}"):
        return None
    return {
        "latitude": lat,
        "longitude": lon,
        "name_am": name_am,
        "name_en": name_en,
        "reach_km": reach,
    }


def add_nearest_places(churches: list[dict], places: list[dict]) -> int:
    """Churches with no address get the name of the nearest place that reaches them
    as their area: most churches have no name, and "ቤተ ክርስቲያን · ኮተቤ" can be found.
    Returns how many got one."""
    squares: dict[tuple[int, int], list[dict]] = {}
    for place in places:  # squares of about 11 km: the largest reach fits in 3 x 3
        key = (int(place["latitude"] * 10), int(place["longitude"] * 10))
        squares.setdefault(key, []).append(place)
    count = 0
    for church in churches:
        if church["area_am"] or church["area_en"]:
            continue
        key = (int(church["latitude"] * 10), int(church["longitude"] * 10))
        nearby = [
            (km_between(church, p), p)
            for dx in (-1, 0, 1)
            for dy in (-1, 0, 1)
            for p in squares.get((key[0] + dx, key[1] + dy), [])
        ]
        reached = [(km, p) for km, p in nearby if km <= p["reach_km"]]
        if reached:
            _, place = min(reached, key=lambda pair: pair[0])
            church["area_am"], church["area_en"] = place["name_am"], place["name_en"]
            count += 1
    return count


# ---------- which country a point is in ----------
# Country borders come from Natural Earth (public domain), a file that lists each
# country as polygons (rings of (lon, lat) corners).

Country = tuple[str, tuple[float, float, float, float], list[list[list[float]]]]


def countries_from_geojson(geojson: dict) -> list[Country]:
    """Each country's two-letter code, its box (to skip it quickly) and its rings."""
    countries = []
    for feature in geojson["features"]:
        props = feature["properties"]
        code = props.get("ISO_A2_EH") or props.get("ISO_A2")  # _EH: France, Norway...
        if not code or code == "-99":
            continue  # e.g. N. Cyprus: no code of its own
        geometry = feature["geometry"]
        polygons = geometry["coordinates"]
        if geometry["type"] == "Polygon":
            polygons = [polygons]
        rings = [polygon[0] for polygon in polygons]  # the outside line (lakes ignored)
        lons = [p[0] for ring in rings for p in ring]
        lats = [p[1] for ring in rings for p in ring]
        countries.append((code, (min(lats), min(lons), max(lats), max(lons)), rings))
    return countries


def _inside(lat: float, lon: float, ring: list[list[float]]) -> bool:
    """Ray casting: go east from the point and count the border lines crossed;
    an odd count means inside."""
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > lat) != (y2 > lat) and lon < x1 + (lat - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _gap(lat: float, lon: float, ring: list[list[float]]) -> float:
    """How far the point is from the ring's border lines, in degrees (roughly)."""
    best = math.inf
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        dx, dy = x2 - x1, y2 - y1
        # the closest spot on this line: t=0 is its start, t=1 its end
        t = ((lon - x1) * dx + (lat - y1) * dy) / (dx * dx + dy * dy) if dx or dy else 0.0
        t = max(0.0, min(1.0, t))
        best = min(best, math.hypot(lon - (x1 + t * dx), lat - (y1 + t * dy)))
    return best


COAST_DEGREES = 0.25  # ~25 km: the simple borders cut off some coasts and small islands


def country_at(lat: float, lon: float, countries: list[Country]) -> str | None:
    near: tuple[float, str] | None = None
    for code, (south, west, north, east), rings in countries:
        m = COAST_DEGREES
        if not (south - m <= lat <= north + m and west - m <= lon <= east + m):
            continue
        if any(_inside(lat, lon, ring) for ring in rings):
            return code
        # not inside: how close is this country's border? (in degrees, roughly)
        gap = min(_gap(lat, lon, ring) for ring in rings)
        if gap <= m and (near is None or gap < near[0]):
            near = (gap, code)
    return near[1] if near else None
