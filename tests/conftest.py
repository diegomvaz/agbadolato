"""Testes da API do admin contra um PostgreSQL DE TESTE (nunca o de produção).

Rode com a URL de um banco descartável, por exemplo um container restaurado de um backup:

    docker run -d --rm --name agb-test -e POSTGRES_DB=agbadolato -e POSTGRES_USER=agbadolato \
        -e POSTGRES_PASSWORD=teste -p 127.0.0.1:5433:5432 postgres:17
    TEST_DATABASE_URL=postgresql+psycopg://agbadolato:teste@127.0.0.1:5433/agbadolato uv run pytest

Sem TEST_DATABASE_URL, os testes são pulados. A URL precisa ser local e diferente da do .env.
"""

import os
from urllib.parse import urlparse

import pytest
from dotenv import dotenv_values

TEST_URL = os.environ.get("TEST_DATABASE_URL", "")


def _check_url() -> str | None:
    if not TEST_URL:
        return "defina TEST_DATABASE_URL com um banco de teste"
    if TEST_URL == (dotenv_values(".env").get("DATABASE_URL") or ""):
        return "TEST_DATABASE_URL é o banco do .env (produção); use um banco descartável"
    if urlparse(TEST_URL.replace("+psycopg", "")).hostname not in ("127.0.0.1", "localhost"):
        return "TEST_DATABASE_URL precisa ser um banco local"
    return None


SKIP_REASON = _check_url()
if SKIP_REASON is None:
    # antes de qualquer import do app: as settings são lidas uma vez (lru_cache)
    os.environ["DATABASE_URL"] = TEST_URL
    os.environ["PUBLIC_MODE"] = "false"
    os.environ["YTDLP_COOKIES_BROWSER"] = ""


def pytest_collection_modifyitems(items):
    if SKIP_REASON:
        for item in items:
            item.add_marker(pytest.mark.skip(reason=SKIP_REASON))


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


@pytest.fixture
def session():
    from app.db import new_session

    with new_session() as s:
        yield s
