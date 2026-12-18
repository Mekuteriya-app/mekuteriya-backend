import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware

from mekuteriya_backend import auth, churches, pages, reminders, saints
from mekuteriya_backend.cleanup import CLEANUP_EVERY, run_cleanup
from mekuteriya_backend.config import settings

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


async def _cleanup_forever() -> None:
    while True:
        await asyncio.to_thread(run_cleanup)
        await asyncio.sleep(CLEANUP_EVERY.total_seconds())


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    cleanup_task = asyncio.create_task(_cleanup_forever())
    yield
    cleanup_task.cancel()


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
app.include_router(churches.router)
app.include_router(auth.router)
app.include_router(saints.router)
app.include_router(reminders.router)
app.include_router(pages.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
