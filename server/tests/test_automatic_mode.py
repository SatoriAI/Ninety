"""Automatic mode, over the whole way from a delivery to the routine in the stand-in for Hevy. What
is not accepted here is the user's to decide, as in every other suite, where the switch is off."""

import dataclasses
import logging
from collections.abc import Callable
from functools import partial
from typing import Any

import pytest
from ninety_engine.program import TrackSlug
from ninety_engine.state import Outcome
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from server.domain.changes.accepting import NotAccepted, accept
from server.domain.changes.automatic import accept_by_itself, ninety_accepts
from server.domain.changes.models import Actor, Change
from server.domain.changes.retrying import finish_what_waits
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.hevy_routines.models import HevyBefore, HevyRoutine
from server.domain.proposals.calculating import Asked, NewPreferences, Skip
from server.domain.proposals.deciding import reject
from server.domain.proposals.models import Proposal
from server.domain.proposals.proposing import PROPOSAL_LIFETIME
from server.domain.settings.switches import Switches, replace_switches
from server.domain.workouts.counting import propose_count
from server.domain.workouts.draining import drain
from server.domain.workouts.judging import Accept
from server.domain.workouts.models import Workout
from server.domain.workouts.queueing import CLAIM_LASTS
from server.tests.test_accepting import (
    BENCH,
    DEADLIFT,
    KG,
    LIFTS,
    MINUTE,
    PRESS,
    SILENT,
    SQUAT,
    World,
)
from server.tests.test_hevy_routines import USERS_ROUTINE, Died, ScriptedWrites
from server.tests.test_workouts_and_changes import (
    HEAVIER,
    OWN,
    POUNDS,
    Watched,
    announced,
    done_as_planned,
)
from server.tests.test_workouts_and_changes import hevy as hevy
from server.tests.test_workouts_and_changes import world as world
from server.tests.workouts import announce, proposals_of, record
from server.worker import judge_workouts

TITLES = {
    PRESS: "Overhead press",
    DEADLIFT: "Deadlift",
    BENCH: "Bench press",
    SQUAT: "Squat",
}


def switch(world: World, **switches: bool) -> None:
    with world.sessions.begin() as session:
        replace_switches(session, world.account, Switches(**switches))


@pytest.fixture
def automatic(world: World, hevy: Watched) -> Watched:
    """Switched on, for a program whose routines are in Hevy."""
    switch(world, automatic=True)
    return hevy


def work(world: World, around: Callable[[Accept], Accept] = lambda accept: accept) -> None:
    """One round of the worker. `around` comes between judging and accepting."""

    def accept_for(sessions: sessionmaker[Session], account_id: int) -> Accept:
        return around(ninety_accepts(lambda *_: world.gate, world.clock, sessions, account_id))

    def account_of(*_: object) -> HevyAccount:
        return world.gate.account

    drain(world.sessions, account_of, accept_for, world.now)


def first(do: Callable[[], object]) -> Callable[[Accept], Accept]:
    def around(accept: Accept) -> Accept:
        def after_that(proposal_id: int) -> None:
            do()
            accept(proposal_id)

        return after_that

    return around


def state_of(world: World, name: str) -> tuple[str, str | None]:
    workout = record(world.gate.account, name)
    return workout.status, workout.held


def proposal_of(world: World, name: str) -> Proposal:
    return proposals_of(world.gate.account, record(world.gate.account, name))[-1]


def changes(world: World) -> list[tuple[str, Actor]]:
    """Without the first, which made the program."""
    with world.sessions() as session:
        made = session.scalars(select(Change).order_by(Change.id)).all()
    return [(change.kind, change.applied_by) for change in made[1:]]


# What it does


def test_with_the_switch_off_a_proposal_waits_for_the_user(world: World, hevy: Watched) -> None:
    name = announced(world, hevy)
    for _ in range(3):
        work(world)
    assert state_of(world, name) == ("proposed", None)
    assert (changes(world), world.writes.calls) == ([], [])


def test_a_workout_moves_the_program_and_the_next_session_is_written(
    world: World, automatic: Watched, caplog: pytest.LogCaptureFixture
) -> None:
    name = announced(world, automatic)
    before, trained = world.ours(), list(automatic.workouts)
    with caplog.at_level(logging.INFO):
        work(world)
    assert state_of(world, name) == ("counted", None)
    proposal = proposal_of(world, name)
    change = world.change(proposal.id)
    assert (change.kind, change.applied_by, change.workout_id) == (
        "workout",
        "ninety",
        proposal.workout_id,
    )
    # With its calculation, as every change.
    assert change.result["plans"][0]["exercises"][0]["note"][0] == "Cycle 1, week 2"
    assert world.ended(proposal.id) == {BENCH: ("written", None)}
    assert world.state().track(BENCH).week == 2
    after = world.ours()
    assert [title for title in after if after[title] != before[title]] == ["Bench press"]
    assert "week 2" in after["Bench press"].exercises[0].pinned_notes[0].content
    assert automatic.workouts == trained
    [said] = [one.getMessage() for one in caplog.records if "Automatic mode" in one.getMessage()]
    assert said == f"Automatic mode, proposal {proposal.id} of account {world.account}: accepted"


def test_a_backlog_is_judged_and_accepted_one_after_the_other(
    world: World, automatic: Watched
) -> None:
    """Each lift moves once: its second workout was done before the routine for it was written."""
    for minute, lift in enumerate([*LIFTS, *LIFTS]):
        at, name = world.now - (9 - minute) * MINUTE, f"{lift}-{minute // 4}"
        automatic.workouts.append(done_as_planned(world, lift, TITLES[lift], at, name))
        announce(world.sessions, name)
    work(world)
    assert [state_of(world, f"{lift}-0") for lift in LIFTS] == [("counted", None)] * 4
    assert [state_of(world, f"{lift}-1") for lift in LIFTS] == [("held", "stale")] * 4
    assert changes(world) == [("workout", "ninety")] * 4
    assert [world.state().track(lift).week for lift in LIFTS] == [2] * 4


def test_each_account_of_a_round_is_accepted_for_by_its_own_way_to_hevy(
    world: World, automatic: Watched
) -> None:
    other = World(world.sessions, "user-2").with_program()
    other.hevy = Watched(other)
    other.writes = ScriptedWrites(other.hevy)
    other.now = world.now
    switch(other, automatic=True)
    worlds = {one.account: one for one in (world, other)}
    names = {}
    for user, one in (("user-1", world), ("user-2", other)):
        done = done_as_planned(one, BENCH, "Bench press", one.now - MINUTE, f"w-{user}")
        one.hevy.workouts.append(done)
        announce(world.sessions, done.id, user)
        names[one.account] = done.id
    drain(
        world.sessions,
        lambda _, account_id: worlds[account_id].gate.account,
        partial(ninety_accepts, lambda _, account_id: worlds[account_id].gate, world.clock),
        world.now,
    )
    for account_id, one in worlds.items():
        assert state_of(one, names[account_id]) == ("counted", None)
        proposal = proposal_of(one, names[account_id]).id
        assert (one.change(proposal).applied_by, one.writes.calls) == ("ninety", ["update"])
        assert "week 2" in one.ours()["Bench press"].exercises[0].pinned_notes[0].content


# What it never accepts


@pytest.mark.parametrize("by", ["user", "assistant"])
@pytest.mark.parametrize("asked", [HEAVIER, Skip(BENCH), POUNDS, OWN])
@pytest.mark.usefixtures("automatic")
def test_what_the_user_or_an_assistant_proposed_is_never_accepted_by_ninety(
    world: World, asked: Asked, by: str
) -> None:
    proposal = world.propose(asked, by)
    before = world.stored()
    for _ in range(3):
        work(world)
    assert accept(world.gate, proposal, "ninety", world.clock) is NotAccepted.NOT_BY_NINETY
    assert (world.stored(), world.writes.calls) == (before, [])


def test_a_count_by_hand_waits_for_the_user(world: World, automatic: Watched) -> None:
    done = done_as_planned(world, BENCH, "Bench press", world.now - MINUTE)
    automatic.workouts.append(done.model_copy(update={"exercises": ()}))
    announce(world.sessions, done.id)
    work(world)
    assert state_of(world, done.id) == ("held", "partial")
    workout_id = record(world.gate.account, done.id).id
    with world.sessions.begin() as session:
        asked = (workout_id, TrackSlug("bench_press"), Outcome.COMPLETE, world.now)
        counted = propose_count(session, world.account, "user", *asked)
        assert isinstance(counted, Proposal)
        proposal_id = counted.id
    work(world)
    assert accept(world.gate, proposal_id, "ninety", world.clock) is NotAccepted.NOT_BY_NINETY
    assert (world.proposal(proposal_id).status, changes(world)) == ("pending", [])


def test_the_users_proposal_for_the_lift_comes_before_the_workout(
    world: World, automatic: Watched
) -> None:
    proposal = world.propose(HEAVIER)
    name = announced(world, automatic)
    work(world)
    assert state_of(world, name) == ("held", "awaiting_decision")
    with world.sessions.begin() as session:
        reject(session, session.get_one(Proposal, proposal), "user", world.now)
    for _ in range(3):
        work(world)
    # Judged again because the user decided, and not because it is new.
    assert (state_of(world, name), changes(world)) == (("proposed", None), [])


def test_what_is_judged_while_the_user_accepts_something_else_is_left_to_the_user(
    world: World, automatic: Watched
) -> None:
    skip = world.propose(Skip(SQUAT))
    name = announced(world, automatic)
    assert world.accept(skip) is None
    work(world)
    assert state_of(world, name) == ("proposed", None)
    assert changes(world) == [("skip", "user")]


def test_nothing_is_accepted_while_the_account_is_paused(world: World, automatic: Watched) -> None:
    switch(world, automatic=True, paused=True)
    name = announced(world, automatic)
    work(world)
    assert (state_of(world, name), changes(world)) == (("held", "paused"), [])


@pytest.mark.parametrize("then", [{}, {"automatic": True, "paused": True}], ids=["off", "paused"])
@pytest.mark.parametrize("when", ["after judging", "while Hevy answers"])
def test_a_switch_that_is_flipped_before_the_program_moves_stops_it(
    world: World, automatic: Watched, then: dict[str, bool], when: str
) -> None:
    flip = partial(switch, world, **then)
    name = announced(world, automatic)
    if when == "after judging":
        work(world, first(flip))
    else:
        automatic.before = flip
        work(world)
    assert (state_of(world, name), changes(world)) == (("proposed", None), [])
    assert world.writes.calls == []


def test_switching_it_on_right_after_the_judging_accepts_nothing(
    world: World, hevy: Watched
) -> None:
    name = announced(world, hevy)
    work(world, first(partial(switch, world, automatic=True)))
    work(world)
    assert (state_of(world, name), changes(world)) == (("proposed", None), [])


def test_the_first_write_to_hevy_is_never_automatic(world: World, automatic: Watched) -> None:
    """The first write takes the copy of what the user had, which was not taken here."""
    name = announced(world, automatic)
    with world.sessions.begin() as session:
        session.execute(delete(HevyBefore))
    work(world)
    assert (state_of(world, name), changes(world)) == (("proposed", None), [])


# Once, and only then


@pytest.mark.parametrize("ending", ["none", "expired"])
def test_switching_it_on_accepts_nothing_that_waits_or_comes_back(
    world: World, hevy: Watched, ending: str
) -> None:
    name = announced(world, hevy)
    work(world)
    switch(world, automatic=True)
    if ending == "expired":
        world.now += PROPOSAL_LIFETIME
    for _ in range(3):
        work(world)
    assert (state_of(world, name), changes(world)) == (("proposed", None), [])
    assert proposal_of(world, name).status == "pending"
    assert world.accept(proposal_of(world, name).id) is None
    assert changes(world) == [("workout", "user")]


def test_when_hevy_does_not_answer_the_proposal_is_the_users_from_then_on(
    world: World, automatic: Watched
) -> None:
    def silence() -> None:
        raise SILENT

    name = announced(world, automatic)
    automatic.before = silence
    work(world)
    automatic.before = lambda: None
    for _ in range(3):
        world.now += CLAIM_LASTS
        work(world)
    assert (state_of(world, name), changes(world)) == (("proposed", None), [])
    assert world.writes.calls == []


@pytest.mark.parametrize("decision", ["accepted", "rejected"])
def test_a_decision_of_the_user_that_comes_first_stands(
    world: World, automatic: Watched, decision: str
) -> None:
    """Also when a routine of theirs still waits: finishing that is not a second acceptance."""
    world.writes.fail_at[0] = ("before", SILENT)
    name = announced(world, automatic)

    def decide() -> None:
        proposal = proposal_of(world, name).id
        if decision == "accepted":
            assert world.accept(proposal) is None
        else:
            with world.sessions.begin() as session:
                reject(session, session.get_one(Proposal, proposal), "user", world.now)

    work(world, first(decide))
    accepted = decision == "accepted"
    assert state_of(world, name)[0] == ("counted" if accepted else "rejected")
    assert changes(world) == ([("workout", "user")] if accepted else [])
    assert world.writes.calls == (["update"] if accepted else [])


def test_two_workers_at_once_accept_once(world: World, automatic: Watched) -> None:
    name = announced(world, automatic)

    def the_other() -> None:
        automatic.meanwhile = lambda: None
        world.now += CLAIM_LASTS
        work(world)

    automatic.meanwhile = the_other
    work(world)
    assert automatic.asked == [name, name]
    assert (state_of(world, name), changes(world)) == (("counted", None), [("workout", "ninety")])
    assert world.writes.calls == ["update"]


def test_the_worker_process_accepts_as_ninety(monkeypatch: pytest.MonkeyPatch) -> None:
    given: list[Any] = []
    monkeypatch.setattr("signal.signal", lambda *_: None)
    monkeypatch.setattr(judge_workouts, "run", lambda work, _: given.append(work))
    judge_workouts.main()
    sessions, _, accept_for = given[0].args
    accepts = accept_for(sessions, 7)
    assert accepts.func is accept_by_itself
    assert accepts.args[0].account.account_id == 7
    sessions.kw["bind"].dispose()


# When something ends half way


def die() -> None:
    raise Died


def test_a_worker_that_dies_before_accepting_leaves_the_proposal_to_the_user(
    world: World, automatic: Watched
) -> None:
    name = announced(world, automatic)
    work(world, first(die))
    for _ in range(3):
        world.now += CLAIM_LASTS
        work(world)
    assert (state_of(world, name), changes(world)) == (("proposed", None), [])


def test_a_worker_that_dies_while_it_writes_leaves_a_change_that_is_finished(
    world: World, automatic: Watched
) -> None:
    """Also when the user has switched automatic mode off since."""
    name = announced(world, automatic)
    world.writes.fail_at[0] = ("before", Died())
    work(world)
    switch(world)
    proposal = proposal_of(world, name).id
    assert (state_of(world, name), changes(world)) == (("counted", None), [("workout", "ninety")])
    assert world.ended(proposal) == {BENCH: ("pending", None)}
    world.now += 20 * MINUTE
    work(world)
    finish_what_waits(world.sessions, lambda *_: world.gate, world.clock)
    assert world.ended(proposal) == {BENCH: ("written", None)}
    assert changes(world) == [("workout", "ninety")]


def test_a_routine_that_is_the_users_is_not_written(
    world: World, automatic: Watched, caplog: pytest.LogCaptureFixture
) -> None:
    """A row that names one of the user's own routines as Ninety's."""
    name = announced(world, automatic)
    forged = update(HevyRoutine).where(HevyRoutine.session == BENCH)

    def forge() -> None:
        with world.sessions.begin() as session:
            session.execute(forged.values(hevy_id=USERS_ROUTINE.id))

    work(world, first(forge))
    assert USERS_ROUTINE in automatic.stored_routines
    assert world.writes.calls == []
    assert proposal_of(world, name).status == "applied"
    assert "WriteRefused" in caplog.text


def test_an_error_of_ours_in_one_write_does_not_stop_the_next_workout(
    world: World, automatic: Watched, caplog: pytest.LogCaptureFixture
) -> None:
    bench = announced(world, automatic)
    squat = announced(world, automatic, SQUAT, "Squat")
    world.writes.fail_at[0] = ("before", ValueError("80 kg x 5"))
    work(world)
    assert {state_of(world, name)[0] for name in (bench, squat)} == {"counted"}
    assert "80 kg" not in caplog.text


def test_a_preference_that_waits_is_calculated_again_and_not_accepted(
    world: World, automatic: Watched
) -> None:
    """An assistant's holds nothing, so the workout goes first."""
    proposal = world.propose(NewPreferences(dataclasses.replace(KG, warmup=False)), "assistant")
    name = announced(world, automatic)
    work(world)
    assert state_of(world, name) == ("counted", None)
    assert world.proposal(proposal).status == "stale"
    with world.sessions() as session:
        assert session.scalar(select(Workout.status)) == "counted"
