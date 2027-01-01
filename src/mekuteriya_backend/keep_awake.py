"""Keeps a free Render server from falling asleep.

A free Render service sleeps after 15 minutes without a visitor, and the next
person to open the app then waits about a minute. Every KNOCK_EVERY the server
asks its own public /health (through Render, so it counts as a visitor), which
also keeps the database connection warm.

Only on Render (RENDER_EXTERNAL_URL is set there, never on a laptop or in the
tests), and it can be turned off with KEEP_AWAKE=false: a paid server never
sleeps, so it is not needed there (it does no harm either: one tiny request
every 10 minutes).

A free server awake all month uses ~744 of the 750 free hours Render gives a
workspace each month: only one free web service can stay awake this way."""

import asyncio
import logging
import os
import urllib.request

from mekuteriya_backend.config import settings

KNOCK_EVERY = 10 * 60  # seconds: under Render's 15 minutes
logger = logging.getLogger(__name__)


def own_health_url() -> str | None:
    """This server's public /health, or None when it should not knock."""
    base = os.environ.get("RENDER_EXTERNAL_URL", "").rstrip("/")
    if not settings.keep_awake or not base.startswith("https://"):
        return None
    return f"{base}/health"


def knock(url: str) -> None:
    try:
        with urllib.request.urlopen(url, timeout=30) as response:  # our own https address
            response.read()
    except OSError as error:  # a missed knock is fine: the next one comes soon
        logger.warning("Keep-awake knock failed: %s", error)


async def keep_awake_forever(url: str) -> None:
    while True:
        await asyncio.sleep(KNOCK_EVERY)
        await asyncio.to_thread(knock, url)
