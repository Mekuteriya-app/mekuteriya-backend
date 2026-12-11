from mekuteriya_backend.synaxarium_en import parse_synaxarium

BOOK = """THE ETHIOPIAN SYNAXARIUM
THE FIRST MONTH
Meskerem 09
(September 19)
IN THE NAME OF THE FATHER AND THE SON AND THE HOLY SPIRIT,
ONE GOD. AMEN.
On this day the holy father Abba Bishora (Pisoura), Bishop of the city of
Masil, became a martyr. He was a good shep-
herd.
Salutation to Bishora.
And on this day Fasiledes and many men were martyred.
Glory be to God Who is glorified in His Saints. Amen.

18
THE ETHIOPIAN SYNAXARIUM
Paguemen 06
(September 10)
IN THE NAME OF THE FATHER AND THE SON AND THE HOLY SPIRIT,
ONE GOD. AMEN.
On this day the year ends.
Glory be to God Who is glorified in His Saints. Amen.
Meskerem 09
(September 19)
On this day a second copy of a day the book printed twice.
LIST OF THE SAINTS, MARTYRS, AND EVENTS COMMEMORATED
"""

INDEX = """LIST OF THE SAINTS, MARTYRS, AND EVENTS COMMEMORATED
                 IN THE ETHIOPIAN SYNAXARIUM
MESKEREM
   DAY
   9      Pisoura.
          Fasiladas and his fellow
               martyrs.
Index                                       The Ethiopian Synaxarium
PAGUEMEN
   6      End of the year.
"""


def parse():
    return parse_synaxarium(BOOK, INDEX)


def test_days_are_found_and_the_duplicate_day_is_skipped():
    days = parse()
    assert [(d.month, d.day) for d in days] == [(1, 9), (13, 6)]


def test_entries_are_split_and_prayers_and_page_headers_removed():
    meskerem_9 = parse()[0]
    assert [e.position for e in meskerem_9.entries] == [1, 2]
    first, second = meskerem_9.entries
    assert first.text.startswith("On this day the holy father Abba Bishora")
    assert "good shepherd." in first.text  # word broken over two lines is joined
    assert first.text.endswith("Salutation to Bishora.")  # the hymn stays
    assert second.text == "And on this day Fasiledes and many men were martyred."
    for entry in meskerem_9.entries:
        assert "IN THE NAME" not in entry.text
        assert "Glory be to God" not in entry.text
        assert "ETHIOPIAN SYNAXARIUM" not in entry.text


def test_index_names_become_short_names():
    first, second = parse()[0].entries
    assert first.name == "Pisoura"
    assert second.name == "Fasiladas and his fellow martyrs"  # wrapped line joined


def test_entry_without_an_index_name_uses_its_first_sentence():
    days = parse_synaxarium(BOOK)  # no index given
    assert days[0].entries[1].name == "And on this day Fasiledes and many men were martyred."


def test_the_last_day_does_not_include_the_index():
    pagume_6 = parse()[-1]
    assert pagume_6.entries[-1].text == "On this day the year ends."
    assert pagume_6.entries[-1].name == "End of the year"


def _day(name: str, *entries: str) -> str:
    return f"{name}\n(November 1)\n" + "\n".join(entries) + "\nGlory be to God Who is glorified in His Saints. Amen.\n"


def test_a_copied_day_keeps_only_its_index_names():
    # In the real book ኅዳር 11 prints ኅዳር 10's pages again.
    book = (
        _day("HEDAR 10", "On this day fifty nuns with their mother Sofia became martyrs.")
        + _day("HEDAR 11", "On this day fifty nuns with their mother Sofia became martyrs.")
    )
    index = "LIST OF THE SAINTS, MARTYRS, AND EVENTS COMMEMORATED\nHEDAR\n   DAY\n  10     Sofia and fifty nuns.\n  11     Hannah, mother of the Virgin Mary.\n"
    hedar_10, hedar_11 = parse_synaxarium(book, index)
    assert hedar_10.entries[0].text.startswith("On this day fifty nuns")
    assert [(e.name, e.text) for e in hedar_11.entries] == [("Hannah, mother of the Virgin Mary", "")]


def test_hedar_21_gets_the_festival_of_mary_first_with_no_text():
    book = _day(
        "HEDAR 21",
        "And on this day also died Saint Gregory, the worker of signs.",
        "And on this day also died the holy father Abba Cosmas, who loved Mary.",
        "And on this day also are commemorated the holy martyrs Alphaeus and others.",
        "And on this day also died Abba John of the city of Asyut.",
        "And on this day took place the translation of the body of Saint Deborah.",
    )
    entries = parse_synaxarium(book)[0].entries
    assert [e.position for e in entries] == [1, 2, 3, 4, 5, 6]
    assert (entries[0].name, entries[0].text) == ("Festival of the Virgin Mary", "")
    assert entries[2].name == "Archbishop Cosmas"
    assert entries[2].text.startswith("And on this day also died the holy father Abba Cosmas")


def test_a_festival_mentioned_in_passing_is_not_a_major_feast():
    from mekuteriya_backend.load_content import _FESTIVAL

    assert _FESTIVAL.search("And on this day is celebrated the festival of Raguel")
    assert _FESTIVAL.search("On this day is celebrated a festival in honor of our Lady")
    assert not _FESTIVAL.search("and on it a festival is held in Rome in honor of Stephen")
