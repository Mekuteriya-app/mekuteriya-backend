import re

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env")

    database_url: str
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    smtp_username: str
    smtp_password: str
    # Brevo (brevo.com) sends the emails over https instead of Gmail's mail
    # ports, which some hosts block (Render's free plan). Empty: Gmail as above.
    # SMTP_USERNAME is then the sender, and must be verified in Brevo.
    brevo_api_key: str | None = None
    # Signs every session token: a short one could be guessed, so the server
    # refuses to start with less than 32 characters.
    jwt_secret: str = Field(min_length=32)
    # Like other modern apps, a phone stays signed in while it is used: each
    # use moves the end forward. Only a session unused this long ends.
    session_idle_days: int = 180
    google_client_ids: list[str] = []
    # The interactive API pages (/docs): handy while building, but in
    # production they show strangers every endpoint, so off unless set.
    api_docs: bool = False
    # Shown on the public account-deletion page for people who can't open
    # the app. Empty: the page explains only the in-app way.
    support_email: str | None = None
    # Password checks running at once in each server process. Each uses 64 MB
    # of memory: 2 fits a 512 MB server (e.g. Render Starter) with 1 worker.
    max_hashes_at_once: int = Field(2, ge=1)
    # How many proxies in front of the server add the caller's address to
    # X-Forwarded-For (Render: 1). 0: the address the connection comes from.
    # Only the entries our own proxies add are trusted: a caller can put any
    # address at the start of that header.
    proxy_hops: int = Field(0, ge=0)
    # Crash reports (sentry.io): the project's DSN. Empty: none are sent.
    sentry_dsn: str | None = None
    sentry_environment: str = "production"
    # Web pages allowed to call the API from a browser, as a pattern, e.g.
    # http://localhost(:[0-9]+)? to run the app in Chrome on your computer.
    # The phone app doesn't need it: unset (the default), browsers are refused.
    cors_origin_regex: str | None = None
    # On Render, the server asks its own /health every 10 minutes, so the free
    # plan never falls asleep (keep_awake.py). False turns that off.
    keep_awake: bool = True

    @field_validator("jwt_secret")
    @classmethod
    def _not_the_example(cls, secret: str) -> str:
        # .env.example's placeholder is long enough to pass min_length, and
        # everyone can read it: a server copied from the example must not start.
        if "change-me" in secret.lower():
            raise ValueError("JWT_SECRET is still the example's: make a new random one")
        return secret

    @field_validator("database_url")
    @classmethod
    def _use_psycopg(cls, url: str) -> str:
        # Hosts such as Render give "postgresql://…" or "postgres://…", which
        # would make SQLAlchemy look for a driver we don't install (psycopg2).
        # Point both at psycopg, the one we use.
        return re.sub(r"^postgres(?:ql)?://", "postgresql+psycopg://", url)


settings = Settings()
