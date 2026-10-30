"""App web (FastAPI + Jinja2 + HTMX)."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.db import init_db
from app.routes import catalog, queue, review, videos
from app.web import APP_DIR


@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_settings()  # falha cedo se o .env estiver inválido
    init_db()
    yield


app = FastAPI(title="Coleção AG Badolato", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
for module in (videos, queue, review, catalog):
    app.include_router(module.router)
