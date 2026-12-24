"""What `make migrations-check` runs."""

import subprocess
import sys

import pytest

from server.config.settings import REPOSITORY_ROOT
from server.tests.conftest import ALEMBIC_INI


@pytest.mark.usefixtures("database")
def test_the_models_and_the_migrations_agree() -> None:
    # A process of its own: this one has imported the app, and with it models that `env.py` forgot.
    check = [sys.executable, "-m", "alembic", "-c", str(ALEMBIC_INI), "check"]
    checked = subprocess.run(check, cwd=REPOSITORY_ROOT, capture_output=True, text=True)
    assert checked.returncode == 0, checked.stdout + checked.stderr
