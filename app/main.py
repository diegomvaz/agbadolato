"""App web (FastAPI).

- Admin (PC, PUBLIC_MODE=false): telas HTMX + Jinja2 de tudo, e a API JSON `/api`.
- Público (container `api`, PUBLIC_MODE=true): só a API JSON `/api`, somente leitura. As telas públicas
  são o frontend React (`frontend/`), servido pelo nginx, que encaminha `/api` para cá.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.db import init_db
from app.routes import api


@asynccontextmanager
async def lifespan(_app: FastAPI):
    get_settings()  # falha cedo se o .env estiver inválido
    init_db()
    yield


def create_app() -> FastAPI:
    public = get_settings().public_mode
    app = FastAPI(
        title="Coleção AG Badolato",
        lifespan=lifespan,
        docs_url=None if public else "/docs",
        redoc_url=None,
        openapi_url=None if public else "/openapi.json",
    )
    if public:
        # ex.: /api/cars/abc cairia em /api/cars/{car_id} e daria 422; para o público é só "não existe"
        app.add_exception_handler(
            RequestValidationError, lambda _request, _exc: JSONResponse({"detail": "Não encontrado."}, status_code=404)
        )
        app.include_router(api.router)
        return app

    # importados só no admin: templates e rotas que puxam yt-dlp, faster-whisper e anthropic
    from fastapi.staticfiles import StaticFiles

    from app.routes import backup, catalog, catalog_admin, queue, review, videos
    from app.web import APP_DIR

    app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
    # catalog_admin antes de catalog: /cars/new precisa vir antes de /cars/{car_id}
    for module in (api, videos, queue, review, backup, catalog_admin, catalog):
        app.include_router(module.router)
    return app


app = create_app()
