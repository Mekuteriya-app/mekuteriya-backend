# Mekuteriya backend

The API server for the Mekuteriya app (Ethiopian Orthodox calendar, saints and
the Synaxarium). Built with FastAPI, SQLAlchemy, Alembic and PostgreSQL.

What it has today:

- **Accounts**: sign-up with an email code, sign-in, Google sign-in, password reset, sign-out.
- **Saints**: the 30 monthly saints and their stories (`/saints`).
- **Synaxarium**: all 366 days in Amharic and English (`/synaxarium/{month}/{day}`).
- **Calendar**: Ethiopian dates, feasts and fasts for any year (`/calendar/{month}`, `/observances/{year}`).
- **Churches**: Ethiopian and Eritrean Orthodox Tewahedo churches within 100 km of the
  phone, in Ethiopia and abroad, optionally only one saint's (`/churches/nearby`), one church (`/churches/{id}`), and suggestions of
  missing churches from signed-in users (`/churches/suggestions`).

Reminders come next.

## Requirements

- Python 3.14 and [uv](https://docs.astral.sh/uv/)
- PostgreSQL
- `pdftotext` (package `poppler-utils`), only to load the English Synaxarium

## Setup

```bash
uv sync                      # install the packages
cp .env.example .env         # then put your real values in .env (never commit it)
uv run alembic upgrade head  # create the tables
```

Create the database and its user in PostgreSQL first, and put them in
`DATABASE_URL` in `.env`.

## Loading the content

Run these in this order on a new database (each can be run again safely):

```bash
uv run python -m mekuteriya_backend.load_content saints data/monthly_saints.json
uv run python -m mekuteriya_backend.load_content feasts data/feasts.json
uv run python -m mekuteriya_backend.load_content synaxarium-en /path/to/synaxarium.pdf
uv run python -m mekuteriya_backend.load_content stories data/saint_stories.json
uv run python -m mekuteriya_backend.load_content synaxarium-am data/synaxarium_am
uv run python -m mekuteriya_backend.load_content churches data/churches.json data/church_overrides.json
```

The source books are not in this repository.

## Churches data

`data/churches.json` is made from [OpenStreetMap](https://www.openstreetmap.org)
(© OpenStreetMap contributors, [ODbL](https://opendatacommons.org/licenses/odbl/)).
**The app must show "© OpenStreetMap contributors"** wherever it shows these churches.

To update it (about once a month):

```bash
mkdir -p ~/.cache/mekuteriya-osm
curl -L -o ~/.cache/mekuteriya-osm/ethiopia-latest.osm.pbf \
    https://download.geofabrik.de/africa/ethiopia-latest.osm.pbf
# the rest of the world: only our churches, from the Overpass search service
curl -s --data-urlencode data@scripts/abroad_churches.overpassql \
    https://overpass-api.de/api/interpreter -o ~/.cache/mekuteriya-osm/abroad-churches.json
# country borders (Natural Earth, public domain), downloaded once
curl -sL -o ~/.cache/mekuteriya-osm/countries.geojson \
    https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson
uv run --group tools python scripts/fetch_osm_churches.py data/churches.json \
    ET=~/.cache/mekuteriya-osm/ethiopia-latest.osm.pbf \
    --abroad ~/.cache/mekuteriya-osm/abroad-churches.json \
    --countries ~/.cache/mekuteriya-osm/countries.geojson
git diff --stat data/churches.json   # look at what changed, then load it (above)
```

Ethiopia comes from its full map file (every church, even unnamed ones). Abroad only
places named or tagged Ethiopian/Eritrean Orthodox or Tewahedo are asked for, and the
rules are stricter there ("St. Mary" alone is usually Catholic). The script keeps only
our churches, cleans their names, guesses the
saint (tabot) from the name, and merges a church that is on the map twice.

Hand fixes go in `data/church_overrides.json`; they are applied on every load, so an
update never loses them:

```json
{
  "osm-n8152231319": {"name_en": "Genete Iyesus Church"},
  "osm-w123": {"dedicated_to": "st-michael"},
  "osm-n456": {"hidden": true}
}
```

The id is in `data/churches.json` (and in the API). A wrong saint id or field name
stops the load with a clear message.

## Running

```bash
uv run fastapi dev src/mekuteriya_backend/main.py
```

Then open http://127.0.0.1:8000/docs to try every endpoint.

## Tests

The tests use their own database, `mekuteriya_test`, never the development
one. Create it once:

```bash
sudo -u postgres createdb -O mekuteriya mekuteriya_test
```

Then:

```bash
uv run pytest        # the tests (they create the tables themselves)
uv run ruff check .  # the code checker
```

## Deploying (notes for later)

- Behind a reverse proxy (nginx, a hosting load balancer), start the server with
  `--proxy-headers --forwarded-allow-ips=<the proxy's IP>`. Without it every
  user looks like the proxy's IP, and the sign-in limits block everyone at once.
- Use a new, strong database password and a new `JWT_SECRET` on the server.
- If the app is ever opened in a web browser, add CORS with an exact list of
  allowed websites (not `*`).
