"""Backup do banco: gera um arquivo na pasta backups/ do projeto (a restauração é pela CLI)."""

import os
from datetime import datetime

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app import backup
from app.db import get_engine
from app.web import flash, templates

router = APIRouter()


def _list_context(created: str | None = None, error: str | None = None) -> dict:
    files = [
        {"name": p.name, "size_mb": p.stat().st_size / 1e6, "modified": datetime.fromtimestamp(p.stat().st_mtime)}
        for p in backup.list_backups()
    ]
    return {"backups": files, "folder": backup.BACKUP_DIR, "created": created, "error": error}


@router.get("/backup", response_class=HTMLResponse)
def backup_page(request: Request):
    engine = get_engine()
    context = {
        "active_nav": "backup",
        "database": engine.url.render_as_string(hide_password=True),
        "is_postgres": engine.dialect.name == "postgresql",
        **_list_context(),
    }
    return templates.TemplateResponse(request, "backup.html", context)


@router.post("/backup", response_class=HTMLResponse)
def backup_create(request: Request):
    """Gera o backup em backups/ e devolve a lista atualizada."""
    try:
        result = backup.create_backup(backup.BACKUP_DIR / backup.backup_filename(), echo=lambda _msg: None)
        context = _list_context(created=result.path.name)
    except Exception as e:  # noqa: BLE001 — a mensagem vai para a tela
        context = _list_context(error=f"O backup falhou: {e}"[:1000])
    return templates.TemplateResponse(request, "partials/backup_list.html", context)


@router.post("/backup/open-folder", response_class=HTMLResponse)
def backup_open_folder(request: Request):
    """Abre a pasta de backups no Explorer (o admin roda no próprio PC)."""
    backup.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.startfile(backup.BACKUP_DIR)  # type: ignore[attr-defined]  # só existe no Windows
    except (AttributeError, OSError) as e:
        return flash(request, f"Não foi possível abrir a pasta: {e}", "error")
    return HTMLResponse("")
