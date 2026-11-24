from fastapi import FastAPI

from mekuteriya_backend import auth

app = FastAPI(title="Mekuteriya API")
app.include_router(auth.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
