"""Makes data/churches.json from OpenStreetMap map files.

1. Download a country's map file (updated daily) from Geofabrik, outside the repo:

    mkdir -p ~/.cache/mekuteriya-osm
    curl -L -o ~/.cache/mekuteriya-osm/ethiopia-latest.osm.pbf \\
        https://download.geofabrik.de/africa/ethiopia-latest.osm.pbf

2. Our churches in the rest of the world: a full map of every country would be
   far too big (the USA alone is ~10 GB), so we ask OpenStreetMap's search service
   (Overpass) only for places named or tagged Ethiopian/Eritrean Orthodox, and use
   the public-domain Natural Earth borders to know each one's country:

    curl -s --data-urlencode data@scripts/abroad_churches.overpassql \\
        https://overpass-api.de/api/interpreter \\
        -o ~/.cache/mekuteriya-osm/abroad-churches.json
    curl -sL -o ~/.cache/mekuteriya-osm/countries.geojson \\
        https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson

3. Make the file (one COUNTRY=PATH per map file; the abroad part is optional):

    uv run --group tools python scripts/fetch_osm_churches.py data/churches.json \\
        ET=~/.cache/mekuteriya-osm/ethiopia-latest.osm.pbf \\
        --abroad ~/.cache/mekuteriya-osm/abroad-churches.json \\
        --countries ~/.cache/mekuteriya-osm/countries.geojson

4. Look at the changes (git diff data/churches.json), then load it:

    uv run python -m mekuteriya_backend.load_content churches data/churches.json data/church_overrides.json

The data is © OpenStreetMap contributors (ODbL): data/churches.json keeps that note.
"""

import argparse
import json
from datetime import date
from pathlib import Path

import osmium

from mekuteriya_backend.churches_osm import (
    add_nearest_places,
    church_from_osm,
    countries_from_geojson,
    country_at,
    is_church_place,
    merge_duplicates,
    place_from_osm,
)


class ChurchFinder(osmium.SimpleHandler):
    """Reads one map file and keeps our churches (pins, and outlines of buildings,
    monasteries and church compounds)."""

    def __init__(self, country: str) -> None:
        super().__init__()
        self.country = country
        self.churches: list[dict] = []
        self.places: list[dict] = []  # neighbourhoods, villages, towns

    def _keep(self, osm_type: str, osm_id: int, lat: float, lon: float, tags) -> None:
        if "amenity" not in tags and "building" not in tags and "landuse" not in tags:
            return  # most of the map: skip quickly
        tags = dict(tags)
        if not is_church_place(tags):
            return
        church = church_from_osm(osm_type, osm_id, lat, lon, tags, self.country)
        if church is not None:
            self.churches.append(church)

    def node(self, n) -> None:
        if "place" in n.tags:
            place = place_from_osm(n.location.lat, n.location.lon, dict(n.tags))
            if place is not None:
                self.places.append(place)
        self._keep("node", n.id, n.location.lat, n.location.lon, n.tags)

    def area(self, a) -> None:
        # a building outline: use the middle of its corners
        points = [(p.lat, p.lon) for ring in a.outer_rings() for p in ring]
        if points:
            lat = sum(p[0] for p in points) / len(points)
            lon = sum(p[1] for p in points) / len(points)
            self._keep("way" if a.from_way() else "relation", a.orig_id(), lat, lon, a.tags)


def abroad_churches(overpass_path: Path, countries_path: Path, done: set[str]) -> list[dict]:
    """Our churches from the Overpass answer, in the countries without a map file."""
    countries = countries_from_geojson(json.loads(countries_path.read_text(encoding="utf-8")))
    answer = json.loads(overpass_path.read_text(encoding="utf-8"))
    churches, no_country = [], 0
    for element in answer["elements"]:
        where = element if element["type"] == "node" else element.get("center")
        if not where:
            continue
        lat, lon, tags = where["lat"], where["lon"], element.get("tags", {})
        country = country_at(lat, lon, countries) or tags.get("addr:country", "").upper()
        if not country:
            no_country += 1  # e.g. on a coast the simple borders miss
            continue
        if country in done:
            continue  # this country's own map file is better (it has every church)
        church = church_from_osm(element["type"], element["id"], lat, lon, tags, country)
        if church is not None:
            churches.append(church)
    if no_country:
        print(f"abroad: {no_country} places skipped (no country found)")
    return churches


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("maps", nargs="+", help="COUNTRY=PATH, e.g. ET=ethiopia-latest.osm.pbf")
    parser.add_argument("--abroad", type=Path, help="the Overpass answer (step 2)")
    parser.add_argument("--countries", type=Path, help="the Natural Earth borders (step 2)")
    args = parser.parse_args()
    if (args.abroad is None) != (args.countries is None):
        parser.error("--abroad and --countries go together")

    churches = []
    for item in args.maps:
        country, _, path = item.partition("=")
        finder = ChurchFinder(country.upper())
        finder.apply_file(str(Path(path).expanduser()), locations=True)
        print(f"{country}: {len(finder.churches)} churches")
        with_area = add_nearest_places(finder.churches, finder.places)
        print(f"{country}: {with_area} with no address got the nearest place's name")
        churches += finder.churches
    if args.abroad:
        done = {item.partition("=")[0].upper() for item in args.maps}
        abroad = abroad_churches(args.abroad.expanduser(), args.countries.expanduser(), done)
        print(f"abroad: {len(abroad)} churches in {len({c['country'] for c in abroad})} countries")
        churches += abroad
    before = len(churches)
    churches = merge_duplicates(churches)
    print(f"{before - len(churches)} were the same church twice (merged)")

    # One church per line: a re-run shows in `git diff` as the churches that changed.
    lines = ",\n".join(json.dumps(c, ensure_ascii=False) for c in churches)
    header = {
        "source": "OpenStreetMap, via scripts/fetch_osm_churches.py (country borders: Natural Earth)",
        "attribution": "© OpenStreetMap contributors",
        "license": "ODbL 1.0 (https://opendatacommons.org/licenses/odbl/)",
        "made": date.today().isoformat(),
    }
    head = json.dumps(header, ensure_ascii=False, indent=2)[:-2]  # without the closing "}"
    args.out.write_text(f'{head},\n  "churches": [\n{lines}\n]\n}}\n', encoding="utf-8")
    print(f"Wrote {len(churches)} churches to {args.out}")


if __name__ == "__main__":
    main()
