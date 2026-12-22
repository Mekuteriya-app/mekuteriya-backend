import pytest
from test_admin_churches import churches, signed_in  # noqa: F401
from test_admin_pages import admin_account, browser  # noqa: F401

from mekuteriya_backend.transliterate import to_amharic, to_english


@pytest.mark.parametrize(("amharic", "english"), [
    ("ቅዱስ ሚካኤል ቤተ ክርስቲያን", "St. Michael Church"),
    ("ቦሌ መድኃኔ ዓለም ቤተ ክርስቲያን", "Bole Medhane Alem Church"),
    ("ቅድስት ማርያም", "St. Mary"),
    ("እንጦጦ ማርያም", "Entoto Maryam"),  # on its own, the saint keeps the Ethiopian name
    ("የካ ሚካኤል", "Yeka Mikael"),
    ("ቀበና ኪዳነ ምሕረት", "Kebena Kidane Mihret"),
    ("ኮልፌ ቀራንዮ", "Kolfe Keranyo"),
    ("አዲሱ ገበያ", "Adisu Gebeya"),
    ("ላሊበላ", "Lalibela"),
])
def test_amharic_to_english(amharic, english):
    assert to_english(amharic) == english


@pytest.mark.parametrize(("english", "amharic"), [
    ("St. Michael Church", "ቅዱስ ሚካኤል ቤተ ክርስቲያን"),
    ("St. Mary Church", "ቅድስት ማርያም ቤተ ክርስቲያን"),  # a woman saint: ቅድስት
    ("Bole Medhane Alem", "ቦሌ መድኃኔ ዓለም"),
    ("Kidus Giorgis", "ቅዱስ ጊዮርጊስ"),
    ("Abune Tekle Haymanot", "አቡነ ተክለ ሃይማኖት"),
    ("Piassa", "ፒያሳ"),
    ("Yeka", "የካ"),
    ("Lalibela", "ላሊበላ"),
    ("Gulele", "ጉለሌ"),
    ("Addis", "አዲስ"),
])
def test_english_to_amharic(english, amharic):
    assert to_amharic(english) == amharic


def test_the_church_form_has_the_buttons_and_the_server_answers(signed_in):  # noqa: F811
    page = signed_in.get("/admin/churches/osm-n1")
    assert 'data-convert-box="name"' in page.text and 'data-convert-box="area"' in page.text
    assert page.text.count('data-convert="en"') == 2
    assert "connect-src 'self'" in page.headers["content-security-policy"]
    answer = signed_in.get("/admin/churches/transliterate", params={"text": "ቅዱስ ሚካኤል", "to": "en"})
    assert answer.json() == {"text": "St. Michael"}
    assert signed_in.get("/admin/churches/transliterate", params={"text": "x", "to": "fr"}).status_code == 422


def test_only_an_admin_gets_suggestions(browser):  # noqa: F811
    answer = browser.get("/admin/churches/transliterate", params={"text": "ቦሌ", "to": "en"})
    assert answer.headers["location"] == "/admin/sign-in"


def test_a_woman_saint_written_kidist_gets_kidist_in_amharic():
    assert to_amharic("Kidist Arsema") == "ቅድስት አርሴማ"
    assert to_amharic("Kidus Mikael") == "ቅዱስ ሚካኤል"
