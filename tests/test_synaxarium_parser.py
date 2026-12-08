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
