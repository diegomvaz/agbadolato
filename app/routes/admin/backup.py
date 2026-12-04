"""Backup do banco: lista, gera um arquivo em backups/ e abre a pasta (a restauração é pela CLI)."""

import os
from datetime import datetime

from fastapi import APIRouter, HTTPException

from app import admin_schemas as s
from app import backup
from app.db import get_engine

router = APIRouter(tags=["admin: backup"])


@router.get("/backup", response_model=s.BackupList)
def list_backups():
    engine = get_engine()
    files = []
    for p in backup.list_backups():
        st = p.stat()
        files.append(s.BackupFile(name=p.name, size_mb=st.st_size / 1e6, modified=datetime.fromtimestamp(st.st_mtime)))
    return s.BackupList(
        database=engine.url.render_as_string(hide_password=True),
        is_postgres=engine.dialect.name == "postgresql",
        folder=str(backup.BACKUP_DIR),
        backups=files,
    )


@router.post("/backup", response_model=s.BackupCreated)
def create_backup():
    try:
        result = backup.create_backup(backup.BACKUP_DIR / backup.backup_filename(), echo=lambda _msg: None)
    except Exception as e:  # noqa: BLE001 — a mensagem vai para a tela
        raise HTTPException(500, f"O backup falhou: {e}"[:1000]) from e
    return s.BackupCreated(
        created=result.path.name, message=f"Backup gerado: {result.path.name} ({result.size_bytes / 1e6:.1f} MB)."
    )


@router.post("/backup/open-folder", response_model=s.Message)
def open_folder():
    """Abre a pasta de backups no Explorer (o admin roda no próprio PC)."""
    backup.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.startfile(backup.BACKUP_DIR)  # type: ignore[attr-defined]  # só existe no Windows
    except (AttributeError, OSError) as e:
        raise HTTPException(500, f"Não foi possível abrir a pasta: {e}") from e
    return s.Message(message="Pasta aberta.")
