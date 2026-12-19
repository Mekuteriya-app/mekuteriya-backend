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
- **Accounts**: sign-up with an email code, sign-in (password or Google), sign-out,
  password reset and change, account deletion (`/auth/...`), and a public
  account-deletion page for Google Play (`/account-deletion`).
- **Reminders**: each user's reminders and their notes, kept with the account (`/reminders`).
- **Health**: `/health` answers "ok" only when the database answers too.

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

## Church suggestions

Users suggest missing churches in the app. Check each one (is it an Ethiopian or
Eritrean Orthodox Tewahedo church, and where exactly is it?), then:

```bash
uv run python -m mekuteriya_backend.suggestions list          # the waiting ones
uv run python -m mekuteriya_backend.suggestions approve 3f2a --lat 8.9726 --lng 38.8987 \
    --name-am "ቅዱስ ሚካኤል ቤተ ክርስቲያን" --name-en "St Michael Church" --saint st-michael
uv run python -m mekuteriya_backend.suggestions reject 3f2a
```

An approved church is on the map at once and is written to
`data/churches_added.json`: commit that file so a new server has it too
(`load_content churches-added data/churches_added.json`).

## Deploying

The `deploy/` folder has everything for one Linux server (e.g. Ubuntu) with
PostgreSQL, nginx and certbot. Use a new, strong database password and a new
`JWT_SECRET` there, never the ones from your computer.

1. **The code**: as a user `mekuteriya`, put the repo in `/srv/mekuteriya-backend`,
   run `uv sync --locked --no-dev`, write `.env` (from `.env.example`, without
   `API_DOCS`), then `uv run alembic upgrade head` and the content loads above.
2. **The API**: copy `deploy/mekuteriya.service` to `/etc/systemd/system/` and run
   `sudo systemctl enable --now mekuteriya`. It starts again by itself after a
   crash or a reboot. Logs: `journalctl -u mekuteriya -f`.
3. **https**: copy `deploy/nginx-mekuteriya.conf` (put in your domain) and
   `deploy/mekuteriya-proxy.conf` as the files say, then
   `sudo certbot --nginx -d <your domain>`. nginx refuses big requests, slows
   floods of sign-in tries, and keeps phones' positions out of its logs.
4. **Backups**: install `deploy/backup.sh` and the two `mekuteriya-backup` units as
   their comments say. Every night a copy of the database is kept for 14 days.
   Set `BACKUP_COPY_TO` so each copy also goes to another machine: a backup on
   the same disk is lost with it.
5. **Try a restore once**, before users depend on it:
   `createdb mekuteriya_restore && pg_restore -d mekuteriya_restore <a .dump file>`.
6. **Watch it**: point an uptime monitor at `https://<your domain>/health`. For
   crash reports, set `SENTRY_DSN` in `.env` (reports carry no personal data).

If the app is ever opened in a web browser, add CORS with an exact list of
allowed websites (not `*`).
