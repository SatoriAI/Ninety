from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import URL, Engine, NullPool, create_engine, make_url, text

from server.api.app import create_app
from server.config.settings import REPOSITORY_ROOT, Settings

ALEMBIC_INI = Path(__file__).parents[1] / "alembic.ini"


def database_name(development: str, checkout: Path) -> str:
    """Worktrees share one Postgres, so each checkout has a test database of its own."""
    return f"{development}_test_{sha256(str(checkout).encode()).hexdigest()[:12]}"


@contextmanager
def empty_database(development: URL, name: str) -> Iterator[URL]:
    # Dropped before as well as after: a killed run never reaches the second drop.
    drop = text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
    # Through `postgres`, so the development database can be in any state, or missing.
    maintenance = development.set(database="postgres")
    server = create_engine(maintenance, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with server.connect() as connection:
        connection.execute(drop)
        connection.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        yield development.set(database=name)
    finally:
        with server.connect() as connection:
            connection.execute(drop)


@pytest.fixture(scope="session")
def development_url() -> URL:
    return make_url(Settings().database_url.get_secret_value())


@pytest.fixture(scope="session", autouse=True)
def database(development_url: URL) -> Iterator[Engine]:
    """A freshly migrated database of the tests' own, beside the development one."""
    name = database_name(str(development_url.database), REPOSITORY_ROOT)
    with empty_database(development_url, name) as url, pytest.MonkeyPatch.context() as patch:
        patch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        command.upgrade(Config(ALEMBIC_INI), "head")
        engine = create_engine(url)
        yield engine
        engine.dispose()


@pytest.fixture
def app() -> FastAPI:
    return create_app()


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app, raise_server_exceptions=False)
