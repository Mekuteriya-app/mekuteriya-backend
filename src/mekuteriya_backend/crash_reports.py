"""Server crash reports, sent to Sentry (sentry.io) when SENTRY_DSN is set.

A crash (an error 500) is otherwise only a line in the server's log that nobody
reads. Like the app's reports, they carry no personal data: no request body
(passwords, codes), no query string (the phone's position), no headers (the
session token), no cookies and no IP address.
"""

from typing import Any

import sentry_sdk

from mekuteriya_backend.config import settings


def scrub(event: dict[str, Any], hint: dict[str, Any] | None = None) -> dict[str, Any]:
    """The report without anything that could identify a user or their place."""
    request = event.get("request")
    if isinstance(request, dict):
        for field in ("data", "query_string", "cookies", "headers", "env"):
            request.pop(field, None)
        if isinstance(request.get("url"), str):
            request["url"] = request["url"].split("?", 1)[0]
    event.pop("user", None)
    return event


def start_crash_reports() -> bool:
    """Starts sending crash reports, if a DSN is set. Returns whether it did."""
    if not settings.sentry_dsn:
        return False
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.sentry_environment,
        send_default_pii=False,
        max_request_body_size="never",
        # By default a report also copies the variables of the code that
        # crashed, e.g. a sign-in request with its password: never send those.
        include_local_variables=False,
        traces_sample_rate=0,  # errors only, no performance tracing
        before_send=scrub,
    )
    return True
