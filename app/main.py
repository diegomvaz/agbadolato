"""App web (FastAPI + Jinja2 + HTMX).

Com PUBLIC_MODE=true, só as telas de consulta da coleção são registradas (app público, em Docker).
Sem ele, é o app de administração completo, que roda no PC.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.db import init_db
from app.routes import catalog
from app.web import APP_DIR


@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_settings()  # falha cedo se o .env estiver inválido
    init_db()
    yield


def create_app() -> FastAPI:
    public = get_settings().public_mode
    app = FastAPI(title="Coleção AG Badolato", lifespan=lifespan, docs_url=None if public else "/docs",
                  redoc_url=None, openapi_url=None if public else "/openapi.json")
    app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
    if public:
        from fastapi.exceptions import RequestValidationError

        from app.web import not_found

        # ex.: /cars/new (rota só do admin) cairia em /cars/{car_id} e daria 422
        app.add_exception_handler(RequestValidationError, lambda request, _exc: not_found(request))
        app.add_api_route("/", lambda: RedirectResponse("/cars"), include_in_schema=False)
        app.include_router(catalog.router)
        return app

    # importados só no admin: puxam yt-dlp, faster-whisper e anthropic
    from app.routes import catalog_admin, queue, review, videos

    # catalog_admin antes de catalog: /cars/new precisa vir antes de /cars/{car_id}
    for module in (videos, queue, review, catalog_admin, catalog):
        app.include_router(module.router)
    return app


app = create_app()
