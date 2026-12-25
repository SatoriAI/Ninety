import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import URL, Engine, create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.assistant_grants import find_access
from server.domain.accounts.secret_values import digest
from server.domain.proposals.calculating import Skip
from server.hevy.errors import HevyError
from server.tests.accounts import NOW, add_account, add_token
from server.tests.conftest import ALEMBIC_INI, empty_database
from server.tests.test_accepting import DEMO, SQUAT, World
from server.tests.test_assistants import RESOURCE, approved, connected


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


def test_the_changes_can_be_taken_away_after_an_acceptance_and_come_back(
    database: Engine, development_url: URL, monkeypatch: pytest.MonkeyPatch
) -> None:
    with empty_database(development_url, f"{database.url.database}_changes") as url:
        monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        command.upgrade(Config(ALEMBIC_INI), "head")
        engine = create_engine(url)
        world = World(sessionmaker(engine)).with_program()
        assert world.accept(world.propose(Skip(SQUAT))) is None
        command.downgrade(Config(ALEMBIC_INI), "0006")
        command.upgrade(Config(ALEMBIC_INI), "head")
        # The program went with the log of what made it, and another can be started.
        with world.sessions() as session:
            assert session.scalar(text("SELECT count(*) FROM program_routines")) == 0
            assert session.scalar(text("SELECT count(*) FROM proposals")) == 2
        assert world.accept(world.propose(DEMO)) is None
        assert set(world.ours()) == {"Overhead press", "Deadlift", "Bench press", "Squat"}
        engine.dispose()


def test_what_changes_replaced_is_taken_over_as_what_they_found(
    database: Engine, development_url: URL, monkeypatch: pytest.MonkeyPatch
) -> None:
    with empty_database(development_url, f"{database.url.database}_found") as url:
        monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        command.upgrade(Config(ALEMBIC_INI), "head")
        engine = create_engine(url)
        world = World(sessionmaker(engine)).with_program()
        squat = world.ours()["Squat"].model_dump(mode="json")
        skipped = world.propose(Skip(SQUAT))
        assert world.accept(skipped) is None
        command.downgrade(Config(ALEMBIC_INI), "0007")
        command.upgrade(Config(ALEMBIC_INI), "head")
        [entry] = world.results(skipped).values()
        assert entry.held_before == entry.replaced == squat
        first = world.results(world.first_proposal()).values()
        assert {entry.held_before for entry in first} == {None}
        engine.dispose()


def test_a_change_from_before_is_taken_for_one_that_may_have_written(
    database: Engine, development_url: URL, monkeypatch: pytest.MonkeyPatch
) -> None:
    with empty_database(development_url, f"{database.url.database}_sent") as url:
        monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        command.upgrade(Config(ALEMBIC_INI), "head")
        engine = create_engine(url)
        world = World(sessionmaker(engine))
        program = world.propose(DEMO)
        # The routine of the third lift is read and refused, and that of the last one is not read.
        world.writes.fail_at[5] = ("before", HevyError("refused"))
        world.writes.fail_at[6] = ("before", HevyError("refused"))
        world.accept(program)
        assert not world.results(program)["squat"].may_have_written
        with world.sessions.begin() as session:
            session.execute(
                text(
                    "UPDATE change_routines SET read_at = NULL, differed = NULL"
                    " WHERE session = 'squat'"
                )
            )
        command.downgrade(Config(ALEMBIC_INI), "0008")
        command.upgrade(Config(ALEMBIC_INI), "head")
        known = {slug: one.may_have_written for slug, one in world.results(program).items()}
        assert known == {
            "overhead_press": True,
            "deadlift": True,
            "bench_press": True,
            "squat": False,
        }
        engine.dispose()


def test_an_older_version_calls_the_newer_failures_by_the_names_it_knows(
    database: Engine, development_url: URL, monkeypatch: pytest.MonkeyPatch
) -> None:
    with empty_database(development_url, f"{database.url.database}_failures") as url:
        monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        command.upgrade(Config(ALEMBIC_INI), "head")
        engine = create_engine(url)
        world = World(sessionmaker(engine)).with_program()
        failures = {
            "overhead_press": "taken_over",
            "deadlift": "not_written_by_ninety",
            "bench_press": "hevy_routine_limit",
        }
        reads = {"change_routines": ", written_at = NULL, created = NULL", "program_routines": ""}
        with world.sessions.begin() as session:
            for table, emptied in reads.items():
                for slug, failure in failures.items():
                    session.execute(
                        text(
                            f"UPDATE {table} SET hevy = 'failed', failure = :failure{emptied}"
                            " WHERE session = :slug"
                        ),
                        {"slug": slug, "failure": failure},
                    )
        command.downgrade(Config(ALEMBIC_INI), "0010")
        with world.sessions() as session:
            for table in reads:
                rows = session.execute(text(f"SELECT session, failure FROM {table}"))
                assert dict(rows.tuples().all()) == {
                    "overhead_press": "hevy_unavailable",
                    "deadlift": "hevy_refused",
                    "bench_press": "hevy_routine_limit",
                    "squat": None,
                }
        engine.dispose()


def test_the_grants_can_be_taken_away_and_take_the_tokens_for_mcp_with_them(
    database: Engine, development_url: URL, monkeypatch: pytest.MonkeyPatch
) -> None:
    with empty_database(development_url, f"{database.url.database}_grants") as url:
        monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        command.upgrade(Config(ALEMBIC_INI), "head")
        engine = create_engine(url)
        sessions = sessionmaker(engine)
        with sessions.begin() as session:
            account = add_account(session)
            kept = {digest(add_token(session, account, kind)) for kind in ("user", "assistant")}
        token = connected(sessions, account)
        approved(sessions, account)
        command.downgrade(Config(ALEMBIC_INI), "0011")
        # Without the binding the assistant's token would be a session of the REST API.
        with sessions() as session:
            left = session.scalars(text("SELECT token_digest FROM sessions")).all()
        # The user's and an assistant's that was never bound stay.
        assert set(left) == kept and digest(token) not in left
        command.upgrade(Config(ALEMBIC_INI), "head")
        with sessions() as session:
            assert session.scalar(text("SELECT count(*) FROM assistant_grants")) == 0
            assert session.scalars(text("SELECT grant_id FROM sessions")).all() == [None, None]
        assert find_access_of(sessions, connected(sessions, account)) == account
        engine.dispose()


def find_access_of(sessions: sessionmaker[Session], token: str) -> int | None:
    with sessions() as session:
        found = find_access(session, token, RESOURCE, NOW)
        return None if found is None else found.account_id
