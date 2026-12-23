from collections.abc import Iterator

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import DBAPIError

from server.api.deps import SessionDep


@pytest.fixture(autouse=True)
def notes(app: FastAPI, database: Engine) -> Iterator[None]:
    @app.post("/notes")
    def add_note(session: SessionDep, refuse: bool = False) -> None:
        session.execute(text("INSERT INTO notes VALUES (1)"))
        if refuse:
            raise HTTPException(409)

    with database.begin() as connection:
        connection.execute(text("CREATE TABLE notes (id int)"))
    yield
    with database.begin() as connection:
        connection.execute(text("DROP TABLE notes"))


def count_notes(database: Engine) -> int:
    with database.connect() as connection:
        return len(connection.execute(text("SELECT id FROM notes")).all())


def test_what_a_route_wrote_is_kept_when_it_returns(client: TestClient, database: Engine) -> None:
    assert client.post("/notes").status_code == 200
    assert count_notes(database) == 1


def test_what_a_route_wrote_is_undone_when_it_refuses(client: TestClient, database: Engine) -> None:
    assert client.post("/notes?refuse=true").status_code == 409
    assert count_notes(database) == 0


def test_a_failed_commit_is_never_answered_as_a_success(app: FastAPI, client: TestClient) -> None:
    @event.listens_for(app.state.sessions, "before_commit")
    def fail(_: object) -> None:
        raise RuntimeError

    assert client.post("/notes").status_code == 500


def test_a_request_after_a_database_restart_gets_a_live_connection(
    client: TestClient, database: Engine
) -> None:
    client.post("/notes")
    others = "datname = current_database() AND pid <> pg_backend_pid()"
    with database.connect() as connection:
        connection.execute(
            text(f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE {others}")
        )
    assert client.post("/notes").status_code == 200


def test_a_database_error_does_not_repeat_the_values_it_was_given(app: FastAPI) -> None:
    query = text("SELECT CAST(:value AS text), 1 / 0")
    with app.state.sessions() as session, pytest.raises(DBAPIError) as failure:
        session.execute(query, {"value": "private-value"})
    assert "private-value" not in str(failure.value)
