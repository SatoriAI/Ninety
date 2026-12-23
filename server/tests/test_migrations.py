from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, text

from server.tests.conftest import ALEMBIC_INI


def test_the_migrations_apply_to_an_empty_database(database: Engine) -> None:
    head = ScriptDirectory.from_config(Config(ALEMBIC_INI)).get_current_head()
    with database.connect() as connection:
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == head
