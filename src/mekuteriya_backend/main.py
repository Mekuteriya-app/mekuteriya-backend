import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from mekuteriya_backend import (
    auth,
    churches,
    feedback,
    installs,
    pages,
    photos,
    reminders,
    saints,
)
from mekuteriya_backend.admin import calendar_pages as admin_calendar
from mekuteriya_backend.admin import church_pages as admin_churches
from mekuteriya_backend.admin import history as admin_history
from mekuteriya_backend.admin import routes as admin_pages
from mekuteriya_backend.admin import saint_pages as admin_saints
from mekuteriya_backend.admin import suggestion_pages as admin_suggestions
from mekuteriya_backend.admin.security import SECURITY_HEADERS as ADMIN_HEADERS
from mekuteriya_backend.body_limit import LimitBodySize
from mekuteriya_backend.cleanup import CLEANUP_EVERY, run_cleanup
from mekuteriya_backend.config import settings
from mekuteriya_backend.crash_reports import start_crash_reports
from mekuteriya_backend.database import get_db
from mekuteriya_backend.keep_awake import keep_awake_forever, own_health_url
from mekuteriya_backend.security import ServerBusy

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)


class _HideQueryStrings(logging.Filter):
    """Request logs keep the path but not what follows "?": /churches/nearby
    gets the phone's position there, and the privacy policy promises it is
    not stored."""

    def filter(self, record: logging.LogRecord) -> bool:
        # uvicorn logs (client, method, path, http_version, status).
        if isinstance(record.args, tuple) and len(record.args) == 5:
            client, method, path, version, status = record.args
            record.args = (client, method, str(path).split("?", 1)[0], version, status)
        return True


logging.getLogger("uvicorn.access").addFilter(_HideQueryStrings())
start_crash_reports()  # before the app is made, so its errors are caught too


async def _cleanup_forever() -> None:
    while True:
        await asyncio.to_thread(run_cleanup)
        await asyncio.sleep(CLEANUP_EVERY.total_seconds())


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    tasks = [asyncio.create_task(_cleanup_forever())]
    if url := own_health_url():  # only on Render: a free server would fall asleep
        tasks.append(asyncio.create_task(keep_awake_forever(url)))
    yield
    for task in tasks:
        task.cancel()


docs = settings.api_docs
app = FastAPI(
    title="Mekuteriya API",
    lifespan=lifespan,
    docs_url="/docs" if docs else None,
    redoc_url="/redoc" if docs else None,
    openapi_url="/openapi.json" if docs else None,
)
# Compress answers over 1 KB when the phone accepts it (a month: ~5x smaller).
app.add_middleware(GZipMiddleware, minimum_size=1000)
if settings.cors_origin_regex:
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=settings.cors_origin_regex,
        allow_methods=["*"],
        allow_headers=["*"],
    )
# Added last, so it runs first: a too-big body is refused before anything reads it.
app.add_middleware(LimitBodySize)
app.include_router(churches.router)
app.include_router(auth.router)
app.include_router(saints.router)
app.include_router(reminders.router)
app.include_router(feedback.router)
app.include_router(installs.router)
app.include_router(pages.router)
app.include_router(admin_pages.router)
app.include_router(admin_suggestions.router)
app.include_router(admin_churches.router)
app.include_router(admin_saints.router)
app.include_router(admin_calendar.router)
app.include_router(admin_history.router)
app.include_router(photos.router)
app.mount(
    "/admin/static",
    StaticFiles(directory=Path(admin_pages.__file__).parent / "static"),
    name="admin-static",
)


@app.middleware("http")
async def admin_security_headers(request: Request, call_next):
    """The admin pages' strict headers (admin/security.py), on all of them, and
    the two every answer gets."""
    response = await call_next(request)
    # Every answer: browsers that once reached us over https never try plain
    # http again for a year (a network can't quietly downgrade them), and
    # never guess a file's type from its content.
    response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    if request.url.path == "/admin" or request.url.path.startswith("/admin/"):
        response.headers.update(ADMIN_HEADERS)
    return response


@app.exception_handler(ServerBusy)
def server_busy(request: Request, error: ServerBusy) -> JSONResponse:
    """Too many sign-ins at the same moment: the app says "try again"."""
    return JSONResponse(
        {"detail": "The server is busy. Please try again in a moment."},
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        headers={"Retry-After": "5"},
    )


@app.get("/health")
def health(response: Response, db: Session = Depends(get_db)) -> dict[str, str]:
    """For uptime monitors: "ok" only when the database answers too, else 503."""
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logging.getLogger(__name__).error("Health check: the database does not answer")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "database unavailable"}
    return {"status": "ok"}
