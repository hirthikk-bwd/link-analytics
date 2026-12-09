from datetime import UTC, datetime

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.config import settings
from app.db import Base, engine, get_db
from app.shortener import create_link, get_link
from app.urlcheck import InvalidUrl, validate_url


class CreateLink(BaseModel):
    url: str


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def create_app() -> FastAPI:
    Base.metadata.create_all(engine)
    app = FastAPI(title="link-analytics")
    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"]
    )

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "env": settings.app_env}

    @app.post("/api/links", status_code=201)
    def create(body: CreateLink, request: Request, db: Session = Depends(get_db)) -> dict:
        try:
            url = validate_url(body.url)
        except InvalidUrl as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        link = create_link(db, url, settings.link_ttl_hours)
        origin = settings.base_url.rstrip("/") or str(request.base_url).rstrip("/")
        return {
            "code": link.code,
            "short_url": f"{origin}/{link.code}",
            "url": link.url,
            "expires_at": _aware(link.expires_at).isoformat(),
        }

    @app.get("/{code}")
    def redirect(code: str, db: Session = Depends(get_db)) -> RedirectResponse:
        link = get_link(db, code)
        if link is None:
            raise HTTPException(status_code=404, detail="Unknown link")
        if _aware(link.expires_at) <= datetime.now(UTC):
            raise HTTPException(status_code=410, detail="Link expired")
        return RedirectResponse(link.url, status_code=302)

    return app


app = create_app()
