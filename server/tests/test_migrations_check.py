"""What `make migrations-check` runs."""

import pytest
from alembic import command
from alembic.config import Config

from server.tests.conftest import ALEMBIC_INI


@pytest.mark.usefixtures("database")
def test_the_models_and_the_migrations_agree() -> None:
    command.check(Config(ALEMBIC_INI))
