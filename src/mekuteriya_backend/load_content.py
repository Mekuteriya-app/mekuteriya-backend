"""Loads saints, the Synaxarium and churches into the database.

    uv run python -m mekuteriya_backend.load_content saints data/monthly_saints.json
    uv run python -m mekuteriya_backend.load_content feasts data/feasts.json
    uv run python -m mekuteriya_backend.load_content synaxarium-en /path/to/synaxarium.pdf
    uv run python -m mekuteriya_backend.load_content stories data/saint_stories.json
    uv run python -m mekuteriya_backend.load_content review-am /path/to/ocr-amharic data/synaxarium_am
    uv run python -m mekuteriya_backend.load_content synaxarium-am data/synaxarium_am
    uv run python -m mekuteriya_backend.load_content churches data/churches.json data/church_overrides.json
    uv run python -m mekuteriya_backend.load_content churches-added data/churches_added.json

Every load is an "upsert" (update or insert): running it again updates the rows
instead of making copies. English and Amharic never overwrite each other.
On a new database, run them in the order above (review-am only makes the review
files): the stories mark entries of the English day lists, and the Amharic load
puts those marks back on the rows it changes.
"""

import argparse
import json
import re
from pathlib import Path

from sqlalchemy import and_, delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from mekuteriya_backend.calendar_changes import put_back
from mekuteriya_backend.church_changes import with_admin_changes
from mekuteriya_backend.database import SessionLocal
from mekuteriya_backend.models import (
    Church,
    Commemoration,
    Feast,
    Saint,
    SaintStory,
    SynaxariumDay,
)
from mekuteriya_backend.synaxarium_am import (
    AmDay,
    checked_days,
    month_text,
    read_review_file,
    review_file_name,
    review_text,
    reviewed_blocks,
    split_days,
)
from mekuteriya_backend.synaxarium_en import Day, parse_synaxarium, pdf_to_text, unused_short_names

SAINT_FIELDS = (
    "monthly_day", "also_monthly_day", "name_am", "name_en", "title_am", "title_en", "about_am", "about_en", "major",
    # none for now: the app shows its cross placeholder
    "image_url",
)
# "the festival of Raguel", "is celebrated a festival in honor of Mary"; not
# "a festival is held in Rome in honor of Stephen" (a feast elsewhere, mentioned in passing)
_FESTIVAL = re.compile(r"\b(?:the festival|festival of|celebrat\w* a festival)\b", re.IGNORECASE)


def load_saints(db: Session, saints: list[dict]) -> int:
    """Adds or updates each saint. A monthly day can move to another saint (day 9
    went from St. Thomas to Abune Estinfase Kristos): the days are cleared first,
    in the same transaction, so two saints never hold one day."""
    db.execute(update(Saint).where(Saint.id.in_([s["id"] for s in saints])).values(monthly_day=None))
    for saint in saints:
        values = {"id": saint["id"], **{f: saint.get(f) for f in SAINT_FIELDS}}
        statement = insert(Saint).values(**values)
        db.execute(
            statement.on_conflict_do_update(
                index_elements=[Saint.id],
                set_={f: statement.excluded[f] for f in SAINT_FIELDS},
            )
        )
    put_back(db)  # the admin's changes win over the file
    db.commit()
    return len(saints)


FEAST_FIELDS = ("name_am", "name_en", "month", "day", "annual", "major", "saint_id", "position")


def load_feasts(db: Session, feasts: list[dict]) -> int:
    """The file is the whole list: a feast removed from the file is removed here too."""
    for feast in feasts:
        values = {"id": feast["id"], **{f: feast.get(f) for f in FEAST_FIELDS}}
        values["annual"] = bool(values["annual"])
        values["major"] = bool(values["major"])
        statement = insert(Feast).values(**values)
        db.execute(
            statement.on_conflict_do_update(
                index_elements=[Feast.id],
                set_={f: statement.excluded[f] for f in FEAST_FIELDS},
            )
        )
    # The admin's own feasts (added-...) are not in the file: they stay.
    db.execute(delete(Feast).where(Feast.id.not_in([f["id"] for f in feasts]),
                                   Feast.id.not_like("added-%")))
    put_back(db)  # the admin's changes win over the file
    db.commit()
    return len(feasts)


CHURCH_FIELDS = (
    "source_ref",
    "name_am",
    "name_en",
    "area_am",
    "area_en",
    "city",
    "country",
    "latitude",
    "longitude",
    "dedicated_to",
    "image_url",
    "phone",
    "website",
)


# Churches saved per statement: 500 x 15 columns stays far below PostgreSQL's
# limit of 65,535 values in one statement.
CHURCHES_AT_ONCE = 500


def load_churches(db: Session, churches: list[dict], overrides: dict[str, dict]) -> list[str]:
    """The OpenStreetMap churches (data/churches.json "churches"), with the hand fixes
    in data/church_overrides.json on top: {"osm-w123": {"dedicated_to": "st-michael"}},
    or {"hidden": true} to leave a church out. The file is the whole OSM list: a church
    no longer in it is removed. Returns the override ids that match no church."""
    saint_ids = set(db.scalars(select(Saint.id)))
    for church_id, fix in overrides.items():
        if unknown := set(fix) - set(CHURCH_FIELDS) - {"hidden"}:
            raise ValueError(f"{church_id}: unknown fields {sorted(unknown)}")
        if fix.get("dedicated_to") not in saint_ids | {None}:
            raise ValueError(f"{church_id}: no saint {fix['dedicated_to']!r}")
    rows = []
    for church in churches:
        values = {f: church.get(f) for f in CHURCH_FIELDS} | overrides.get(church["id"], {})
        if values.pop("hidden", False):
            continue
        if values["dedicated_to"] not in saint_ids | {None}:
            raise ValueError(f"{church['id']}: no saint {values['dedicated_to']!r} (load saints first)")
        rows.append({"id": church["id"], "source": "osm", **values})
    rows = with_admin_changes(db, rows)  # the admin's fixes win over the file
    # In groups, not one by one: to a database far away (Render's is in the USA)
    # each statement waits for its answer, so 5,000 churches took many minutes.
    for start in range(0, len(rows), CHURCHES_AT_ONCE):
        statement = insert(Church).values(rows[start : start + CHURCHES_AT_ONCE])
        db.execute(
            statement.on_conflict_do_update(
                index_elements=[Church.id],
                set_={f: statement.excluded[f] for f in (*CHURCH_FIELDS, "hidden")},
            )
        )
    kept = [row["id"] for row in rows]
    db.execute(delete(Church).where(Church.source == "osm", Church.id.not_in(kept)))
    db.commit()
    return sorted(set(overrides) - {c["id"] for c in churches})


def load_added_churches(db: Session, churches: list[dict], prune: bool = False) -> int:
    """The churches users suggested and an admin checked (data/churches_added.json,
    written by `python -m mekuteriya_backend.suggestions approve`). Kept apart from
    the OpenStreetMap list, so a new OSM file never removes them. An older copy
    of the file never removes a church approved since: only with [prune] are
    churches missing from the file removed. Returns how many were loaded."""
    saint_ids = set(db.scalars(select(Saint.id)))
    for church in churches:
        if not str(church["id"]).startswith("added-"):
            raise ValueError(f"{church['id']}: added churches' ids start with 'added-'")
        if church.get("dedicated_to") not in saint_ids | {None}:
            raise ValueError(f"{church['id']}: no saint {church['dedicated_to']!r}")
        row = {"id": church["id"], "source": "added"} | {f: church.get(f) for f in CHURCH_FIELDS}
        statement = insert(Church).values(with_admin_changes(db, [row]))
        db.execute(
            statement.on_conflict_do_update(
                index_elements=[Church.id],
                set_={f: statement.excluded[f] for f in (*CHURCH_FIELDS, "hidden")},
            )
        )
    if prune:
        kept = [c["id"] for c in churches]
        db.execute(delete(Church).where(Church.source == "added", Church.id.not_in(kept)))
    db.commit()
    return len(churches)


STORY_FIELDS = ("position", "source", "about_am", "about_en")


def load_stories(db: Session, stories: list[dict]) -> int:
    """The saints' day stories (data/saint_stories.json). The file is the whole list.
    Each story's entry in the day's list gets the saint's id: that entry gets the candle."""
    db.execute(delete(SaintStory))
    for story in stories:
        db.add(SaintStory(saint_id=story["saint_id"], month=story["month"], day=story["day"],
                          **{f: story.get(f) for f in STORY_FIELDS}))
    db.execute(update(Commemoration).values(saint_id=None))
    for story in stories:
        if story.get("position") is not None:
            db.execute(
                update(Commemoration)
                .where(Commemoration.month == story["month"], Commemoration.day == story["day"],
                       Commemoration.position == story["position"])
                .values(saint_id=story["saint_id"])
            )
    db.flush()
    put_back(db)  # the admin's changes win over the file
    db.commit()
    return len(stories)


def load_english_synaxarium(db: Session, days: list[Day]) -> int:
    count = 0
    for day in days:
        db.execute(
            insert(SynaxariumDay)
            .values(month=day.month, day=day.day)
            .on_conflict_do_nothing()
        )
        for entry in day.entries:
            statement = insert(Commemoration).values(
                month=day.month,
                day=day.day,
                position=entry.position,
                name_en=entry.name,
                text_en=entry.text or None,  # None: the index names it, the book has no text
                major=bool(_FESTIVAL.search(entry.name) or _FESTIVAL.search(entry.headline)),
            )
            db.execute(
                statement.on_conflict_do_update(
                    constraint="commemorations_month_day_position_key",
                    set_={
                        "name_en": statement.excluded.name_en,
                        "text_en": statement.excluded.text_en,
                        "major": statement.excluded.major,
                    },
                )
            )
            count += 1
        # entries a newer reading of the book no longer has. Rows with any Amharic
        # (a name or a text) belong to the Amharic loader too, so they always stay.
        db.execute(
            delete(Commemoration).where(
                Commemoration.month == day.month,
                Commemoration.day == day.day,
                Commemoration.position > len(day.entries),
                Commemoration.name_am.is_(None),
                Commemoration.text_am.is_(None),
            )
        )
    db.commit()
    return count


def load_amharic_synaxarium(db: Session, days: list[AmDay]) -> int:
    """Loads the reviewed days. A day's Amharic is replaced as a whole, so moving
    an entry to another position (another English match) leaves nothing behind."""
    count = 0
    for day in days:
        if not day.reviewed:
            continue
        this_day = and_(Commemoration.month == day.month, Commemoration.day == day.day)
        db.execute(update(Commemoration).where(this_day).values(name_am=None, text_am=None))
        db.execute(
            insert(SynaxariumDay)
            .values(month=day.month, day=day.day)
            .on_conflict_do_nothing()
        )
        for entry in day.entries:
            statement = insert(Commemoration).values(
                month=day.month,
                day=day.day,
                position=entry.position,
                name_am=entry.name,
                text_am=entry.text or None,  # most entries have only a name for now
            )
            db.execute(
                statement.on_conflict_do_update(
                    constraint="commemorations_month_day_position_key",
                    set_={
                        "name_am": statement.excluded.name_am,
                        "text_am": statement.excluded.text_am,
                    },
                )
            )
            count += 1
        # rows left with nothing in them (an entry that was moved to another position)
        db.execute(
            delete(Commemoration).where(
                this_day,
                Commemoration.name_am.is_(None),
                Commemoration.text_am.is_(None),
                Commemoration.name_en.is_(None),
                Commemoration.text_en.is_(None),
            )
        )
        # a story can point at an Amharic-only entry (position 1000 and up), which exists
        # only now: give it its candle here too
        for story in db.scalars(
            select(SaintStory).where(SaintStory.month == day.month, SaintStory.day == day.day,
                                     SaintStory.position.is_not(None))
        ):
            db.execute(
                update(Commemoration)
                .where(this_day, Commemoration.position == story.position)
                .values(saint_id=story.saint_id)
            )
    db.commit()
    return count


def english_names(db: Session) -> dict[tuple[int, int], list[str]]:
    """{(month, day): [English names in book order]}: hints for the reviewers."""
    names: dict[tuple[int, int], list[str]] = {}
    rows = db.execute(
        select(Commemoration.month, Commemoration.day, Commemoration.name_en)
        .where(Commemoration.name_en.is_not(None))
        .order_by(Commemoration.month, Commemoration.day, Commemoration.position)
    )
    for month, day, name in rows:
        names.setdefault((month, day), []).append(name or "?")
    return names


def load_names(path: Path) -> dict[tuple[int, int], list[str]]:
    """Short names chosen for some days: {"1-1": ["...", ...]} -> {(1, 1): [...]}."""
    if not path.exists():
        return {}
    names = {}
    for key, value in json.loads(path.read_text(encoding="utf-8")).items():
        month, day = key.split("-")
        names[(int(month), int(day))] = value
    return names


def make_review_files(db: Session, ocr_root: Path, out_dir: Path) -> list[Path]:
    """One review file per month from the OCR output ("ocr_root/01", "ocr_root/02" ...).
    Rebuilding keeps every day already marked "reviewed: yes" exactly as it is, and
    saves the old file as .bak first."""
    out_dir.mkdir(parents=True, exist_ok=True)
    english = english_names(db)
    names = load_names(out_dir / "names.json")
    written = []
    for month in range(1, 14):
        folder = ocr_root / f"{month:02d}"
        target = out_dir / review_file_name(month)
        if not folder.is_dir():
            continue
        keep = {}
        if target.exists():
            keep = reviewed_blocks(target)
            target.with_suffix(".txt.bak").write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
        text, raw_spans = month_text(folder)
        days = split_days(month, text)
        checked = checked_days(text, days, raw_spans)
        target.write_text(review_text(month, days, english, checked, names, keep), encoding="utf-8")
        written.append(target)
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Load saints and the Synaxarium.")
    parser.add_argument(
        "what",
        choices=[
            "saints",
            "feasts",
            "stories",
            "synaxarium-en",
            "review-am",
            "synaxarium-am",
            "churches",
            "churches-added",
        ],
    )
    parser.add_argument("path", type=Path)
    parser.add_argument(
        "out",
        type=Path,
        nargs="?",
        help="review-am: where to write the files; churches: the overrides file",
    )
    parser.add_argument(
        "--prune",
        action="store_true",
        help="churches-added: also remove added churches that are not in the file",
    )
    args = parser.parse_args()

    with SessionLocal() as db:
        if args.what == "saints":
            saints = json.loads(args.path.read_text(encoding="utf-8"))
            print(f"Loaded {load_saints(db, saints)} saints.")
        elif args.what == "feasts":
            feasts = json.loads(args.path.read_text(encoding="utf-8"))
            print(f"Loaded {load_feasts(db, feasts)} feasts.")
        elif args.what == "stories":
            stories = json.loads(args.path.read_text(encoding="utf-8"))
            print(f"Loaded {load_stories(db, stories)} saint stories.")
        elif args.what == "churches":
            churches = json.loads(args.path.read_text(encoding="utf-8"))["churches"]
            overrides = json.loads(args.out.read_text(encoding="utf-8")) if args.out else {}
            unused = load_churches(db, churches, overrides)
            hidden = sum(1 for c in churches if overrides.get(c["id"], {}).get("hidden"))
            print(f"Loaded {len(churches) - hidden} churches ({len(overrides)} hand fixes).")
            if unused:
                print(f"Warning: overrides for churches not in the file (remove them): {unused}")
        elif args.what == "churches-added":
            added = json.loads(args.path.read_text(encoding="utf-8"))["churches"]
            count = load_added_churches(db, added, prune=args.prune)
            print(f"Loaded {count} churches added by users.")
        elif args.what == "review-am":
            if args.out is None:
                parser.error("review-am needs the folder to write the review files to")
            for path in make_review_files(db, args.path, args.out):
                print(f"Wrote {path}")
        elif args.what == "synaxarium-am":
            days = [d for f in sorted(args.path.glob("*.txt")) for d in read_review_file(f)]
            reviewed = [d for d in days if d.reviewed]
            count = load_amharic_synaxarium(db, days)
            print(f"Loaded {len(reviewed)} reviewed days ({count} entries) of {len(days)} days.")
        else:
            days = parse_synaxarium(
                pdf_to_text(args.path), pdf_to_text(args.path, layout=True)
            )
            count = load_english_synaxarium(db, days)
            print(f"Loaded {len(days)} days and {count} English entries.")
            if unused := unused_short_names(days):
                print(f"Warning: SHORT_NAMES entries no longer used (remove them): {unused}")


if __name__ == "__main__":
    main()
