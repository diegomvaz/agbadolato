"""Engine (PostgreSQL via DATABASE_URL ou SQLite em WAL) e sessões."""

from collections.abc import Iterator

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from app.config import get_settings

_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        settings = get_settings()
        if settings.database_url:
            # pool_pre_ping: o banco pode ser remoto (VPS) e derrubar conexões ociosas
            _engine = create_engine(settings.database_url, pool_pre_ping=True, pool_recycle=1800)
            return _engine
        path = settings.db_file
        path.parent.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(
            f"sqlite:///{path}", connect_args={"check_same_thread": False, "timeout": 30}
        )

        # web e worker escrevem no mesmo banco
        @event.listens_for(_engine, "connect")
        def _pragmas(dbapi_conn, _record) -> None:
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

    return _engine


def init_db() -> None:
    from app import models  # noqa: F401 — registra as tabelas

    if get_settings().public_mode:
        return  # o app público conecta com um usuário só de leitura

    SQLModel.metadata.create_all(get_engine())


def new_session() -> Session:
    return Session(get_engine())


def get_session() -> Iterator[Session]:
    """Dependência do FastAPI."""
    with new_session() as session:
        yield session
