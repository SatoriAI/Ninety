from collections.abc import Iterator

import pytest
from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import InvalidRequestError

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


def test_a_background_task_cannot_use_the_session_of_its_request(app: FastAPI) -> None:
    @app.post("/late-task")
    def add_note_late(session: SessionDep, tasks: BackgroundTasks) -> None:
        tasks.add_task(session.execute, text("INSERT INTO notes VALUES (1)"))

    with pytest.raises(InvalidRequestError, match="permanently closed"):
        TestClient(app).post("/late-task")
    assert app.state.sessions.kw["bind"].pool.checkedout() == 0


def test_a_streaming_response_cannot_use_the_session_of_its_request(app: FastAPI) -> None:
    @app.get("/late-stream")
    def stream_notes(session: SessionDep) -> StreamingResponse:
        def rows() -> Iterator[str]:
            yield str(session.scalar(text("SELECT 1")))

        return StreamingResponse(rows())

    with pytest.raises(InvalidRequestError, match="permanently closed"):
        TestClient(app).get("/late-stream")
    assert app.state.sessions.kw["bind"].pool.checkedout() == 0
