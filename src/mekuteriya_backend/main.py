import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from mekuteriya_backend import auth, saints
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
app.include_router(auth.router)
app.include_router(saints.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
