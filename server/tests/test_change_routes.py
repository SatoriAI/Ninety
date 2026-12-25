"""Accepting and the change log over HTTP. What accepting does is in `test_accepting.py`; here is
what a client is answered."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from sqlalchemy import Engine, delete
from sqlalchemy.orm import Session

from server.api.routes import proposals as proposal_routes
from server.domain.accounts.models import Account
from server.domain.changes.accepting import NotAccepted
from server.domain.settings.switches import Switches, replace_switches
from server.hevy.errors import HevyUnavailable
from server.hevy.local_stub import LocalHevy
from server.tests.test_hevy_access import SEALER, ScriptedHevy, attach
from server.tests.test_program_routes import LIFTS, Json
from server.tests.test_proposal_routes import (
    BENCH,
    DEMO,
    NOT_FOUND,
    PROGRAM,
    PROPOSALS,
    SQUAT,
    Caller,
    refusal,
)

CHANGES = "/api/v1/changes"
SESSION = "/api/v1/session"


@pytest.fixture
def accounts(app: FastAPI, database: Engine) -> Iterator[list[Caller]]:
    """Two accounts that are connected to Hevy, and have no program."""
    app.state.hevy_door = replace(app.state.hevy_door, oauth=ScriptedHevy(), sealer=SEALER)
    until = datetime.now(UTC) + timedelta(days=1)
    with Session(database) as session, session.begin():
        ids = [attach(session, "old", until, user) for user in ("user-1", "user-2")]
    yield [Caller(app, database, account, "user") for account in ids]
    app.state.sessions.kw["bind"].dispose()
    with Session(database) as session, session.begin():
        session.execute(delete(Account))


@pytest.fixture
def user(accounts: list[Caller]) -> Caller:
    return accounts[0]


def accept(caller: Caller, proposal: Json) -> Json:
    response = caller.post(f"{PROPOSALS}/{proposal['id']}/accept")
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    answer: Json = response.json()
    return answer


def test_an_accepted_program_is_read_everywhere_as_written(user: Caller) -> None:
    assert user.read(SESSION)["program"] is None
    proposal = user.propose(PROGRAM, DEMO)
    accepted = accept(user, proposal)
    assert (accepted["status"], accepted["effect"]) == ("applied", proposal["effect"])
    assert accepted["change_id"] is not None
    assert user.read(f"{PROPOSALS}/{proposal['id']}") == accepted
    assert user.read(PROPOSALS)["items"] == [accepted]
    change = user.read(f"{CHANGES}/{accepted['change_id']}")
    assert user.read(CHANGES) == {"items": [change], "next_cursor": None}
    routines = change.pop("routines")
    created_at, written_at = change.pop("created_at"), {one.pop("written_at") for one in routines}
    assert change == {
        "id": accepted["change_id"],
        "kind": "program",
        "applied_by": "user",
        "proposal_id": proposal["id"],
        "workout_id": None,
        "effect": proposal["effect"],
        "undoes": None,
        "undone_by": None,
        "can_undo": False,
    }
    result: Json = {"hevy": "written", "failure": None, "created": True, "differed": False}
    assert routines == [{"session": lift} | result for lift in LIFTS]
    assert min(written_at) >= created_at
    program = user.read(PROGRAM)
    assert [(one["hevy"], one["change_id"]) for one in program["routines"]] == [
        ("written", accepted["change_id"])
    ] * 4
    assert user.read(SESSION)["program"] == "531"


def test_a_routine_that_waits_says_nothing_it_does_not_know_yet(
    user: Caller, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    accept(user, user.propose(PROGRAM, DEMO))
    local = app.state.hevy_door.gate(app.state.sessions, user.account)._writes

    def silent(*_: object) -> None:
        raise HevyUnavailable("no answer")

    monkeypatch.setattr(local, "update_routine", silent)
    proposal = user.propose(f"{SQUAT}/skip")
    accepted = accept(user, proposal)
    [waiting] = user.read(f"{CHANGES}/{accepted['change_id']}")["routines"]
    assert waiting == {
        "session": "squat",
        "hevy": "pending",
        "failure": None,
        "written_at": None,
        "created": None,
        "differed": None,
    }
    monkeypatch.undo()
    assert accept(user, proposal)["change_id"] == accepted["change_id"]
    [written] = user.read(f"{CHANGES}/{accepted['change_id']}")["routines"]
    assert (written["hevy"], written["created"], written["differed"]) == ("written", False, False)


REASONS = {
    NotAccepted.NOT_FOUND: (404, "not_found"),
    NotAccepted.MCP_WRITES_OFF: (403, "mcp_writes_off"),
    NotAccepted.REJECTED: (409, "proposal_rejected"),
    NotAccepted.STALE: (409, "proposal_stale"),
    NotAccepted.HEVY_NOT_CONNECTED: (403, "hevy_not_connected"),
    NotAccepted.HEVY_UNAVAILABLE: (503, "hevy_unavailable"),
}


# Only Ninety itself gets the one that is left out, and no request accepts as Ninety.
@pytest.mark.parametrize(
    "reason", [one for one in NotAccepted if one is not NotAccepted.NOT_BY_NINETY]
)
def test_each_reason_not_to_accept_has_its_own_code(
    user: Caller, monkeypatch: pytest.MonkeyPatch, reason: NotAccepted
) -> None:
    monkeypatch.setattr(proposal_routes, "accept", lambda *_: reason)
    status, code = REASONS[reason]
    assert refusal(user.post(f"{PROPOSALS}/1/accept")) == (status, [code], [])


def test_an_assistant_accepts_as_itself_once_the_user_allows_it(user: Caller) -> None:
    proposal = user.propose(PROGRAM, DEMO)
    assistant = user.assistant()
    path = f"{PROPOSALS}/{proposal['id']}/accept"
    assert refusal(assistant.post(path)) == (403, ["mcp_writes_off"], [])
    with Session(user.database) as session, session.begin():
        replace_switches(session, user.account, Switches(mcp_writes=True))
    accepted = accept(assistant, proposal)
    assert user.read(f"{CHANGES}/{accepted['change_id']}")["applied_by"] == "assistant"


def test_nobody_accepts_or_reads_what_is_somebody_elses(accounts: list[Caller]) -> None:
    mine, theirs = accounts
    proposal = theirs.propose(PROGRAM, DEMO)
    assert refusal(mine.post(f"{PROPOSALS}/{proposal['id']}/accept")) == NOT_FOUND
    change = accept(theirs, proposal)["change_id"]
    assert refusal(mine.get(f"{CHANGES}/{change}")) == NOT_FOUND
    assert mine.read(CHANGES)["items"] == []
    assert mine.read(SESSION)["program"] is None


@pytest.mark.parametrize("wrong", ["x", "0", "-1", "9" * 19, "%00"])
def test_what_is_no_id_is_not_found(user: Caller, wrong: str) -> None:
    assert refusal(user.post(f"{PROPOSALS}/{wrong}/accept")) == NOT_FOUND
    assert refusal(user.get(f"{CHANGES}/{wrong}")) == NOT_FOUND


def test_the_log_is_read_newest_first_page_by_page(user: Caller) -> None:
    accept(user, user.propose(PROGRAM, DEMO))
    for lift in (SQUAT, BENCH):
        accept(user, user.propose(f"{lift}/skip"))
    first = user.read(CHANGES, limit=2)
    assert [one["effect"]["routines"][0]["session"] for one in first["items"]] == [
        "bench_press",
        "squat",
    ]
    assert [one["can_undo"] for one in first["items"]] == [True, False]
    rest = user.read(CHANGES, limit=2, cursor=first["next_cursor"])
    assert [one["kind"] for one in rest["items"]] == ["program"]
    assert rest["next_cursor"] is None
    assert refusal(user.get(CHANGES, cursor="x")) == (422, ["invalid_request"], ["cursor"])


def test_a_local_run_keeps_the_routines_of_each_account_apart() -> None:
    local = LocalHevy()
    assert local.side_of(1) is local.side_of(1)
    assert local.side_of(1).account is not local.side_of(2).account
