import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.gzip import GZipMiddleware

from mekuteriya_backend import auth, churches, reminders, saints
from mekuteriya_backend.cleanup import CLEANUP_EVERY, run_cleanup

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)


async def _cleanup_forever() -> None:
    while True:
        await asyncio.to_thread(run_cleanup)
        await asyncio.sleep(CLEANUP_EVERY.total_seconds())


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    cleanup_task = asyncio.create_task(_cleanup_forever())
    yield
    cleanup_task.cancel()


app = FastAPI(title="Mekuteriya API", lifespan=lifespan)
# Compress answers over 1 KB when the phone accepts it (a month: ~5x smaller).
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.include_router(churches.router)
app.include_router(auth.router)
app.include_router(saints.router)
app.include_router(reminders.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
