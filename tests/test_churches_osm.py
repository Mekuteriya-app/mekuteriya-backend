"""The rules that turn OpenStreetMap places into our churches (no database)."""

import pytest

from mekuteriya_backend.churches_osm import (
    _localized,
    add_nearest_places,
    church_from_osm,
    countries_from_geojson,
    country_at,
    guess_saint,
    is_our_church,
    merge_duplicates,
    place_from_osm,
    position_problem,
    skeleton,
    split_name,
)

CHURCH = {"amenity": "place_of_worship", "religion": "christian"}


@pytest.mark.parametrize(
    ("tags", "country", "ours"),
    [
        ({"denomination": "ethiopian_orthodox"}, "US", False),  # abroad, no name: unchecked
        ({"denomination": "ethiopian_orthodox"}, "ET", True),  # at home the tag is enough
        # another Orthodox church's name wins over the tag, in Ethiopia too
        ({"denomination": "orthodox", "name": "Greek Orthodox Church of St Frumentius"}, "ET", False),
        ({"denomination": "oriental_orthodox", "name": "Coptic St Mark"}, "ET", False),
        ({"denomination": "orthodox_coptic"}, "ET", False),
        ({"denomination": "orthodox", "name": "Bulgaria Mikael"}, "ET", True),  # Addis area
        ({"denomination": "eritrean_orthodox"}, "ER", True),
        ({"denomination": "orthodox", "name": "saint jhon the baptist church"}, "ET", True),
        ({"denomination": "orthodox"}, "GR", False),  # Greek Orthodox abroad
        ({"denomination": "protestant", "name": "St. Michael"}, "ET", False),
        ({"name": "Bole Bible Baptist Church"}, "ET", False),  # no denomination
        ({"name": "Geja Kale Hiwot"}, "ET", False),
        ({"name": "ቅዱስ ሚካኤል ቤተ ክርስቲያን"}, "ET", True),  # a saint's name
        ({"name": "Eastridge Church Addis"}, "ET", False),
        ({"name": "Debre Selam Ethiopian Orthodox Tewahedo Church"}, "US", True),
        ({"name": "ደብረ ሰላም ቅዱስ ሚካኤል"}, "DE", True),
        ({"name": "St Nicholas Greek Orthodox Church"}, "US", False),
        ({"name": "St. Michael Church"}, "US", False),  # could be any church
        ({"name": "Ethiopian Evangelical Church"}, "US", False),
        ({"name": "Ethiopian Christian Fellowship Church"}, "US", False),
        ({"name": "St. Mary Ethiopian Orthodox Church"}, "GB", True),
        # abroad: a plain "orthodox" tag, the name says ours
        ({"denomination": "orthodox", "name": "Holy Trinity Ethiopian Orthodox Tewahedo"}, "CA", True),
        ({"denomination": "orthodox", "name": "Ethiopische Orthodoxe Tewahedo Kerk"}, "NL", True),
        ({"name": "Den Etiopiske Ortodokse kirke", "denomination": "ethiopian_orthodox"}, "NO", True),
        # "Tewah" that is not Tewahedo
        ({"name": "GSJA Marturia Jemaat Tewah Pupuh"}, "ID", False),
        ({"name": "Ooltewah United Methodist Church"}, "US", False),
        # tagged ours, but the name is another church's
        ({"denomination": "ethiopian_orthodox", "name": "Koptyjski Kościół Ortodoksyjny"}, "PL", False),
        ({"denomination": "ethiopian_orthodox", "name": "Kuratie Heilig Geist"}, "DE", False),
        ({"denomination": "ethiopian_orthodox", "name": "Medhane Alem Parish Arouca"}, "TT", True),
        # tagged ours at home, but the name is a Catholic mission's
        ({"denomination": "ethiopian_orthodox", "name": "Yek'Idist Terez Yekatolik Misiyon Bete Kristiyan"}, "ET", False),
        ({"denomination": "eritrean_orthodox", "name": "st. marry"}, "ER", True),  # home: the tag
        ({"denomination": "orthodox", "name": "coptic orthodox church ኦርቶዶክስ ተዋሕዶ"}, "ER", True),
        (
            {"name": "St. George Ukrainian and St. Gabriel Ethiopian Orthodox Church ተዋህዶ"},
            "CA",
            True,
        ),  # one building, two churches: Tewahedo is said
    ],
)
def test_which_places_are_ours(tags, country, ours):
    assert is_our_church(CHURCH | tags, country) is ours


PLACE = {"amenity": "place_of_worship"}  # no religion: mappers often skip it


def test_churches_drawn_only_as_a_building_are_found():
    # St. George Cathedral in Piassa: a building tagged Ethiopian Orthodox, no amenity
    piassa = {"building": "yes", "denomination": "ethiopian_orthodox", "religion": "christian",
              "name": "ቅዱስ ጊዮርጊስ ቤተ ክርስቲያን", "name:en": "Church of Saint George"}
    assert is_our_church(piassa, "ET")
    assert is_our_church({"building": "yes", "name": "አደባባይ ተክለኃይማኖት ቤተክርስቲያን"}, "ET")
    # not a church: a roadside shrine, the Church's office, the cathedral's museum
    shrine = {"building": "wayside_shrine", "denomination": "ethiopian_orthodox"}
    assert not is_our_church(shrine, "ET")
    office = {"building": "yes", "name": "Ethiopian Orthodox church Bahrdar Office"}
    assert not is_our_church(office, "ET")
    museum = {"building": "yes", "tourism": "museum", "name:en": "Church of Saint George Museum"}
    assert not is_our_church(museum, "ET")
    # a building of another church stays out, as a place of worship would
    assert not is_our_church({"building": "yes", "name": "Mekane Yesus Church"}, "ET")


def test_the_greek_church_in_addis_is_not_ours():
    greek = {"amenity": "place_of_worship", "denomination": "orthodox", "religion": "christian",
             "name": "Greece Orthodox Church", "name:am": "ግረክ ኦርቶዶክስ ቤተ ክርስቲያን"}
    assert not is_our_church(greek, "ET")
    assert not is_our_church(greek | {"name": "ግሪክ ኦርቶዶክስ ቤተ ክርስቲያን"}, "ET")
    assert not is_our_church(PLACE | {"name": "Armenian church", "denomination": "orthodox"}, "ET")




@pytest.mark.parametrize(
    ("tags", "ours"),
    [
        # no religion tag: the name decides
        (PLACE | {"name": "ቅዱስ ገብርኤል ቤተ ክርስቲያን"}, True),
        (PLACE | {"name": "Sululta Silase Orthodox Church"}, True),
        (PLACE | {"name": "ቅድስት አርሴማ ቤተ ክርስቲያን"}, True),  # a saint we have no page for
        (PLACE | {"name": "ደብረ ኃይል ቅዱስ ራጉኤል ቤተ ክርስቲያን"}, True),
        (PLACE | {"name": "Masjid Abubakar"}, False),
        (PLACE | {"name": "ሾንኬ መስጅድ"}, False),
        (PLACE | {"name": "እናት መካነ ኢየሱስ ቤተ ክርስቲያን"}, False),
        (PLACE | {"name": "Mekan Eyesus Church"}, False),
        (PLACE | {"name": "Badessa Hiwot Kale Church"}, False),
        (PLACE | {"name": "Amanuel Hibret Church"}, False),  # Protestant, despite "Amanuel"
        (PLACE | {"name": "Lebu Medhanialem Timket bahir"}, False),  # a Timket ground
        (PLACE | {"name": "Bete Kristiyan"}, False),  # just "church": can't tell
        # a town or district name is not a saint
        (PLACE | {"name": "Debre Zeit Church"}, False),
        (PLACE | {"name": "Kirkos Light Church"}, False),
        (PLACE | {"name": "Kirkos Church"}, False),
        (PLACE | {"name": "Debre Berhan Selassie Church"}, True),  # but Selassie is
        (PLACE | {"name": "ቅዱስ ቂርቆስ ቤተ ክርስቲያን"}, True),
        # Protestant names
        (PLACE | {"name": "Amanuel Church"}, False),  # Amanuel alone: can't tell
        (PLACE | {"name": "ቅዱስ አማኑኤል ቤተ ክርስቲያን"}, True),
        (PLACE | {"name": "Bole International Church"}, False),
        (PLACE | {"name": "Addis Kidan Church"}, False),
        (PLACE | {"name": "Medhane Alem Fellowship"}, False),
        (PLACE | {"name": "መድኃኔዓለም ቸርች"}, False),
        (PLACE | {"name": "Ethiopian Church"}, False),
        (PLACE | {"name": "ቅዱስ ራጉኤል ቤተ ክርስቲያን"}, True),
        (PLACE | {"name": "አፍሪካ ኅብረት ደብረ ምሕረት ቅዱስ ሚካኤል ቤተ ክርስቲያን"}, True),  # African Union
        (PLACE | {"name": "አማኑኤል ኅብረት ቤተ ክርስቲያን"}, False),
        # English names every church uses: only the Ethiopian forms count
        (PLACE | {"name": "St. Mary Church"}, False),
        (PLACE | {"name": "St. Mark Church"}, False),
        (PLACE | {"name": "St. Michael Gambela Church"}, False),
        (PLACE | {"name": "Lafto Mikael Church"}, True),
        (PLACE | {"name": "Lemu Mariam Church"}, True),
        (PLACE | {"name": "Robit Selassie church"}, True),
        (PLACE | {"name": "ቅድስት ማርያም ቤተ ክርስቲያን St. Mary Church"}, True),
        (CHURCH | {"denomination": "orthodox", "name": "St. Mary Church"}, True),  # the tag says
        (PLACE | {"name": "St. Rufael church Fullness of Christ Church"}, False),
        # odd or misspelt tags
        (CHURCH | {"denomination": "eotc", "name": "Otona Kidist Mariam"}, True),
        (CHURCH | {"denomination": "Christian_Orthodox_Church"}, True),
        (CHURCH | {"denomination": "serbian_orthodox", "name": "ደብረ ራማ ቅዱስ ገብርኤል"}, True),
        (CHURCH | {"denomination": "greek_orthodox"}, False),  # a real Greek church in Addis
        (PLACE | {"religion": "orthodox_tewahdo", "name": "meskele eyesus gedam"}, True),
        # not mapped as a place of worship
        ({"amenity": "monastery", "denomination": "orthodox", "name": "Ara Mika'El Gedam"}, True),
        ({"building": "church", "name": "St. Mikael Church"}, True),
        ({"building": "church", "name": "Jinka Mekane Eyesus"}, False),
        ({"landuse": "religious", "name": "Saint Gebriel Orthodox Church"}, True),
        ({"landuse": "religious", "denomination": "orthodox", "name": "Meskel Adebabay"}, False),
        ({"amenity": "grave_yard", "denomination": "orthodox", "name": "Kirkos Grave Yard"}, False),
        ({"landuse": "cemetery", "denomination": "orthodox", "name": "የአስኮ ገብርኢል የመቃብር ቦታ"}, False),
        ({"office": "religion", "denomination": "ethiopian_orthodox", "name": "ቤተክህነት"}, False),
    ],
)
def test_churches_mapped_carelessly_are_still_found(tags, ours):
    assert is_our_church(tags, "ET") is ours


def test_a_mosque_is_never_ours():
    tags = {"amenity": "place_of_worship", "religion": "muslim", "name": "ሚካኤል"}
    assert not is_our_church(tags, "ET")


@pytest.mark.parametrize(
    "name",
    [
        "ቅዱስ ዮሐንስ ሉተራን ቤተ ክርስቲያን",  # Lutheran
        "ቅዱስ ጳውሎስ ፕሮቴስታንት",  # Protestant
        "ቅዱስ ጴጥሮስ ኢቫንጀሊካል",  # Evangelical
        "ቅዱስ ሚካኤል ጴንጤቆስጤ",  # Pentecostal
        "ቅዱስ ዮሐንስ ባፕቲስት",  # Baptist
        "ኢየሱስ ክርስቶስ የኋለኛው ቀን ቅዱሳን",  # Latter-day Saints
    ],
)
def test_other_churches_written_in_amharic_are_not_ours(name):
    assert not is_our_church({**CHURCH, "name": name}, "ET")


@pytest.mark.parametrize(
    "name", ["ቅዱስ ዮሐንስ ሉተራን", "ቅዱስ ጴጥሮስ ኢቫንጀሊካል", "የኋለኛው ቀን ቅዱሳን"]
)
def test_their_amharic_names_win_over_an_orthodox_tag(name):
    tags = {**CHURCH, "denomination": "ethiopian_orthodox", "name": name}
    assert not is_our_church(tags, "ET")


def test_john_the_baptist_in_amharic_is_still_ours():
    assert is_our_church({**CHURCH, "name": "ቅዱስ ዮሐንስ መጥምቅ"}, "ET")


@pytest.mark.parametrize(
    ("country", "lat", "lng", "problem"),
    [
        ("ET", 9.0108, 38.7613, None),  # Addis Ababa
        ("ET", 6.0, 46.5, None),  # the far east of Ethiopia (Ogaden)
        ("ER", 15.3229, 38.9251, None),  # Asmara
        ("ET", 38.7613, 9.0108, "look swapped"),
        ("ER", 38.9251, 15.3229, "look swapped"),
        ("ET", 0.0, 0.0, "not in Ethiopia"),
        ("ER", 9.0108, 38.7613, "not in Eritrea"),  # Addis is not in Eritrea
        ("US", 38.9, -77.0, None),  # other countries are not checked
    ],
)
def test_a_position_must_be_in_its_country(country, lat, lng, problem):
    found = position_problem(country, lat, lng)
    assert found is None if problem is None else problem in found


def test_an_amharic_name_typed_into_name_en_is_the_amharic_name():
    # Real Bole Arabsa node 11384449669: the only name is in name:en.
    tags = {"amenity": "place_of_worship", "name:en": "ቦሌ አራብሳ አቡነ ኪሮስ ቤተክርስቲያን ።"}
    assert split_name(tags) == ("ቦሌ አራብሳ አቡነ ኪሮስ ቤተክርስቲያን", None)
    # Only its Ethiopic words, as with `name`.
    assert split_name({"name:en": "ቢሎያ ገብረ ክርስቶስ biloya Orthodox church"}) == ("ቢሎያ ገብረ ክርስቶስ", None)
    # A real Amharic name still wins.
    assert split_name({"name": "ቅዱስ ገብርኤል", "name:en": "ቅዱስ ሚካኤል"}) == ("ቅዱስ ገብርኤል", None)


def test_a_place_typed_in_both_scripts_gives_each_language_its_words():
    # Seen in Addis Ababa: the whole text went to Amharic, English got nothing.
    assert _localized("Aynalem ዓይኒ ዓለም") == ("ዓይኒ ዓለም", "Aynalem")
    assert _localized("Shiromeda-ሽሮሜዳ") == ("ሽሮሜዳ", "Shiromeda")
    # One script: kept whole, hyphens too.
    assert _localized("Debre-Libanos") == (None, "Debre-Libanos")
    assert _localized("ቦሌ አራብሳ") == ("ቦሌ አራብሳ", None)
    assert split_name({"name": "ሽሮሜዳ ኪዳነ ምሕረት-Kidane Mihret"}) == ("ሽሮሜዳ ኪዳነ ምሕረት", "Kidane Mihret")
    # both scripts typed into name:am (a place near Mekelle): Amharic gets only its own
    aynalem = place_from_osm(13.45, 39.48, {"place": "village", "name:am": "Aynalem ዓይኒ ዓለም", "name": "Aynalem"})
    assert (aynalem["name_am"], aynalem["name_en"]) == ("ዓይኒ ዓለም", "Aynalem")


def test_names_are_split_by_script_and_cleaned():
    assert split_name({"name": "የረር በር ሥላሴ ቤተ ክርስቲያን Yerer Goro Silasse Church"}) == (
        "የረር በር ሥላሴ ቤተ ክርስቲያን",
        "Yerer Goro Silasse Church",
    )
    # the founding year is a note, not part of the name
    assert split_name({"name": "ገነተ ኢየሱስ ቤተ ክርስቲያን በ፲፱፻፲፮ ዓ.ም ተመሠረተ"}) == (
        "ገነተ ኢየሱስ ቤተ ክርስቲያን",
        None,
    )
    # several names joined with ";"
    assert split_name({"name": "Debre Elias;ደብረ ኃይል ቅዱስ ራጉኤል"}) == (
        "ደብረ ኃይል ቅዱስ ራጉኤል",
        "Debre Elias",
    )
    # name:am and name:en win
    assert split_name({"name": "St. Mary", "name:am": "ቅድስት ማርያም", "name:en": "Saint Mary"}) == (
        "ቅድስት ማርያም",
        "Saint Mary",
    )


def test_same_sounding_letters_have_one_skeleton():
    assert skeleton("መድኃኔ ዓለም") == skeleton("መድሀኒአለም")
    assert skeleton("ማርያም") == skeleton("ማሪያም")
    assert skeleton("ዑራኤል") == skeleton("ኡራኤል")


@pytest.mark.parametrize(
    ("name", "saint"),
    [
        ("ቦሌ ደብረ ምሕረት ቅዱስ ሚካኤል", "st-michael"),
        ("Romanat Mika'el", "st-michael"),
        ("Dengolo Gebri'el", "st-gabriel"),
        ("ኪዳነ ምሕረት", "kidane-mihret"),  # not St. Mary
        ("Jate kidanemihret church", "kidane-mihret"),
        ("ልደታ ለማርያም", "lideta"),
        ("Ilkin Abune Gebre Menfes K'Idus", "gebre-menfes-kidus"),  # not Gabriel
        ("St.Abo", "gebre-menfes-kidus"),
        ("መድሃኒዓለም ቤተክርስቲያን", "medhane-alem"),
        ("Holy Trinity Cathedral", "selassie"),
        ("St. George Church", "st-george"),
        ("Kidus Giyorgis", "st-george"),
        ("ኢየሱስ ክርስቶስ", "iyesus"),  # "ኪሮስ" hides in "ክርስቶስ": not Abba Kiros
        ("ቤተ ክርስቲያን በ1930 ተመሠረተ", None),  # "ቶማስ" hides in "ተመሠረተ"
        ("Na'akuto La'ab Church", None),
        ("Aboneh", None),  # "abo" only as a whole word
        # misspellings found on the map
        ("gebrieal", "st-gabriel"),
        ("St.Geberel", "st-gabriel"),
        ("St. Micael", "st-michael"),
        ("tekelehaymanote church", "tekle-haymanot"),
        ("Medihanialem Church", "medhane-alem"),
        ("medaniyalem church", "medhane-alem"),
        ("St. Emanueal Church", "amanuel"),
        ("Debre Genet Kidus Amannuel Ethiopian Orthodox Tewahedo Church", "amanuel"),
        ("Badessa Beale Wolde Church", "bale-wold"),
        ("Abune Gebre Menifes Kidus Church", "gebre-menfes-kidus"),
        ("Aba Yohani Monastry", "yohannes"),
        ("St. Merry Church", "st-mary"),
        ("ቅድስት አርሴማ ቤተ ክርስቲያን", "arsema"),
        ("St. Arsema church", "arsema"),
        ("ደብረ ኃይል ቅዱስ ራጉኤል", "st-raguel"),
        ("St. Rufael church", "st-rufael"),
        ("ብርሃናተ ዓለም ጴጥሮስ ወጳውሎስ", "petros-paulos"),
        ("Petros Paulos Orthodox church", "petros-paulos"),
        ("ጀሞ ደብረ ኃይል ቅዱስ ገብርኤል እና ቅድስት አርሴማ", "st-gabriel"),  # first saint wins
        ("በዓታ ማርያም ቤተክርስቲያን", "baata"),
        ("በኢትዮጵያ ኦርቶዶክስ ተዋህዶ ደጀን ቅዱስ ሚካኤል", "st-michael"),  # "በዓታ" hides in "በኢትዮጵያ"
    ],
)
def test_the_saint_is_guessed_from_the_name(name, saint):
    assert guess_saint(name) == saint


def test_a_record():
    church = church_from_osm(
        "way",
        123,
        9.01234567,
        38.7,
        CHURCH
        | {
            "denomination": "orthodox",
            "name": "St. George",
            "addr:suburb": "ፒያሳ",
            "addr:city": "Addis Ababa",
        },
        "ET",
    )
    assert church is not None
    assert church["id"] == "osm-w123" and church["source_ref"] == "way/123"
    assert church["latitude"] == 9.012346  # 6 decimals: about 10 cm
    assert church["dedicated_to"] == "st-george"
    assert (church["area_am"], church["area_en"]) == ("ፒያሳ", None)


def _record(id_, lat, lon, name_en=None, saint=None, **more):
    return {
        "id": id_,
        "name_am": None,
        "name_en": name_en,
        "latitude": lat,
        "longitude": lon,
        "dedicated_to": saint,
        "phone": None,
    } | more


def test_the_pin_and_the_building_become_one_church():
    pin = _record("osm-n1", 9.0, 38.7, "St. Michael", "st-michael", phone="0911")
    building = _record(
        "osm-w2", 9.0005, 38.7, "Bole Mikael", "st-michael", name_am="ሚካኤል", area_en="Bole"
    )
    [one] = merge_duplicates([pin, building])
    assert one["id"] == "osm-w2"  # the record with more details
    assert one["phone"] == "0911"  # filled from the other


def test_different_churches_stay_apart():
    michael = _record("osm-n1", 9.0, 38.7, "St. Michael", "st-michael")
    mary = _record("osm-n2", 9.0005, 38.7, "St. Mary", "st-mary")  # 55 m away
    far = _record("osm-n3", 9.01, 38.7, "St. Michael", "st-michael")  # 1.1 km away
    assert [c["id"] for c in merge_duplicates([michael, mary, far])] == [
        "osm-n1",
        "osm-n2",
        "osm-n3",
    ]


def test_the_same_name_a_bit_further_away_is_the_same_church():
    a = _record("osm-n1", 9.0, 38.7, "Adadi Silase Orthodox Church", "selassie")
    b = _record("osm-n2", 9.003, 38.7, "Adadi Silase Orthodox Church", "selassie")  # 330 m
    assert [c["id"] for c in merge_duplicates([a, b])] == ["osm-n1"]


def test_an_unnamed_outline_joins_the_named_church_next_to_it():
    named = _record("osm-n1", 9.0, 38.7, "St. Mary", "st-mary")
    outline = _record("osm-w9", 9.0003, 38.7)
    assert [c["id"] for c in merge_duplicates([named, outline])] == ["osm-n1"]


def test_a_church_with_no_address_gets_the_nearest_place_as_its_area():
    kotebe = place_from_osm(9.0, 38.8, {"place": "suburb", "name": "ኮተቤ Kotebe"})
    town = place_from_osm(9.0, 38.75, {"place": "town", "name": "Far Town"})
    assert place_from_osm(9.0, 38.8, {"place": "country", "name": "ኢትዮጵያ"}) is None
    assert place_from_osm(9.0, 38.8, {"place": "village"}) is None  # no name
    assert place_from_osm(9.0, 38.8, {"place": "village", "name": "Rufa'El (1)"})["name_en"] == "Rufa'El"

    unnamed = _record("osm-n1", 9.001, 38.8, area_am=None, area_en=None)  # 110 m from Kotebe
    addressed = _record("osm-n2", 9.001, 38.8, area_am="ቦሌ", area_en=None)
    alone = _record("osm-n3", 9.5, 38.8, area_am=None, area_en=None)  # 55 km from anything
    assert add_nearest_places([unnamed, addressed, alone], [kotebe, town]) == 1
    assert (unnamed["area_am"], unnamed["area_en"]) == ("ኮተቤ", "Kotebe")  # nearer than the town
    assert addressed["area_am"] == "ቦሌ"  # its own address stays
    assert alone["area_am"] is None and alone["area_en"] is None


def test_places_that_are_not_areas_are_not_used():
    # a stream, a hill or one building: old imported points, not where people live
    assert place_from_osm(9.0, 38.8, {"place": "locality", "name": "T'Afo Shet'"}) is None
    for name in (
        "Lideta Gebri'El Bete Kristiyan",
        "መካነ ሰላም ቤተ ክርስቲያን",
        "ቦሌ ለሚ ኢንዳስትሪያል ፓርክ Bole Lemi Industrial Park",
        "Adigrat Polis T'Abiya",
        "EECMY Residential Area",
        "ኩርቱሜ ምንጭ Kurtume Stream",
        "ግሂሊፍፋለግን ምንጭ Ghiliffalegn Stream",
        "ገፈርሳ ሸት Gefersa Shet'",
        "Harbu Shet'",
        "Awash River",
        "Kebena Wenz",
    ):
        assert place_from_osm(9.0, 38.8, {"place": "suburb", "name": name}) is None, name
    # a mapper's note around the name is not part of it
    assert place_from_osm(9.0, 38.8, {"place": "suburb", "name": "/ Zenzelma"})["name_en"] == "Zenzelma"
    kuter = place_from_osm(9.0, 38.8, {"place": "suburb", "name": "Soste Kuter Mazoria (Total)"})
    assert kuter["name_en"] == "Soste Kuter Mazoria"
    assert place_from_osm(9.0, 38.8, {"place": "suburb", "name": "Polisi"})["name_en"] == "Polisi"
    # a town named after water is still a town
    assert place_from_osm(9.0, 38.8, {"place": "town", "name": "Arba Minch"})["name_en"] == "Arba Minch"
    assert place_from_osm(9.0, 38.8, {"place": "suburb", "name": "Kebena"})["name_en"] == "Kebena"


def test_which_country_a_point_is_in():
    square = {"type": "Polygon", "coordinates": [[[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]]}
    two = {
        "type": "MultiPolygon",
        "coordinates": [[[[20, 20], [30, 20], [30, 30], [20, 20]]], [[[40, 0], [41, 0], [41, 1]]]],
    }
    countries = countries_from_geojson(
        {
            "features": [
                {"properties": {"ISO_A2": "AA"}, "geometry": square},
                {"properties": {"ISO_A2": "-99", "ISO_A2_EH": "BB"}, "geometry": two},
                {"properties": {"ISO_A2": "-99", "ISO_A2_EH": "-99"}, "geometry": square},
            ]
        }
    )
    assert [c[0] for c in countries] == ["AA", "BB"]  # no code: left out
    assert country_at(5, 5, countries) == "AA"  # (lat, lon); the file has (lon, lat)
    assert country_at(21, 29, countries) == "BB"  # inside the triangle
    assert country_at(29, 21, countries) is None  # in its box, outside the triangle
    assert country_at(-0.1, 5, countries) == "AA"  # just off the coast: the nearest
    assert country_at(-5, 5, countries) is None  # far out at sea
