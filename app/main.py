from fastapi import FastAPI

from app.config import settings

app = FastAPI(title="link-analytics")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "env": settings.app_env}