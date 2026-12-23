from pathlib import Path

import pytest
from sqlalchemy import URL, Engine, text

from server.config.settings import REPOSITORY_ROOT
from server.tests.conftest import database_name, empty_database


@pytest.fixture
def spare_name(database: Engine) -> str:
    return f"{database.url.database}_spare"


def exists(database: Engine, name: str) -> bool:
    query = text("SELECT 1 FROM pg_database WHERE datname = :name")
    with database.connect() as connection:
        return connection.scalar(query, {"name": name}) is not None


def test_two_checkouts_never_share_a_test_database() -> None:
    assert database_name("ninety", Path("/work/a")) != database_name("ninety", Path("/work/b"))


def test_a_checkout_has_the_same_test_database_in_every_run() -> None:
    # Written out, because a name that changes between processes is still equal within one.
    assert database_name("ninety", Path("/work/a")) == "ninety_test_d7f974724669"


def test_the_suite_runs_in_the_database_of_its_own_checkout(
    database: Engine, development_url: URL
) -> None:
    expected = database_name(str(development_url.database), REPOSITORY_ROOT)
    assert database.url.database == expected


def test_a_failed_run_leaves_no_database_behind(
    database: Engine, development_url: URL, spare_name: str
) -> None:
    with pytest.raises(RuntimeError), empty_database(development_url, spare_name):
        assert exists(database, spare_name)
        raise RuntimeError
    assert not exists(database, spare_name)


def test_the_development_database_does_not_have_to_exist(
    database: Engine, development_url: URL, spare_name: str
) -> None:
    absent = development_url.set(database=f"{spare_name}_absent")
    with empty_database(absent, spare_name):
        assert exists(database, spare_name)


def test_a_database_left_by_a_killed_run_is_replaced(development_url: URL, spare_name: str) -> None:
    with (
        empty_database(development_url, spare_name),
        empty_database(development_url, spare_name) as url,
    ):
        assert url.database == spare_name
