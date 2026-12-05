"""Migração do SQLite (data/app.db) para o PostgreSQL de DATABASE_URL e usuário só de leitura.

O SQLite é aberto em modo somente leitura: nada nele é alterado.
"""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import Engine, Table, create_engine, func, inspect, select, text
from sqlmodel import SQLModel

from app import models
from app.config import get_settings
from app.db import get_engine
from app.services import paths

BATCH = 2000
# colunas que guardavam caminhos absolutos do Windows e passam a ser relativas a MEDIA_DIR
PATH_COLUMNS = {
    models.Transcript.__tablename__: ("json_path", "txt_path", "srt_path"),
    models.Analysis.__tablename__: ("json_path",),
}
# tabelas que o app público lê; o usuário só de leitura não enxerga as demais (sugestões, transcrições…)
PUBLIC_TABLES = tuple(
    m.__tablename__
    for m in (
        models.Car,
        models.CarAlias,
        models.CarEvent,
        models.CarEventPerson,
        models.CarPhoto,
        models.CarSummary,
        models.Person,
        models.Warehouse,
        models.Video,
    )
)

Echo = Callable[[str], None]


@dataclass
class TableCount:
    name: str
    source: int | None  # None: a tabela não existe no SQLite
    target: int


def _target_engine() -> Engine:
    engine = get_engine()
    if engine.dialect.name != "postgresql":
        raise RuntimeError("DATABASE_URL precisa apontar para um PostgreSQL (postgresql+psycopg://…).")
    return engine


def _source_engine(source: Path) -> Engine:
    if not source.is_file():
        raise FileNotFoundError(f"Banco SQLite não encontrado: {source}")
    uri = f"file:{source.resolve().as_posix()}?mode=ro"
    return create_engine("sqlite://", creator=lambda: sqlite3.connect(uri, uri=True))


def _relative_path(value: str | None) -> str | None:
    if not value:
        return value
    try:
        return paths.relative_to_media(Path(value))
    except ValueError:
        return value  # já é relativo ou está fora de MEDIA_DIR


def _count(conn, table: Table) -> int:
    return conn.execute(select(func.count()).select_from(table)).scalar_one()


def _copy_table(src_conn, dst_conn, table: Table, source_columns: set[str]) -> None:
    columns = [c for c in table.columns if c.name in source_columns]
    path_cols = PATH_COLUMNS.get(table.name, ())
    result = src_conn.execute(select(*columns).order_by(*table.primary_key.columns))
    while batch := result.fetchmany(BATCH):
        rows = [dict(r._mapping) for r in batch]
        for row in rows:
            for col in path_cols:
                row[col] = _relative_path(row[col])
        dst_conn.execute(table.insert(), rows)


def _import_photos(dst_conn, echo: Echo) -> int:
    """Grava em CarPhoto a foto principal escolhida de cada carro (arquivo em <MEDIA_DIR>/cars/<id>/)."""
    car, photo = models.Car.__table__, models.CarPhoto.__table__
    imported = 0
    for car_id, cover, updated_at in dst_conn.execute(
        select(car.c.id, car.c.cover_photo, car.c.updated_at).where(car.c.cover_photo.is_not(None))
    ):
        base = paths.car_dir(car_id).resolve()
        file = (base / cover).resolve()
        if base not in file.parents or not file.is_file():
            echo(f"  aviso: foto do carro #{car_id} não encontrada ({file})")
            continue
        dst_conn.execute(
            photo.insert().values(
                car_id=car_id, content=file.read_bytes(), mime="image/jpeg", source=cover, updated_at=updated_at
            )
        )
        imported += 1
    return imported


def _reset_sequences(dst_conn, tables: list[Table]) -> None:
    for table in tables:
        if "id" not in table.c or len(table.primary_key.columns) != 1:
            continue
        dst_conn.execute(
            text(
                f"SELECT setval(pg_get_serial_sequence('\"{table.name}\"', 'id'), "
                f'COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) FROM "{table.name}"'
            )
        )


def _broken_foreign_keys(dst_conn, tables: list[Table]) -> list[str]:
    problems = []
    for table in tables:
        for fk in table.foreign_keys:
            child, parent = fk.parent, fk.column
            n = dst_conn.execute(
                text(
                    f'SELECT count(*) FROM "{table.name}" c LEFT JOIN "{parent.table.name}" p '
                    f'ON c."{child.name}" = p."{parent.name}" '
                    f'WHERE c."{child.name}" IS NOT NULL AND p."{parent.name}" IS NULL'
                )
            ).scalar_one()
            if n:
                problems.append(f"{table.name}.{child.name} → {parent.table.name}: {n} referência(s) quebrada(s)")
    return problems


def migrate(source: Path, force: bool, echo: Echo = print) -> list[TableCount]:
    """Copia todas as tabelas do SQLite para o PostgreSQL, numa única transação."""
    target = _target_engine()
    src = _source_engine(source)
    tables = list(SQLModel.metadata.sorted_tables)
    source_tables = set(inspect(src).get_table_names())

    with target.connect() as conn:
        existing = set(inspect(conn).get_table_names())
        has_data = any(_count(conn, t) for t in tables if t.name in existing)
    if has_data:
        if not force:
            raise RuntimeError("O PostgreSQL já tem dados. Use --force para apagar tudo lá e migrar de novo.")
        echo("Apagando as tabelas do PostgreSQL (--force)…")
        SQLModel.metadata.drop_all(target)
    SQLModel.metadata.create_all(target)

    counts: list[TableCount] = []
    with src.connect() as src_conn, target.begin() as dst_conn:
        # sugestões podem apontar para sugestões criadas depois delas: as FKs são conferidas no fim
        dst_conn.execute(text("SET LOCAL session_replication_role = replica"))
        for table in tables:
            if table.name not in source_tables:
                continue
            source_columns = {c["name"] for c in inspect(src).get_columns(table.name)}
            echo(f"Copiando {table.name}…")
            _copy_table(src_conn, dst_conn, table, source_columns)
        if models.CarPhoto.__tablename__ not in source_tables:  # SQLite antigo; um backup já traz as fotos
            echo("Importando as fotos principais…")
            photos = _import_photos(dst_conn, echo)
            echo(f"  {photos} foto(s) importada(s)")
        _reset_sequences(dst_conn, tables)
        if problems := _broken_foreign_keys(dst_conn, tables):
            raise RuntimeError("Integridade quebrada, nada foi gravado:\n  " + "\n  ".join(problems))
        for table in tables:
            counts.append(
                TableCount(
                    table.name,
                    _count(src_conn, table) if table.name in source_tables else None,
                    _count(dst_conn, table),
                )
            )
    return counts


def create_readonly_user(name: str, password: str, echo: Echo = print) -> None:
    """Cria (ou atualiza a senha de) um usuário que só lê as tabelas do catálogo."""
    if not name.isidentifier():
        raise ValueError("Nome de usuário inválido.")
    target = _target_engine()
    pw = password.replace("'", "''")
    with target.begin() as conn:
        exists = conn.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :n"), {"n": name}).first()
        verb = "ALTER" if exists else "CREATE"
        conn.execute(text(f"{verb} ROLE {name} LOGIN PASSWORD '{pw}'"))
        db = conn.execute(text("SELECT current_database()")).scalar_one()
        conn.execute(text(f'GRANT CONNECT ON DATABASE "{db}" TO {name}'))
        grant_public_tables(conn, name)
    echo(f"Usuário {name} pronto, com leitura em: {', '.join(PUBLIC_TABLES)}.")


def grant_public_tables(conn, name: str) -> None:
    """Leitura só nas tabelas do catálogo (refeito depois de recriar as tabelas, como na restauração)."""
    if not name.isidentifier():
        raise ValueError("Nome de usuário inválido.")
    conn.execute(text(f"GRANT USAGE ON SCHEMA public TO {name}"))
    conn.execute(text(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {name}"))
    for table in PUBLIC_TABLES:
        conn.execute(text(f'GRANT SELECT ON "{table}" TO {name}'))


def settings_summary() -> str:
    s = get_settings()
    return get_engine().url.render_as_string(hide_password=True) + (f" · MEDIA_DIR={s.media_dir}" if s.media_dir else "")
