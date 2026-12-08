"""Loads saints and the Synaxarium into the database.

    uv run python -m mekuteriya_backend.load_content saints data/monthly_saints.json
    uv run python -m mekuteriya_backend.load_content synaxarium-en /path/to/synaxarium.pdf

Every command is an "upsert" (update or insert): running it again updates the
rows instead of making copies. Loading English never touches the Amharic columns.
"""

import argparse
import json
import re
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from mekuteriya_backend.database import SessionLocal
from mekuteriya_backend.models import Commemoration, Saint, SynaxariumDay
from mekuteriya_backend.synaxarium_en import Day, parse_synaxarium, pdf_to_text

SAINT_FIELDS = ("monthly_day", "name_am", "name_en", "title_am", "title_en", "major")
_FESTIVAL = re.compile(r"\bfestival\b", re.IGNORECASE)


def load_saints(db: Session, saints: list[dict]) -> int:
    for saint in saints:
        values = {"id": saint["id"], **{f: saint.get(f) for f in SAINT_FIELDS}}
        statement = insert(Saint).values(**values)
        db.execute(
            statement.on_conflict_do_update(
                index_elements=[Saint.id],
                set_={f: statement.excluded[f] for f in SAINT_FIELDS},
            )
        )
    db.commit()
    return len(saints)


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
                text_en=entry.text,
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
        # entries a newer reading of the book no longer has (and with no Amharic yet)
        db.execute(
            delete(Commemoration).where(
                Commemoration.month == day.month,
                Commemoration.day == day.day,
                Commemoration.position > len(day.entries),
                Commemoration.text_am.is_(None),
            )
        )
    db.commit()
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Load saints and the Synaxarium.")
    parser.add_argument("what", choices=["saints", "synaxarium-en"])
    parser.add_argument("path", type=Path)
    args = parser.parse_args()

    with SessionLocal() as db:
        if args.what == "saints":
            saints = json.loads(args.path.read_text(encoding="utf-8"))
            print(f"Loaded {load_saints(db, saints)} saints.")
        else:
            days = parse_synaxarium(
                pdf_to_text(args.path), pdf_to_text(args.path, layout=True)
            )
            count = load_english_synaxarium(db, days)
            print(f"Loaded {len(days)} days and {count} English entries.")


if __name__ == "__main__":
    main()
