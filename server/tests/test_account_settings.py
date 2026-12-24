"""The switches of an account over HTTP."""

from collections.abc import Iterator

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete
from sqlalchemy.orm import Session

from server.domain.accounts.models import Account, SessionKind
from server.tests.accounts import add_account, add_token

PATH = "/api/v1/settings"
OFF = {"automatic": False, "mcp_writes": False, "paused": False}
ON = {"automatic": True, "mcp_writes": True, "paused": True}


@pytest.fixture(autouse=True)
def no_accounts_left(database: Engine) -> Iterator[None]:
    yield
    with Session(database) as session, session.begin():
        session.execute(delete(Account))


def signed_in(database: Engine, user: str = "user-1", kind: SessionKind = "user") -> dict[str, str]:
    with Session(database) as session, session.begin():
        token = add_token(session, add_account(session, user), kind)
    return {"authorization": f"Bearer {token}"}


def refusal(response: httpx2.Response) -> tuple[int, list[str], list[str]]:
    body = response.json()
    return response.status_code, body["codes"], sorted(body["fields"])


def test_every_switch_is_off_for_a_new_account(client: TestClient, database: Engine) -> None:
    read = client.get(PATH, headers=signed_in(database))
    assert (read.status_code, read.json()) == (200, OFF)


@pytest.mark.parametrize("switch", OFF)
def test_a_switch_that_is_turned_on_stays_on_and_turns_no_other(
    client: TestClient, database: Engine, switch: str
) -> None:
    headers = signed_in(database)
    changed = OFF | {switch: True}
    for wanted in (ON, changed):
        written = client.put(PATH, json=wanted, headers=headers)
        assert (written.status_code, written.json()) == (200, wanted)
    assert client.get(PATH, headers=headers).json() == changed


def test_the_switches_of_one_account_are_not_those_of_another(
    client: TestClient, database: Engine
) -> None:
    mine, other = signed_in(database, "user-1"), signed_in(database, "user-2")
    client.put(PATH, json=ON, headers=mine)
    assert client.get(PATH, headers=other).json() == OFF
    client.put(PATH, json=OFF, headers=other)
    assert client.get(PATH, headers=mine).json() == ON


def test_an_assistant_reads_the_switches_and_never_changes_them(
    client: TestClient, database: Engine
) -> None:
    headers = signed_in(database, kind="assistant")
    refused = client.put(PATH, json=ON, headers=headers)
    assert refusal(refused) == (403, ["assistant_not_allowed"], [])
    assert client.get(PATH, headers=headers).json() == OFF


def test_without_a_session_nothing_is_read_or_changed(client: TestClient) -> None:
    for response in (client.get(PATH), client.put(PATH, json=ON)):
        assert refusal(response) == (401, ["unauthorized"], [])


def test_no_cache_keeps_the_switches(client: TestClient, database: Engine) -> None:
    headers = signed_in(database)
    for response in (client.get(PATH, headers=headers), client.put(PATH, json=ON, headers=headers)):
        assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("value", ["on", "true", 1, None])
def test_only_true_turns_a_switch_on(client: TestClient, database: Engine, value: object) -> None:
    refused = client.put(PATH, json=ON | {"mcp_writes": value}, headers=signed_in(database))
    assert refusal(refused) == (422, ["invalid_request"], ["mcp_writes"])


def test_the_switches_are_sent_whole(client: TestClient, database: Engine) -> None:
    refused = client.put(PATH, json={"automatic": True}, headers=signed_in(database))
    assert refusal(refused) == (422, ["invalid_request"], ["mcp_writes", "paused"])


def test_a_body_over_the_limit_is_refused(client: TestClient, database: Engine) -> None:
    refused = client.put(PATH, json=ON | {"more": "x" * 9000}, headers=signed_in(database))
    assert refused.status_code == 413
