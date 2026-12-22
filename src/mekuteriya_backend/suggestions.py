"""The admin's tool for the churches users suggest in the app ("Suggest a church").

    uv run python -m mekuteriya_backend.suggestions list          # waiting ones
    uv run python -m mekuteriya_backend.suggestions list --all    # every one
    uv run python -m mekuteriya_backend.suggestions approve 3f2a --lat 8.9726 --lng 38.8987 \\
        --name-am "ቅዱስ ሚካኤል ቤተ ክርስቲያን" --name-en "St Michael Church" --saint st-michael
    uv run python -m mekuteriya_backend.suggestions reject 3f2a

An id can be shortened to its first characters, as `list` shows it.

Before approving, check the church really is an Ethiopian (or Eritrean) Orthodox
Tewahedo church, and where it is: never guess. Approving writes the church into
data/churches_added.json (our own list, apart from the OpenStreetMap file) and
into the database at once, so it shows in the app straight away; commit the file
so a new server gets it too (load_content churches-added data/churches_added.json).
"""

import argparse
import json
import math
import re
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from mekuteriya_backend.churches_osm import km_between, position_problem
from mekuteriya_backend.database import SessionLocal
from mekuteriya_backend.load_content import load_added_churches
from mekuteriya_backend.models import Church, ChurchSuggestion, Saint

# From the project folder, wherever the command is run from.
ADDED_FILE = Path(__file__).resolve().parents[2] / "data" / "churches_added.json"
ETHIOPIC = re.compile(r"[ሀ-፿]")
CLOSE_KM = 0.3  # a church this near may be the same one, already on the map


LATIN = re.compile(r"[A-Za-z]")
EDGE_MARKS = " \t/|-–—,;:"  # left at the ends when "ቅዱስ ሚካኤል / St. Michael" is split


def by_script(text: str | None) -> tuple[str | None, str | None]:
    """(Amharic, English) for one text, word by word: "ቅዱስ ሚካኤል St. Michael"
    gives ("ቅዱስ ሚካኤል", "St. Michael"). A word with no letters (a number, a
    mark) goes with the word before it."""
    words: dict[str, list[str]] = {"am": [], "en": []}
    last = None
    waiting: list[str] = []  # words with no letters before the first that has some
    for word in (text or "").split():
        script = "am" if ETHIOPIC.search(word) else "en" if LATIN.search(word) else last
        if script is None:
            waiting.append(word)
            continue
        words[script] += waiting + [word]
        waiting, last = [], script
    if waiting:  # no letters at all: keep it as it was written
        words["en"] += waiting

    def joined(script: str) -> str | None:
        part = " ".join(words[script]).strip(EDGE_MARKS)
        if part.startswith("(") and part.endswith(")") and part.count("(") == 1:
            part = part[1:-1].strip()  # "St. Mary (ማርያም)"
        return part or None

    return joined("am"), joined("en")


def find(db: Session, short_id: str) -> ChurchSuggestion:
    found = db.scalars(select(ChurchSuggestion)).all()
    matches = [s for s in found if str(s.id).startswith(short_id.lower())]
    if len(matches) != 1:
        raise SystemExit(f"{len(matches)} suggestions start with {short_id!r}: give more characters.")
    return matches[0]


def churches_near(db: Session, lat: float, lng: float) -> list[tuple[float, Church]]:
    box = 0.005  # about 500 m north-south
    # A degree east-west is shorter away from the equator (half as long at 60° N).
    box_lng = min(box / max(math.cos(math.radians(lat)), 0.01), 180.0)
    around = db.scalars(
        select(Church).where(
            Church.latitude.between(lat - box, lat + box),
            Church.longitude.between(lng - box_lng, lng + box_lng),
        )
    ).all()
    here = {"latitude": lat, "longitude": lng}
    near = [(km_between(here, {"latitude": c.latitude, "longitude": c.longitude}), c) for c in around]
    return sorted((pair for pair in near if pair[0] <= CLOSE_KM), key=lambda pair: pair[0])


def list_suggestions(db: Session, everything: bool) -> None:
    query = select(ChurchSuggestion).order_by(ChurchSuggestion.created_at)
    if not everything:
        query = query.where(ChurchSuggestion.status == "pending")
    suggestions = db.scalars(query).all()
    if not suggestions:
        print("No suggestions waiting." if not everything else "No suggestions yet.")
        return
    for s in suggestions:
        print(f"{str(s.id)[:8]}  {s.created_at:%Y-%m-%d}  [{s.status}]")
        print(f"    {s.name} · {s.area}, {s.city}")
        if s.dedicated_to:
            print(f"    saint: {s.dedicated_to}")
        if s.note:
            print(f"    note: {s.note}")
        if s.latitude is None:
            print("    position: not given (find it before approving)")
        else:
            print(f"    position: {s.latitude:.6f}, {s.longitude:.6f}")
            for km, church in churches_near(db, s.latitude, s.longitude):
                name = church.name_am or church.name_en or "(no name)"
                print(f"    already on the map {km * 1000:.0f} m away: {church.id} {name}")
        print()


def approve(db: Session, args: argparse.Namespace) -> None:
    suggestion = find(db, args.id)
    if suggestion.status != "pending":
        raise SystemExit(f"This suggestion is already {suggestion.status}.")
    lat = args.lat if args.lat is not None else suggestion.latitude
    lng = args.lng if args.lng is not None else suggestion.longitude
    if lat is None or lng is None:
        raise SystemExit("No position: give --lat and --lng (check it on a map first).")
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise SystemExit("That position is not on Earth: check --lat and --lng.")
    if problem := position_problem(args.country.upper(), lat, lng):
        raise SystemExit(f"{problem} Check --lat and --lng.")
    if args.saint and db.get(Saint, args.saint) is None:
        raise SystemExit(f"No saint {args.saint!r}: use an id from the saints list, e.g. st-mary.")
    name_am, name_en = by_script(suggestion.name)
    area_am, area_en = by_script(suggestion.area)
    church = {
        # Made from the suggestion, not random: approving again (after a lost
        # connection left it "pending") replaces this church instead of
        # adding a second copy.
        "id": f"added-{suggestion.id.hex[:12]}",
        "name_am": args.name_am or name_am,
        "name_en": args.name_en or name_en,
        "area_am": args.area_am or area_am,
        "area_en": args.area_en or area_en,
        "city": args.city or suggestion.city,
        "country": args.country.upper(),
        "latitude": round(lat, 6),
        "longitude": round(lng, 6),
        "dedicated_to": args.saint,
    }
    if not (church["name_am"] or church["name_en"]):
        raise SystemExit("The church needs a name: give --name-am or --name-en.")

    added = [c for c in read_added() if c["id"] != church["id"]] + [church]
    write_added(added)
    load_added_churches(db, added)  # commits: on the map straight away
    # As the admin pages record it, so their reject takes this church off too.
    suggestion.status, suggestion.church_id = "approved", church["id"]
    suggestion.decided_at = datetime.now(UTC)
    db.commit()
    print(f"Approved: {church['id']} is on the map. Commit {ADDED_FILE} so it is kept.")


def reject(db: Session, short_id: str) -> None:
    suggestion = find(db, short_id)
    if suggestion.status != "pending":
        raise SystemExit(f"This suggestion is already {suggestion.status}.")
    suggestion.status, suggestion.decided_at = "rejected", datetime.now(UTC)
    db.commit()
    print("Rejected.")


def read_added() -> list[dict]:
    if not ADDED_FILE.exists():
        return []
    return json.loads(ADDED_FILE.read_text(encoding="utf-8"))["churches"]


def write_added(churches: list[dict]) -> None:
    lines = ",\n".join(json.dumps(c, ensure_ascii=False) for c in churches)
    ADDED_FILE.write_text(
        '{\n  "source": "Suggested by Mekuteriya users and checked by an admin",\n'
        f'  "churches": [\n{lines}\n]\n}}\n',
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list", help="the suggestions waiting for a check")
    listing.add_argument("--all", action="store_true", help="approved and rejected ones too")
    approving = commands.add_parser("approve", help="put a checked church on the map")
    approving.add_argument("id")
    approving.add_argument("--lat", type=float)
    approving.add_argument("--lng", type=float)
    approving.add_argument("--name-am")
    approving.add_argument("--name-en")
    approving.add_argument("--area-am")
    approving.add_argument("--area-en")
    approving.add_argument("--city")
    approving.add_argument("--country", default="ET")
    approving.add_argument("--saint", help="the saint's id, e.g. st-mary")
    rejecting = commands.add_parser("reject", help="not a church of ours, or not found")
    rejecting.add_argument("id")
    args = parser.parse_args()

    with SessionLocal() as db:
        if args.command == "list":
            list_suggestions(db, args.all)
        elif args.command == "approve":
            approve(db, args)
        else:
            reject(db, args.id)


if __name__ == "__main__":
    main()
