"""Backup do PostgreSQL em um arquivo SQLite e restauração a partir dele.

O backup lê todas as tabelas numa única transação (foto consistente do banco) e grava num SQLite novo.
A restauração é a mesma migração SQLite -> PostgreSQL de `migrate.py`: apaga as tabelas, recria e copia tudo.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import create_engine, func, inspect, select, text
from sqlmodel import SQLModel

from app import migrate
from app import models  # noqa: F401 — registra as tabelas
from app.migrate import Echo, TableCount

BATCH = 2000
BACKUP_DIR = Path(__file__).resolve().parent.parent / "backups"  # pasta "backups" do projeto (fora do git)
READER_ROLE = "catalog_reader"


@dataclass
class BackupResult:
    path: Path
    tables: list[TableCount]  # source = PostgreSQL, target = arquivo
    size_bytes: int


def backup_filename(at: datetime | None = None) -> str:
    return f"agbadolato-{(at or datetime.now()):%Y-%m-%d_%H%M%S}.db"


def list_backups(folder: Path = BACKUP_DIR) -> list[Path]:
    """Backups da pasta, do mais novo para o mais antigo."""
    if not folder.is_dir():
        return []
    return sorted(folder.glob("agbadolato-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)


def create_backup(dest: Path, echo: Echo = print) -> BackupResult:
    """Copia todas as tabelas do PostgreSQL de DATABASE_URL para um arquivo SQLite novo em `dest`."""
    source = migrate._target_engine()
    if dest.exists():
        raise FileExistsError(f"O arquivo já existe: {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    target = create_engine("sqlite://", creator=lambda: sqlite3.connect(dest))
    tables = list(SQLModel.metadata.sorted_tables)
    counts: list[TableCount] = []
    try:
        SQLModel.metadata.create_all(target)
        with (
            source.connect().execution_options(isolation_level="REPEATABLE READ") as src_conn,
            src_conn.begin(),
            target.begin() as dst_conn,
        ):
            src_conn.execute(text("SET TRANSACTION READ ONLY"))
            existing = set(inspect(src_conn).get_table_names())
            for table in tables:
                if table.name not in existing:
                    continue
                echo(f"Copiando {table.name}…")
                result = src_conn.execute(select(table).order_by(*table.primary_key.columns))
                while batch := result.fetchmany(BATCH):
                    dst_conn.execute(table.insert(), [dict(r._mapping) for r in batch])
                counts.append(
                    TableCount(
                        table.name,
                        src_conn.execute(select(func.count()).select_from(table)).scalar_one(),
                        dst_conn.execute(select(func.count()).select_from(table)).scalar_one(),
                    )
                )
    except BaseException:
        target.dispose()
        dest.unlink(missing_ok=True)
        raise
    target.dispose()
    if bad := [c.name for c in counts if c.source != c.target]:
        dest.unlink(missing_ok=True)
        raise RuntimeError(f"Contagens diferentes no backup: {', '.join(bad)}")
    return BackupResult(dest, counts, dest.stat().st_size)


def restore_backup(source: Path, echo: Echo = print) -> list[TableCount]:
    """Apaga o PostgreSQL de DATABASE_URL e o recria a partir de um arquivo de backup."""
    counts = migrate.migrate(source, force=True, echo=echo)
    engine = migrate._target_engine()
    with engine.begin() as conn:
        if conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :n"), {"n": READER_ROLE}).first():
            migrate.grant_public_tables(conn, READER_ROLE)
            echo(f"Permissões de leitura de {READER_ROLE} refeitas.")
        else:
            echo(f"Aviso: o usuário {READER_ROLE} não existe; rode create-readonly-user para o app público.")
    return counts
