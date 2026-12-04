"""App web (FastAPI).

- Admin (PC, PUBLIC_MODE=false): a API JSON `/api` (catálogo) e `/api/admin` (vídeos, fila, revisão, edição),
  e o painel React do admin (build de `frontend/` com `npm run build:admin`, em `frontend/dist-admin`).
- Público (container `api`, PUBLIC_MODE=true): só a API JSON `/api`, somente leitura. As telas públicas
  são o frontend React (`frontend/`), servido pelo nginx, que encaminha `/api` para cá.
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from app.config import get_settings
from app.db import init_db
from app.routes import api

ADMIN_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist-admin"

MISSING_BUILD = """<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>Admin sem build</title>
<body style="font-family:system-ui;max-width:40rem;margin:4rem auto;line-height:1.5">
<h1>O painel admin ainda não foi compilado</h1>
<p>Rode uma vez (e de novo depois de mudar o código do frontend):</p>
<pre style="background:#1c1917;color:#f7f3ec;padding:1rem;border-radius:.5rem">cd frontend
npm install
npm run build:admin</pre>
<p>Para desenvolver com recarga automática: <code>npm run dev:admin</code> e abra http://localhost:5174.</p>
</body></html>"""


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

    # importado só no admin: rotas que puxam yt-dlp, faster-whisper e anthropic
    from app.routes import admin

    app.include_router(api.router)
    app.include_router(admin.router)
    _serve_admin_spa(app)
    return app


def _serve_admin_spa(app: FastAPI) -> None:
    """Serve o build do React do admin: arquivos de `dist-admin` e, para as demais rotas, o admin.html."""
    root = ADMIN_DIST.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Não encontrado.")
        index = root / "admin.html"
        if not index.is_file():
            return HTMLResponse(MISSING_BUILD, status_code=503)
        file = (root / path).resolve()
        if path and file.is_file() and root in file.parents:
            # os arquivos de assets/ têm hash no nome: podem ficar em cache para sempre
            cache = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(file, headers={"Cache-Control": cache})
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


app = create_app()
