import re
from pathlib import Path

import pytest
from sqlalchemy import delete, select

from mekuteriya_backend.load_content import load_amharic_synaxarium, load_english_synaxarium
from mekuteriya_backend.models import Commemoration, Saint, SaintStory, SynaxariumDay
from mekuteriya_backend.synaxarium_am import (
    clean_lines,
    modern_spacing,
    read_review_file,
    review_text,
    split_days,
    split_entries,
)
from mekuteriya_backend.synaxarium_en import Day, Entry

# What the OCR gives for the Amharic column: page headers, broken lines,
# separators misread as ፤ or ፣, and smudges.
OCR = """ስንክሳር ዘወርኀ ጥር
፩ ፡ አንድ ፡ አምላክ ፡ በሆነ ፡ በአብ ፡ በወልድ ፡
በመንፈስ ፡ ቅዱስ ፡ ስም ፡ ጥር ፡ ሃያ ፡ ሦስት ፡ በዚች ፡ ቀን ፡ የከበረ ፡ እስጢ
ፋኖስ፤አረፈ።
| 12 ||
በዚችም ፣ ዕለት ፡ ቅዱስ ፡ ለውንድዮስ ፡ በሰማዕትነት ፡ ሞተ ፡ ጸሎቱና ፡ በረከቱ ፡ ከእኛ ፡ ጋራ ፡ ይኑር ፡ ለዘላለሙ ፡ አሜን።
እርሱም ፡ በአብ ፡ በወልድ ፡ በመንፈስ ፡ ቅዱስ ፡ ስም ፡ እያለ ፡ አጠመቃቸው ፡ ሁሉም ፡ አመኑ ፡ ደስ ፡ አላቸው።
አንድ ፡ አምላክ ፡ በሚሆን ፡ በአብ ፡ በወልድ ፡ በመንፈስ ፡ ቅዱስ ፡ ስም ፡ ጥር ፡ ሃያ ፡ አራት ፡ በዚች ፡ ቀን ፡ አባ ፡ መቃርስ ፡ አረፈ።
"""


def test_clean_lines_joins_words_and_drops_headers_and_noise():
    text = clean_lines(OCR)
    assert "ስንክሳር" not in text and "12" not in text
    assert "እስጢፋኖስ ፡ አረፈ።" in text  # broken word joined, ፤ read back as ፡
    assert "በዚችም ፡ ዕለት" in text


def test_days_are_split_at_the_opening_and_numbered_from_the_book():
    days = split_days(5, clean_lines(OCR))
    assert [(day, sure) for day, _, sure in days] == [(23, True), (24, True)]
    first, second = days[0][1], days[1][1]
    assert first.startswith("አንድ ፡ አምላክ")
    assert "እያለ ፡ አጠመቃቸው" in first  # the blessing inside a story is not a new day
    assert second.startswith("አንድ ፡ አምላክ ፡ በሚሆን")


def test_entries_are_split_at_bezich_elet():
    day_text = split_days(5, clean_lines(OCR))[0][1]
    entries = split_entries(day_text)
    assert len(entries) == 2
    assert entries[1].startswith("በዚችም ፡ ዕለት ፡ ቅዱስ ፡ ለውንድዮስ")


def test_review_file_round_trip(tmp_path: Path):
    days = split_days(5, clean_lines(OCR))
    english = {(5, 23): ["Stephen", "Leontius"]}
    path = tmp_path / "05-tir.txt"
    path.write_text(review_text(5, days, english), encoding="utf-8")
    text = path.read_text(encoding="utf-8")
    # names only, with spaces instead of "፡"
    assert "--- 1 | name: በዚች ቀን የከበረ እስጢፋኖስ አረፈ | en: Stephen" in text
    assert "--- 2 | name: በዚችም ዕለት ቅዱስ ለውንድዮስ" in text and "| en: Leontius" in text
    assert "፡" not in text.split("### ", 1)[1]  # (the help at the top mentions it)

    # a reviewer shortens a name and approves the first day
    text = text.replace("### ጥር 23 | reviewed: no", "### ጥር 23 | reviewed: yes")
    text = re.sub(r"--- 2 \| name: .*? \| en:", "--- 2 | name: ቅዱስ ለውንድዮስ | en:", text)
    path.write_text(text, encoding="utf-8")

    first, second = read_review_file(path)
    assert (first.month, first.day, first.reviewed) == (5, 23, True)
    assert second.reviewed is False
    assert [e.position for e in first.entries] == [1, 2]
    assert first.entries[1].name == "ቅዱስ ለውንድዮስ"
    assert first.entries[1].text == ""  # no full text: the app shows names for now


def test_modern_spacing():
    assert modern_spacing("ቅዱስ ፡ ሚካኤል ፡\nከበረ ፡ ።") == "ቅዱስ ሚካኤል ከበረ ።"


@pytest.fixture
def tir_23(db):
    db.execute(delete(Commemoration))
    db.execute(delete(SynaxariumDay))
    db.commit()
    english = Day(5, 23, [Entry(1, "Stephen.", "Stephen text."), Entry(2, "Leontius.", "Leontius text.")])
    load_english_synaxarium(db, [english])
    return db


def _rows(db):
    return db.scalars(select(Commemoration).order_by(Commemoration.position)).all()


def test_only_reviewed_days_are_loaded_and_english_is_kept(tir_23, tmp_path: Path):
    db = tir_23
    path = tmp_path / "05-tir.txt"
    path.write_text(
        "### ጥር 23 | reviewed: yes\n--- 1 | name: ቅዱስ ፡ እስጢፋኖስ | en: Stephen\nየእስጢፋኖስ ፡ ታሪክ።\n"
        "--- new | name: ሌላ ቅዱስ\n"
        "### ጥር 24 | reviewed: no\n--- 1 | name: መቃርስ\nያልተረጋገጠ።\n",
        encoding="utf-8",
    )
    assert load_amharic_synaxarium(db, read_review_file(path)) == 2

    rows = _rows(db)
    assert [(r.position, r.name_am, r.name_en) for r in rows] == [
        (1, "ቅዱስ እስጢፋኖስ", "Stephen."),
        (2, None, "Leontius."),
        (1000, "ሌላ ቅዱስ", None),  # in the Amharic book only
    ]
    assert rows[0].text_en == "Stephen text."  # English untouched
    assert rows[0].text_am == "የእስጢፋኖስ ታሪክ።"  # a text is optional; "፡" became a space
    assert rows[2].text_am is None  # a name-only entry is kept
    assert db.get(SynaxariumDay, (5, 24)) is None  # not reviewed: not loaded


def test_moving_an_entry_leaves_nothing_behind(tir_23, tmp_path: Path):
    db = tir_23
    path = tmp_path / "05-tir.txt"
    path.write_text("### ጥር 23 | reviewed: yes\n--- 1 | name: ለውንድዮስ\nታሪክ።\n", encoding="utf-8")
    load_amharic_synaxarium(db, read_review_file(path))
    # the reviewer sees it is really Leontius, the English entry 2
    path.write_text("### ጥር 23 | reviewed: yes\n--- 2 | name: ለውንድዮስ\nታሪክ።\n", encoding="utf-8")
    load_amharic_synaxarium(db, read_review_file(path))

    assert [(r.position, r.name_am) for r in _rows(db)] == [(1, None), (2, "ለውንድዮስ")]


def test_an_english_name_without_text_is_kept(db, tmp_path: Path):
    # the English index names some entries the book has no text for (e.g. ሚያዝያ 28 #3)
    db.execute(delete(Commemoration))
    db.execute(delete(SynaxariumDay))
    db.commit()
    english = Day(5, 23, [Entry(1, "Stephen.", "Stephen text."), Entry(2, "Leontius.", "")])
    load_english_synaxarium(db, [english])
    path = tmp_path / "05-tir.txt"
    path.write_text("### ጥር 23 | reviewed: yes\n--- 1 | name: እስጢፋኖስ\n", encoding="utf-8")
    load_amharic_synaxarium(db, read_review_file(path))

    assert [(r.position, r.name_am, r.name_en) for r in _rows(db)] == [
        (1, "እስጢፋኖስ", "Stephen."), (2, None, "Leontius.")]


def test_a_story_on_an_amharic_only_entry_gets_its_candle(tir_23, tmp_path: Path):
    db = tir_23
    # the stories are loaded before the Amharic names, when row 1000 does not exist yet
    db.add(Saint(id="test-saint"))
    db.add(SaintStory(saint_id="test-saint", month=5, day=23, position=1000))
    db.commit()
    path = tmp_path / "05-tir.txt"
    path.write_text("### ጥር 23 | reviewed: yes\n--- 1 | name: እስጢፋኖስ\n--- new | name: ሌላ ቅዱስ\n",
                    encoding="utf-8")
    load_amharic_synaxarium(db, read_review_file(path))

    assert [(r.position, r.saint_id) for r in _rows(db)] == [
        (1, None), (2, None), (1000, "test-saint")]


def test_rebuilding_keeps_reviewed_days_and_uses_short_names(tmp_path: Path):
    from mekuteriya_backend.synaxarium_am import reviewed_blocks

    days = split_days(5, clean_lines(OCR))
    names = {(5, 24): ["አባ መቃርስ"]}
    path = tmp_path / "05-tir.txt"
    path.write_text(review_text(5, days, {}, names=names), encoding="utf-8")
    assert "--- 1 | name: አባ መቃርስ |" in path.read_text(encoding="utf-8")

    # day 23 is approved with a fix; rebuilding must not undo it
    text = path.read_text(encoding="utf-8").replace("### ጥር 23 | reviewed: no", "### ጥር 23 | reviewed: yes")
    path.write_text(text.replace("እስጢፋኖስ አረፈ", "ቅዱስ እስጢፋኖስ"), encoding="utf-8")
    rebuilt = review_text(5, days, {}, keep=reviewed_blocks(path))

    assert "የከበረ ቅዱስ እስጢፋኖስ |" in rebuilt
    assert rebuilt.count("### ጥር 23") == 1 and "### ጥር 24 | reviewed: no" in rebuilt


def test_day_one_is_not_read_as_eleven():
    text = (
        "አንድ ፡ አምላክ ፡ በሚሆን ፡ በአብ ፡ በወልድ ፡ በመንፈስ ፡ ቅዱስ ፡ ስም ፡ የተባረከ ፡ የጥቅምት ፡ ወር ፡ "
        "የቀኑ ፡ ሰዓት ዐሥራ ፡ አንድ ፡ ነው ። በዚችም ፡ ቀን ፡ ቅዱስ ፡ አረፈ። ደስ ፡ አላቸው ፡ ብዙ ፡ ሰዎችም ፡ "
        "አመኑ ፡ በእግዚአብሔርም ፡ ከበሩ ፡ ለዘላለሙ ፡ አሜን። አንድ ፡ አምላክ ፡ በሚሆን ፡ በአብ ፡ በወልድ ፡ "
        "በመንፈስ ፡ ቅዱስ ፡ ስም ፡ ጥቅምት ፡ ሁለት። በዚህች ፡ ቀን ፡ ሳዊሮስ ፡ መጣ።"
    )
    assert [(day, sure) for day, _, sure in split_days(2, text)] == [(1, True), (2, True)]
