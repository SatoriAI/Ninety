"""The worker that finishes what accepted changes owe. What one try does is in `test_accepting.py`
and `test_hevy_routines.py`."""

import logging
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from datetime import datetime, timedelta
from itertools import count
from threading import Barrier, BrokenBarrierError

import pytest
from ninety_engine.weights import Unit, Weight
from sqlalchemy import Engine, update
from sqlalchemy.orm import Session, sessionmaker

from server.config.settings import REPOSITORY_ROOT
from server.domain.accounts.hevy_access import NotConnected
from server.domain.accounts.locking import lock_account
from server.domain.accounts.models import HevyConnection
from server.domain.changes import retrying
from server.domain.changes.models import Actor, Change, ChangeRoutine
from server.domain.changes.retrying import (
    due_routines,
    end_for,
    end_what_is_over,
    finish_what_waits,
    try_again,
)
from server.domain.changes.waiting import SHORTEST_WAIT
from server.domain.hevy_routines.gate import WriteGate
from server.domain.hevy_routines.models import HevyRoutine
from server.domain.programs.models import ProgramRoutine
from server.domain.proposals.calculating import NewTrainingMax, Skip
from server.domain.proposals.models import Proposal
from server.domain.settings.switches import Switches, replace_switches
from server.hevy.errors import HevyError, HevyRoutineLimit
from server.hevy.transport import RATE_LIMIT_WINDOW
from server.tests.accounts import (
    adopt,
    remove_user,
    remove_while_it_writes,
    wait_for_a_blocked_query,
)
from server.tests.test_accepting import (
    BENCH,
    DEMO,
    LIFTS,
    MINUTE,
    PENDING,
    SILENT,
    SQUAT,
    START,
    WRITTEN,
    Steps,
    World,
    recorded,
    stop_everywhere,
)
from server.tests.test_hevy_routines import USERS_ROUTINE, Died

HOUR = timedelta(hours=1)
GIVEN_UP = ("failed", "hevy_unavailable")
TAKEN_OVER = ("failed", "taken_over")


def work(world: World, *others: World, asked: list[int] | None = None) -> None:
    """One round of the worker."""
    gates = {one.account: one.gate for one in (world, *others)}

    def gate_for(_: sessionmaker[Session], account_id: int) -> WriteGate:
        if asked is not None:
            asked.append(account_id)
        return gates[account_id]

    finish_what_waits(world.sessions, gate_for, world.clock)


def silence(world: World) -> None:
    def fail() -> None:
        raise SILENT

    world.writes.before = fail


def answer(world: World) -> None:
    world.writes.before = lambda: None


def owing(world: World, by: Actor = "user") -> int:
    """A program in Hevy, and a skip that Hevy did not answer for."""
    world.with_program()
    proposal = world.propose(Skip(SQUAT))
    silence(world)
    assert world.accept(proposal, by) is None
    assert world.ended(proposal) == {SQUAT: PENDING}
    answer(world)
    world.writes.calls.clear()
    return proposal


@pytest.fixture
def world(sessions: sessionmaker[Session]) -> World:
    return World(sessions)


def test_what_hevy_did_not_answer_for_is_written_without_the_user(world: World) -> None:
    proposal = owing(world)
    accepted = world.now
    world.now += 5 * MINUTE - timedelta(seconds=1)
    work(world)
    assert world.writes.calls == []
    world.now += timedelta(seconds=1)
    work(world)
    assert (world.writes.calls, world.ended(proposal)) == (["update"], {SQUAT: WRITTEN})
    assert world.state().track(SQUAT).opened_at == world.now > accepted
    world.now += HOUR
    work(world)
    assert world.writes.calls == ["update"]


def test_a_routine_waits_longer_after_each_try_and_is_given_up_after_24_hours(
    world: World,
) -> None:
    proposal = owing(world)
    accepted, tried = world.now, []
    silence(world)
    for minute in range(26 * 60):
        world.now = accepted + minute * MINUTE
        before = len(world.writes.calls)
        work(world)
        assert len(world.writes.calls) - before in (0, 1)
        if len(world.writes.calls) > before:
            tried.append(minute)
        ended = PENDING if minute < 24 * 60 else GIVEN_UP
        assert world.ended(proposal) == {SQUAT: ended}
        row = world.owed(SQUAT)
        assert (row.hevy, row.failure) == ended
    assert tried == [5, 10, 20, 40, *range(80, 24 * 60, 60)]
    # The user asks again, and Hevy has another 24 hours.
    world.accept(proposal)
    world.now += 24 * HOUR - MINUTE
    work(world)
    assert world.ended(proposal) == {SQUAT: PENDING}
    assert world.results(proposal)[SQUAT].pending_since == world.now - 24 * HOUR + MINUTE
    answer(world)
    world.accept(proposal)
    assert world.ended(proposal) == {SQUAT: WRITTEN}


def test_a_routine_that_somebody_writes_is_neither_tried_nor_given_up(world: World) -> None:
    proposal = owing(world)
    world.now += 25 * HOUR
    with world.sessions.begin() as session:
        session.execute(update(ProgramRoutine).values(writing_since=world.now))
    world.now += 15 * MINUTE - timedelta(seconds=1)
    work(world)
    assert (world.writes.calls, world.ended(proposal)) == ([], {SQUAT: PENDING})
    world.now += timedelta(seconds=1)
    work(world)
    assert (world.writes.calls, world.ended(proposal)) == ([], {SQUAT: GIVEN_UP})
    assert world.owed(SQUAT).writing_since is None


def test_a_routine_whose_writer_died_is_finished_when_its_hold_is_over(world: World) -> None:
    world.with_program()
    proposal = world.propose(Skip(SQUAT))
    world.writes.fail_at[0] = ("after", Died())
    with pytest.raises(Died):
        world.accept(proposal)
    world.now += 15 * MINUTE - timedelta(seconds=1)
    asked: list[int] = []
    work(world, asked=asked)
    assert asked == []
    world.now += timedelta(seconds=1)
    work(world)
    assert world.ended(proposal) == {SQUAT: WRITTEN}
    # Hevy had it already.
    assert world.writes.calls == ["update"]


def test_a_request_that_is_going_on_has_five_minutes_for_its_first_tries(world: World) -> None:
    proposal = world.propose(DEMO)
    asked: list[int] = []

    def come_round(_: str) -> None:
        world.now += timedelta(seconds=20)
        work(world, asked=asked)

    world.writes.meanwhile = come_round
    assert world.accept(proposal) is None
    assert (asked, world.ended(proposal)) == ([], dict.fromkeys(LIFTS, WRITTEN))


def test_what_was_never_tried_waits_for_the_request_that_accepted_it(world: World) -> None:
    proposal = world.propose(DEMO)
    with world.sessions.begin() as session:
        assert adopt(session, session.get_one(Proposal, proposal), world.now)
    asked: list[int] = []
    world.now += 5 * MINUTE - timedelta(seconds=1)
    work(world, asked=asked)
    assert asked == []
    world.now += timedelta(seconds=1)
    for _ in LIFTS:
        work(world, asked=asked)
    assert world.ended(proposal) == dict.fromkeys(LIFTS, WRITTEN)


@pytest.mark.parametrize("meanwhile", ["taken hold of", "removed"])
def test_whether_a_routine_is_over_is_decided_under_the_lock_of_the_account(
    world: World, database: Engine, meanwhile: str
) -> None:
    proposal = owing(world)
    world.now += 25 * HOUR
    with ThreadPoolExecutor(1) as threads:
        with world.sessions.begin() as session:
            lock_account(session, world.account)
            if meanwhile == "removed":
                remove_user(session, "user-1")
            else:
                session.execute(update(ProgramRoutine).values(writing_since=world.now))
            ending = threads.submit(end_what_is_over, world.sessions, world.now)
            wait_for_a_blocked_query(database)
        ending.result(30)
    if meanwhile == "removed":
        assert world.counted(ChangeRoutine) == 0
    else:
        assert world.ended(proposal) == {SQUAT: PENDING}


def test_what_is_over_ends_for_the_account_whose_lock_is_held(
    sessions: sessionmaker[Session],
) -> None:
    one, other = World(sessions), World(sessions, "user-2")
    ones, others = owing(one), owing(other)
    with sessions.begin() as session:
        end_for(session, one.account, one.now + 25 * HOUR)
    assert (one.ended(ones), other.ended(others)) == ({SQUAT: GIVEN_UP}, {SQUAT: PENDING})


def test_a_routine_asked_for_again_is_finished_by_the_worker_when_the_request_dies(
    world: World,
) -> None:
    world.with_program()
    proposal = world.propose(Skip(SQUAT))
    refused = HevyError("Hevy refused a write with 400")
    world.writes.fail_at = {0: ("before", refused), 1: ("after", Died())}
    world.accept(proposal)
    assert world.ended(proposal) == {SQUAT: ("failed", "hevy_refused")}
    world.now += HOUR
    with pytest.raises(Died):
        world.accept(proposal)
    assert world.ended(proposal) == {SQUAT: PENDING}
    assert world.owed(SQUAT).hevy == "pending"
    world.now += 15 * MINUTE
    work(world)
    assert world.ended(proposal) == {SQUAT: WRITTEN}
    # Hevy had taken it.
    assert world.writes.calls == ["update"] * 2


# A newer change


def test_a_routine_that_a_newer_change_took_over_ends_for_the_older_one(world: World) -> None:
    older = owing(world)
    newer = world.propose(NewTrainingMax(SQUAT, Weight(90, Unit.KG)))
    silence(world)
    world.accept(newer)
    work(world)
    assert world.ended(older) == {SQUAT: TAKEN_OVER}
    assert world.ended(newer) == {SQUAT: PENDING}
    row = world.owed(SQUAT)
    assert (row.hevy, row.change_id) == ("pending", world.change(newer).id)
    answer(world)
    world.now += 5 * MINUTE
    world.writes.calls.clear()
    work(world)
    assert world.writes.calls == ["update"]
    assert (world.ended(older), world.ended(newer)) == ({SQUAT: TAKEN_OVER}, {SQUAT: WRITTEN})


def test_an_older_change_that_is_still_writing_says_itself_how_that_ended(world: World) -> None:
    world.with_program()
    older = world.propose(Skip(SQUAT))

    def overtake(_: str) -> None:
        world.writes.meanwhile = lambda _: None
        assert world.accept(world.propose(NewTrainingMax(SQUAT, Weight(90, Unit.KG)))) is None
        work(world)
        assert world.ended(older) == {SQUAT: PENDING}

    world.writes.meanwhile = overtake
    world.accept(older)
    assert world.ended(older) == {SQUAT: WRITTEN}


# Whose turn it is


def test_every_account_has_its_turn_whatever_the_others_owe(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(retrying, "MOST_IN_A_ROUND", 2)
    many, one, another = (World(sessions, f"user-{number}") for number in range(3))
    for world, asked in ((many, None), (one, Skip(SQUAT)), (another, Skip(BENCH))):
        if asked is not None:
            world.with_program()
        silence(world)
        world.accept(world.propose(asked or DEMO))
        answer(world)
        world.now = START + HOUR
    rounds = []
    for _ in range(5):
        asked_for: list[int] = []
        work(many, one, another, asked=asked_for)
        rounds.append(asked_for)
    for accounts in rounds:
        assert len(set(accounts)) == len(accounts) <= 2
    assert {one.account, another.account} <= {*rounds[0], *rounds[1]}
    assert [account for accounts in rounds for account in accounts].count(many.account) == 4


def test_of_one_account_the_routine_tried_longest_ago_is_tried(world: World) -> None:
    silence(world)
    world.accept(world.propose(DEMO))
    world.now += 2 * HOUR
    for order in (LIFTS, LIFTS[::-1]):
        with world.sessions.begin() as session:
            for ago, slug in enumerate(order):
                routine = update(ChangeRoutine).where(ChangeRoutine.session == slug)
                session.execute(routine.values(tried_at=START + ago * MINUTE))
        with world.sessions.begin() as session:
            assert [one.session for one in due_routines(session, world.now)] == [order[0]]


def test_a_round_is_20_routines_for_4_accounts_at_once(sessions: sessionmaker[Session]) -> None:
    worlds = [World(sessions, f"user-{number}") for number in range(21)]
    active: list[int] = []
    most: list[int] = []
    full = Barrier(4, timeout=10)

    def look() -> None:
        active.append(1)
        most.append(len(active))
        # Nobody goes on before four are here, so a fifth would be seen.
        with suppress(BrokenBarrierError):
            full.wait()
        time.sleep(0.02)
        active.pop()

    for world in worlds:
        with sessions.begin() as session:
            proposal = session.get_one(Proposal, world.propose(DEMO))
            assert adopt(session, proposal, world.now)
        world.hevy.before = once(look)
        world.now += HOUR
    asked: list[int] = []
    work(*worlds, asked=asked)
    assert (len(asked), max(most)) == (20, 4)


def once(do: Callable[[], None]) -> Callable[[], None]:
    left = [do]
    return lambda: left.pop()() if left else None


def test_the_account_that_waits_longest_goes_first(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(retrying, "MOST_IN_A_ROUND", 1)
    later, earlier = World(sessions), World(sessions, "user-2")
    later.now += MINUTE
    owing(later), owing(earlier)
    later.now = earlier.now = START + HOUR
    asked: list[int] = []
    for _ in range(2):
        work(later, earlier, asked=asked)
    assert asked == [earlier.account, later.account]


def test_an_account_that_hevy_does_not_answer_for_holds_up_nobody_else(
    sessions: sessionmaker[Session],
) -> None:
    silent, other = World(sessions), World(sessions, "user-2")
    owing(silent)
    proposal = owing(other)
    other.now += HOUR
    with sessions.begin() as session:
        moment_ago = update(ChangeRoutine).where(ChangeRoutine.account_id == silent.account)
        session.execute(moment_ago.values(tried_at=other.now - MINUTE))
    work(other, silent)
    assert other.ended(proposal) == {SQUAT: WRITTEN}


def test_an_account_that_hevy_does_not_answer_for_is_not_asked_for_its_other_routines(
    world: World,
) -> None:
    silence(world)
    world.accept(world.propose(DEMO))
    world.now += HOUR
    asked: list[int] = []
    for _ in range(5):
        work(world, asked=asked)
    assert asked == [world.account]
    world.now += 5 * MINUTE
    work(world, asked=asked)
    assert asked == [world.account] * 2


def test_no_try_comes_before_a_rate_limit_of_hevy_is_over() -> None:
    assert SHORTEST_WAIT >= RATE_LIMIT_WINDOW


def test_two_workers_at_once_write_a_routine_once(world: World) -> None:
    proposal = owing(world)
    world.now += HOUR
    together = Barrier(2, timeout=10)

    def go() -> None:
        together.wait()
        work(world)

    with ThreadPoolExecutor(2) as threads:
        for one in [threads.submit(go) for _ in "ab"]:
            one.result(30)
    assert (world.writes.calls, world.ended(proposal)) == (["update"], {SQUAT: WRITTEN})


@pytest.mark.parametrize("failure", [SILENT, HevyError("Hevy refused a write with 400")])
def test_a_worker_that_comes_second_leaves_what_the_first_one_tried(
    world: World, failure: Exception
) -> None:
    owing(world)
    world.now += HOUR
    with world.sessions.begin() as session:
        [due] = due_routines(session, world.now)
    world.writes.fail_at[0] = ("before", failure)
    for _ in range(2):
        try_again(world.gate, due.change_id, due.session, world.clock)
    assert world.writes.calls == ["update"]


# Who is written for


@pytest.mark.parametrize(
    ("failure", "ended"),
    [
        (HevyError("Hevy refused a write with 400"), "hevy_refused"),
        (HevyRoutineLimit("no room"), "hevy_routine_limit"),
        (NotConnected(), "hevy_not_connected"),
    ],
)
def test_what_hevy_refuses_is_not_tried_again(world: World, failure: Exception, ended: str) -> None:
    proposal = owing(world)
    world.writes.fail_at[0] = ("before", failure)
    for _ in range(3):
        world.now += HOUR
        work(world)
    assert (world.writes.calls, world.ended(proposal)) == (["update"], {SQUAT: ("failed", ended)})


def test_without_tokens_hevy_is_not_asked_and_the_user_has_to_sign_in(world: World) -> None:
    proposal = owing(world)
    with world.sessions.begin() as session:
        nothing = {"sealed_tokens": None, "key_id": None, "access_expires_at": None}
        session.execute(update(HevyConnection).values(**nothing, lost_at=world.now))
    world.hevy.before = lambda: pytest.fail("Hevy must not be asked")
    world.now += HOUR
    work(world)
    assert world.writes.calls == []
    assert world.ended(proposal) == {SQUAT: ("failed", "hevy_not_connected")}


def test_what_was_accepted_is_finished_whatever_the_switches_say_by_then(world: World) -> None:
    def switch(**switches: bool) -> None:
        with world.sessions.begin() as session:
            replace_switches(session, world.account, Switches(**switches))

    switch(mcp_writes=True)
    proposal = owing(world, by="assistant")
    switch(mcp_writes=False, paused=True)
    world.now += HOUR
    work(world)
    assert world.ended(proposal) == {SQUAT: WRITTEN}


@pytest.mark.parametrize("when", ["found", "asked"])
def test_an_account_that_was_removed_meanwhile_is_left_alone(
    world: World, when: str, caplog: pytest.LogCaptureFixture
) -> None:
    owing(world)
    world.now += HOUR

    def remove(*_: object) -> None:
        with world.sessions.begin() as session:
            remove_while_it_writes(session, "user-1")

    with world.sessions.begin() as session:
        [due] = due_routines(session, world.now)
    if when == "found":
        remove()
    else:
        world.writes.meanwhile = remove
    try_again(world.gate, due.change_id, due.session, world.clock)
    assert world.writes.calls == ([] if when == "found" else ["update"])
    assert (world.counted(Change), world.counted(ChangeRoutine)) == (0, 0)
    assert [one for one in caplog.records if one.levelno >= logging.ERROR] == []


def test_the_worker_never_writes_a_routine_that_is_not_ninetys(
    sessions: sessionmaker[Session], caplog: pytest.LogCaptureFixture
) -> None:
    wrong, other = World(sessions), World(sessions, "user-2")
    proposal, others = owing(wrong), owing(other)
    with sessions.begin() as session:
        squat = update(HevyRoutine).where(
            HevyRoutine.session == SQUAT, HevyRoutine.account_id == wrong.account
        )
        session.execute(squat.values(hevy_id="users-routine"))
    wrong.now = other.now = wrong.now + HOUR
    work(wrong, other)
    assert wrong.writes.calls == []
    assert USERS_ROUTINE in wrong.hevy.stored_routines
    assert f"Finishing the routine squat of account {wrong.account}: WriteRefused" in caplog.text
    assert other.ended(others) == {SQUAT: WRITTEN}
    wrong.now += 24 * HOUR
    work(wrong, other)
    assert wrong.ended(proposal) == {SQUAT: GIVEN_UP}


def test_the_log_names_the_routine_the_account_and_the_end_and_nothing_of_either(
    world: World, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    owing(world)
    world.now += HOUR
    caplog.clear()
    silence(world)
    work(world)
    answer(world)
    world.now += HOUR
    work(world)
    assert [one.getMessage() for one in caplog.records] == [
        "Writing the routine squat stays pending: no answer",
        f"Finishing the routine squat of account {world.account}: pending",
        f"Finishing the routine squat of account {world.account}: written",
    ]


# Where it can stop


@pytest.fixture
def new_world(sessions: sessionmaker[Session]) -> Iterator[Callable[[], World]]:
    made = count()
    yield lambda: World(sessions, f"stopping-{next(made)}")


def finish_by_working(world: World, proposal: int) -> None:
    for _ in LIFTS:
        work(world)
        world.now += 16 * MINUTE


def test_wherever_accepting_stops_the_worker_finishes_what_was_accepted(
    new_world: Callable[[], World],
) -> None:
    def make() -> tuple[World, int]:
        world = new_world()
        return world, world.propose(DEMO)

    def finished(world: World, proposal: int) -> None:
        if world.proposal(proposal).status == "pending":
            assert (world.writes.calls, world.counted(Change)) == ([], 0)
            return
        assert world.ended(proposal) == dict.fromkeys(LIFTS, WRITTEN)
        assert sorted(world.ours()) == ["Bench press", "Deadlift", "Overhead press", "Squat"]
        assert [folder.title for folder in world.hevy.folders] == ["Ninety", "Mine"]

    stop_everywhere(make, finished, finish_by_working)


def test_wherever_the_worker_stops_the_next_one_goes_on(new_world: Callable[[], World]) -> None:
    def stopping_at(at: int) -> tuple[World, int]:
        world = new_world()
        proposal = owing(world)
        world.now += HOUR
        steps = Steps(world, at)
        try:
            work(world)
        except Died:
            pass
        steps.stop_counting()
        recorded(world)
        world.now += HOUR
        work(world)
        assert world.ended(proposal) == {SQUAT: WRITTEN}
        assert world.writes.calls == ["update"]
        assert world.owed(SQUAT).writing_since is None
        return world, steps.count

    _, steps = stopping_at(0)
    assert steps > 5
    for at in range(1, steps + 1):
        stopping_at(at)


# The process


def test_the_worker_process_finishes_what_waits_and_stops_cleanly_on_sigterm(
    world: World,
) -> None:
    proposal = owing(world)
    with world.sessions.begin() as session:
        old = datetime.now(START.tzinfo) - 25 * HOUR
        session.execute(
            update(ChangeRoutine)
            .where(ChangeRoutine.hevy == "pending")
            .values(pending_since=old, tried_at=old)
        )
    environment = {**os.environ, "ENVIRONMENT": "local", "HEVY_CLIENT_ID": ""}
    worker = subprocess.Popen(
        [sys.executable, "-m", "server.worker.finish_changes"],
        cwd=REPOSITORY_ROOT,
        env=environment,
    )
    try:
        deadline = time.monotonic() + 30
        while world.ended(proposal) != {SQUAT: GIVEN_UP}:
            assert worker.poll() is None and time.monotonic() < deadline
            time.sleep(0.05)
        worker.send_signal(signal.SIGTERM)
        assert worker.wait(timeout=30) == 0
    finally:
        worker.kill()
