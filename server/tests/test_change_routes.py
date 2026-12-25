"""Accepting and the change log over HTTP. What accepting does is in `test_accepting.py`; here is
what a client is answered."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from types import ModuleType

import pytest
from fastapi import FastAPI
from sqlalchemy import Engine, delete
from sqlalchemy.orm import Session

from server.api.routes import changes as change_routes
from server.api.routes import proposals as proposal_routes
from server.domain.accounts.models import Account
from server.domain.changes.accepting import Clock, NotAccepted, apply
from server.domain.changes.models import Actor
from server.domain.changes.undoing import NotUndone
from server.domain.hevy_routines.gate import WriteGate
from server.domain.settings.switches import Switches, replace_switches
from server.hevy.errors import HevyError, HevyRoutineLimit, HevyUnavailable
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
    NotAccepted.FOR_THE_USER: (403, "assistant_not_allowed"),
    NotAccepted.REJECTED: (409, "proposal_rejected"),
    NotAccepted.STALE: (409, "proposal_stale"),
    NotAccepted.HEVY_NOT_CONNECTED: (403, "hevy_not_connected"),
    NotAccepted.HEVY_UNAVAILABLE: (503, "hevy_unavailable"),
    NotAccepted.WORKOUTS_UNJUDGED: (503, "hevy_unavailable"),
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


WHY_NOT_UNDONE = {
    NotUndone.NOT_FOUND: (404, "not_found"),
    NotUndone.MCP_WRITES_OFF: (403, "mcp_writes_off"),
    NotUndone.FOR_THE_USER: (403, "assistant_not_allowed"),
    NotUndone.NOT_UNDOABLE: (409, "change_not_undoable"),
    NotUndone.HEVY_NOT_CONNECTED: (403, "hevy_not_connected"),
    NotUndone.HEVY_UNAVAILABLE: (503, "hevy_unavailable"),
    NotUndone.WORKOUTS_UNJUDGED: (503, "hevy_unavailable"),
}


@pytest.mark.parametrize("reason", NotUndone)
def test_each_reason_not_to_undo_has_its_own_code(
    user: Caller, monkeypatch: pytest.MonkeyPatch, reason: NotUndone
) -> None:
    monkeypatch.setattr(change_routes, "undo", lambda *_: reason)
    status, code = WHY_NOT_UNDONE[reason]
    assert refusal(user.post(f"{CHANGES}/1/undo")) == (status, [code], [])


@pytest.mark.parametrize(
    ("routes", "operation", "reason"),
    [
        (proposal_routes, "accept", NotAccepted.WORKOUTS_UNJUDGED),
        (change_routes, "undo", NotUndone.WORKOUTS_UNJUDGED),
    ],
)
def test_after_judging_workouts_a_503_does_not_say_that_nothing_was_changed(
    user: Caller,
    monkeypatch: pytest.MonkeyPatch,
    routes: ModuleType,
    operation: str,
    reason: NotAccepted | NotUndone,
) -> None:
    monkeypatch.setattr(routes, operation, lambda *_: reason)
    path = PROPOSALS if operation == "accept" else CHANGES
    detail = user.post(f"{path}/1/{operation}").json()["detail"]
    assert "Nothing was changed" not in detail
    assert "The program and the routines were not changed. Try again later." in detail


def test_an_undo_is_a_change_that_is_read_like_the_others(user: Caller) -> None:
    accept(user, user.propose(PROGRAM, DEMO))
    before = user.read(PROGRAM)
    skipped = accept(user, user.propose(f"{SQUAT}/skip"))
    undone = user.read(f"{CHANGES}/{skipped['change_id']}")
    assert undone["can_undo"]
    response = user.post(f"{CHANGES}/{undone['id']}/undo")
    assert (response.status_code, response.headers["cache-control"]) == (201, "no-store")
    undo = response.json()
    assert user.post(f"{CHANGES}/{undone['id']}/undo").json() == undo
    items = user.read(CHANGES)["items"]
    assert items[0] == undo
    assert (items[1]["undone_by"], items[1]["can_undo"]) == (undo["id"], False)
    named = ("kind", "applied_by", "proposal_id", "undoes", "undone_by", "can_undo")
    assert [undo[name] for name in named] == ["undo", "user", None, undone["id"], None, False]
    [track], [routine] = undo["effect"]["tracks"], undo["effect"]["routines"]
    assert (track["before"]["week"], track["after"]["week"]) == (2, 1)
    [was] = undone["effect"]["routines"]
    assert (routine["before"], routine["after"]) == (was["after"], was["before"])
    [written] = undo["routines"]
    assert (written["hevy"], written["created"]) == ("written", False)
    after = user.read(PROGRAM)
    assert after["tracks"] == before["tracks"]
    assert after["routines"][3]["change_id"] == undo["id"]


def test_whether_a_routine_is_replaced_is_what_ninety_knows_and_then_what_the_write_found(
    user: Caller, app: FastAPI
) -> None:
    accept(user, user.propose(PROGRAM, DEMO))
    hevy = app.state.hevy_door.gate(app.state.sessions, user.account)._writes.account

    def replaces(answer: Json) -> bool:
        [routine] = answer["effect"]["routines"]
        assert routine["before"] is not None
        there: bool = routine["replaces"]
        return there

    proposal = user.propose(f"{SQUAT}/skip")
    assert replaces(proposal)
    [squat] = [one for one in hevy.stored_routines if one.title == "Squat"]
    hevy.stored_routines.remove(squat)
    assert replaces(user.read(f"{PROPOSALS}/{proposal['id']}"))
    accepted = accept(user, proposal)
    change = user.read(f"{CHANGES}/{accepted['change_id']}")
    assert change["routines"][0]["created"]
    # The routine that was created is there now, and was not when the change came.
    assert not replaces(accepted) and not replaces(change)
    assert replaces(user.propose(f"{SQUAT}/skip"))


def test_a_routine_whose_content_never_arrived_is_replaced_although_nothing_was_there_before(
    user: Caller, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    writes = app.state.hevy_door.gate(app.state.sessions, user.account)._writes

    def refuse(*_: object) -> None:
        raise HevyError("Hevy refused a write with 400")

    monkeypatch.setattr(writes, "update_routine", refuse)
    accept(user, user.propose(PROGRAM, DEMO))
    [routine] = user.propose(f"{SQUAT}/skip")["effect"]["routines"]
    assert (routine["before"], routine["replaces"]) == (None, True)


def test_nothing_is_replaced_where_the_routine_was_refused_or_is_another_accounts(
    accounts: list[Caller], app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    mine, theirs = accounts
    accept(theirs, theirs.propose(PROGRAM, DEMO))
    proposal = mine.propose(PROGRAM, DEMO)
    assert [one["replaces"] for one in proposal["effect"]["routines"]] == [False] * 4

    def refuse(*_: object) -> None:
        raise HevyRoutineLimit("full")

    writes = app.state.hevy_door.gate(app.state.sessions, mine.account)._writes
    monkeypatch.setattr(writes, "create_routine", refuse)
    accept(mine, proposal)
    [routine] = mine.propose(f"{SQUAT}/skip")["effect"]["routines"]
    assert not routine["replaces"]


def test_a_change_that_has_not_read_hevy_says_what_ninety_had_written(
    user: Caller, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    accept(user, user.propose(PROGRAM, DEMO))
    proposal = user.propose(f"{SQUAT}/skip")
    monkeypatch.setattr(proposal_routes, "accept", accept_and_write_nothing)
    accepted = accept(user, proposal)
    assert accepted["effect"] == proposal["effect"]


def accept_and_write_nothing(gate: WriteGate, number: int, by: Actor, clock: Clock) -> None:
    with gate.account.sessions.begin() as session:
        assert isinstance(apply(session, gate.account.account_id, number, by, clock()), int)


def test_an_assistant_accepts_as_itself_once_the_user_allows_it(user: Caller) -> None:
    first = user.propose(PROGRAM, DEMO)
    assistant = user.assistant()
    path = f"{PROPOSALS}/{first['id']}/accept"
    assert refusal(assistant.post(path)) == (403, ["mcp_writes_off"], [])
    with Session(user.database) as session, session.begin():
        replace_switches(session, user.account, Switches(mcp_writes=True))
    # The first change is the user's alone, before and after it was made.
    assert refusal(assistant.post(path)) == (403, ["assistant_not_allowed"], [])
    accept(user, first)
    assert refusal(assistant.post(path)) == (403, ["assistant_not_allowed"], [])
    accepted = accept(assistant, user.propose(f"{SQUAT}/skip"))
    assert user.read(f"{CHANGES}/{accepted['change_id']}")["applied_by"] == "assistant"


def test_nobody_accepts_or_reads_what_is_somebody_elses(accounts: list[Caller]) -> None:
    mine, theirs = accounts
    proposal = theirs.propose(PROGRAM, DEMO)
    assert refusal(mine.post(f"{PROPOSALS}/{proposal['id']}/accept")) == NOT_FOUND
    change = accept(theirs, proposal)["change_id"]
    assert refusal(mine.get(f"{CHANGES}/{change}")) == NOT_FOUND
    assert refusal(mine.post(f"{CHANGES}/{change}/undo")) == NOT_FOUND
    assert mine.read(CHANGES)["items"] == []
    assert mine.read(SESSION)["program"] is None


@pytest.mark.parametrize("wrong", ["x", "0", "-1", "9" * 19, "%00"])
def test_what_is_no_id_is_not_found(user: Caller, wrong: str) -> None:
    assert refusal(user.post(f"{PROPOSALS}/{wrong}/accept")) == NOT_FOUND
    assert refusal(user.get(f"{CHANGES}/{wrong}")) == NOT_FOUND
    assert refusal(user.post(f"{CHANGES}/{wrong}/undo")) == NOT_FOUND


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
