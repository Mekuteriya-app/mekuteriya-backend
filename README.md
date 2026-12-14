# Mekuteriya backend

The API server for the Mekuteriya app (Ethiopian Orthodox calendar, saints and
the Synaxarium). Built with FastAPI, SQLAlchemy, Alembic and PostgreSQL.

What it has today:

- **Accounts**: sign-up with an email code, sign-in, Google sign-in, password reset, sign-out.
- **Saints**: the 30 monthly saints and their stories (`/saints`).
- **Synaxarium**: all 366 days in Amharic and English (`/synaxarium/{month}/{day}`).
- **Calendar**: Ethiopian dates, feasts and fasts for any year (`/calendar/{month}`, `/observances/{year}`).

Churches and reminders come next.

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
```

The source books are not in this repository.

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
