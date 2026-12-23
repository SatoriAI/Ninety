import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import URL, Engine, create_engine, inspect, text

from server.tests.conftest import ALEMBIC_INI, empty_database


def test_the_migrations_apply_to_an_empty_database(database: Engine) -> None:
    head = ScriptDirectory.from_config(Config(ALEMBIC_INI)).get_current_head()
    with database.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == head


def test_every_migration_can_be_undone(
    database: Engine, development_url: URL, monkeypatch: pytest.MonkeyPatch
) -> None:
    with empty_database(development_url, f"{database.url.database}_undone") as url:
        monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        command.upgrade(Config(ALEMBIC_INI), "head")
        command.downgrade(Config(ALEMBIC_INI), "base")
        assert inspect(create_engine(url)).get_table_names() == ["alembic_version"]
