"""Who is asking, for a route that waits for Hevy. No such route takes `SessionDep` as well."""

from collections.abc import Iterator
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import APIRouter, FastAPI, Request
from fastapi.dependencies.models import Dependant
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, select, update
from sqlalchemy.orm import Session

from server.api import deps
from server.api.deps import CurrentCaller, CurrentSession, SessionFactoryDep, UserCaller
from server.domain.accounts.models import Account, AccountSession, SessionKind
from server.domain.accounts.sessions import end_all_sessions
from server.tests.accounts import add_account, add_token


@pytest.fixture
def account_id(app: FastAPI, database: Engine) -> Iterator[int]:
    @app.get("/caller")
    def read_caller(
        request: Request, caller: CurrentCaller, sessions: SessionFactoryDep
    ) -> dict[str, object]:
        return asdict(caller) | {
            "counted_as": request.state.account_id,
            # An open transaction would have one.
            "connections": sessions.kw["bind"].pool.checkedout(),
        }

    @app.get("/user")
    def read_user(caller: UserCaller) -> int:
        return caller.account_id

    with Session(database) as session, session.begin():
        created = add_account(session)
    yield created
    app.state.sessions.kw["bind"].dispose()
    with Session(database) as session, session.begin():
        session.execute(delete(Account))


def bearer(database: Engine, account_id: int, kind: SessionKind = "user") -> dict[str, str]:
    with Session(database) as session, session.begin():
        return {"authorization": f"Bearer {add_token(session, account_id, kind)}"}


@pytest.mark.parametrize("kind", ["user", "assistant"])
def test_a_route_that_waits_for_hevy_learns_who_asks_and_holds_no_connection(
    client: TestClient, database: Engine, account_id: int, kind: SessionKind
) -> None:
    headers = bearer(database, account_id, kind)
    with Session(database) as session:
        session_id = session.scalars(select(AccountSession.id)).one()
    assert client.get("/caller", headers=headers).json() == {
        "account_id": account_id,
        "session_id": session_id,
        "kind": kind,
        "counted_as": account_id,
        "connections": 0,
    }


@pytest.mark.parametrize("state", ["missing", "made up", "expired", "ended"])
def test_without_a_session_such_a_route_answers_401(
    client: TestClient, database: Engine, account_id: int, state: str
) -> None:
    headers = {} if state == "missing" else bearer(database, account_id)
    with Session(database) as session, session.begin():
        if state == "made up":
            headers = {"authorization": "Bearer made-up"}
        elif state == "expired":
            past = datetime.now(UTC) - timedelta(seconds=1)
            session.execute(update(AccountSession).values(expires_at=past))
        elif state == "ended":
            end_all_sessions(session, account_id)
    for path in ("/caller", "/user"):
        response = client.get(path, headers=headers)
        assert (response.status_code, response.json()["codes"]) == (401, ["unauthorized"])
        assert response.headers["www-authenticate"] == "Bearer"


def test_such_a_route_can_refuse_assistants(
    client: TestClient, database: Engine, account_id: int
) -> None:
    refused = client.get("/user", headers=bearer(database, account_id, "assistant"))
    assert (refused.status_code, refused.json()["codes"]) == (403, ["assistant_not_allowed"])
    assert client.get("/user", headers=bearer(database, account_id)).json() == account_id


def dependencies(dependant: Dependant | None) -> set[object]:
    if dependant is None:
        return set()
    found: set[object] = {dependant.call}
    return found.union(*(dependencies(each) for each in dependant.dependencies))


def taking_both(app: FastAPI) -> list[object]:
    return [
        route.path
        for route in iter_route_contexts(app.routes)
        # The pages of a local run have none.
        if {deps.admit_transaction, deps.admit_hevy_call}
        <= dependencies(getattr(route, "dependant", None))
    ]


def test_no_route_takes_both_a_session_and_the_session_factory(app: FastAPI) -> None:
    assert taking_both(app) == [], (
        "A route that waits for Hevy takes SessionFactoryDep and CurrentCaller or UserCaller, and"
        " nothing built on SessionDep (CurrentSession, UserSession, AccountRowsDep): its"
        " transaction would stay open while Hevy answers. See docs/CONVENTIONS.md"
    )


def test_a_route_that_takes_both_is_found_in_a_router_too(app: FastAPI) -> None:
    router = APIRouter()

    @router.get("/both")
    def wait_for_hevy(current: CurrentSession, sessions: SessionFactoryDep) -> None: ...

    app.include_router(router)
    assert taking_both(app) == ["/both"]
