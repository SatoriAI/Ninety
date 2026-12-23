import threading
import time
import traceback
from collections.abc import Iterator
from datetime import datetime

import httpx2
import pytest
import uvicorn
from fastapi import FastAPI
from sqlalchemy import Engine, Enum, bindparam, make_url, text
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from server.api.app import create_app
from server.api.deps import SessionDep
from server.config.settings import Settings
from server.worker import clean_up

MARKER = "private-value"
STATEMENTS = {
    "not-null": text("INSERT INTO private_notes VALUES (:value, NULL)"),
    "unique": text("INSERT INTO private_notes VALUES (:value, 1), (:value, 2)"),
    # Checked by Postgres at the commit, after the route has returned.
    "unique-at-commit": text("INSERT INTO private_notes VALUES ('a', 1, :value), ('b', 2, :value)"),
    "bad-cast": text("SELECT CAST(:value AS int)"),
    "bad-json": text("SELECT CAST('[\"' || :value || '\\u0000\"]' AS jsonb)"),
    # Refused by SQLAlchemy before it is sent, in an error raised from one that has the value too.
    "outside-the-enum": text("SELECT :value").bindparams(
        bindparam("value", type_=Enum("a", validate_strings=True))
    ),
}


@pytest.fixture
def private_notes(database: Engine) -> Iterator[None]:
    with database.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE private_notes (title text CONSTRAINT one_title UNIQUE,"
                " length int NOT NULL, late text UNIQUE DEFERRABLE INITIALLY DEFERRED)"
            )
        )
    yield
    with database.begin() as connection:
        connection.execute(text("DROP TABLE private_notes"))


def ask_a_real_server(app: FastAPI, path: str) -> httpx2.Response:
    """The web server logs an error that escapes the app by itself, which a test client does not."""
    # Without a configuration of its own its records reach the root logger, where caplog listens.
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_config=None, access_log=False))
    thread = threading.Thread(target=server.run)
    thread.start()
    try:
        while not server.started:
            assert thread.is_alive()
            time.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        return httpx2.get(f"http://127.0.0.1:{port}{path}", trust_env=False)
    finally:
        server.should_exit = True
        thread.join()


@pytest.mark.usefixtures("private_notes")
@pytest.mark.parametrize("name", STATEMENTS)
def test_a_database_error_carries_no_value_into_a_log_or_a_response(
    app: FastAPI, caplog: pytest.LogCaptureFixture, name: str
) -> None:
    @app.get("/failing")
    def fail(session: SessionDep) -> None:
        session.execute(STATEMENTS[name], {"value": MARKER})

    response = ask_a_real_server(app, "/failing")
    assert response.status_code == 500
    assert "Exception in ASGI application" in caplog.text
    assert "SQLSTATE" in caplog.text
    assert MARKER not in caplog.text
    assert MARKER not in response.text


@pytest.mark.usefixtures("private_notes")
def test_a_database_error_names_its_code_and_constraint(app: FastAPI) -> None:
    expected = "UniqueViolation.*SQLSTATE 23505, constraint one_title"
    with app.state.sessions() as session, pytest.raises(IntegrityError, match=expected):
        session.execute(STATEMENTS["unique"], {"value": MARKER})


def test_an_error_in_the_clean_up_carries_no_value(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(session: Session, _: datetime) -> None:
        session.execute(STATEMENTS["bad-cast"], {"value": MARKER})

    monkeypatch.setattr(clean_up, "delete_expired_recordings", fail)
    with pytest.raises(DataError) as failure:
        clean_up.main()
    # What the interpreter prints for an error that ends the process.
    printed = "".join(traceback.format_exception(failure.value))
    assert "SQLSTATE 22P02" in printed
    assert MARKER not in printed


@pytest.mark.parametrize(
    ("port", "reason"), [(None, "password authentication failed"), (1, "port 1 failed")]
)
def test_a_failed_connection_says_where_and_why_without_the_password(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    port: int | None,
    reason: str,
) -> None:
    url = make_url(Settings().database_url.get_secret_value())
    url = url.set(password=MARKER, port=port or url.port)
    monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
    app = create_app()

    @app.get("/failing")
    def fail(session: SessionDep) -> None:
        session.execute(text("SELECT 1"))

    assert ask_a_real_server(app, "/failing").status_code == 500
    assert "connection to server at" in caplog.text
    assert reason in caplog.text
    assert MARKER not in caplog.text
