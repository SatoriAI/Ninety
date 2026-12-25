"""Where a workout and the write of a change meet, over the whole way from Hevy and back."""

from collections.abc import Iterator
from datetime import datetime

import pytest
from sqlalchemy import delete
from sqlalchemy.orm import Session, sessionmaker

from server.domain.changes.accepting import NotAccepted
from server.domain.proposals.calculating import Skip
from server.domain.proposals.models import Proposal
from server.domain.webhooks.models import WebhookRecording
from server.domain.workouts.models import Workout
from server.hevy import api
from server.tests.test_accepting import (
    BENCH,
    DEMO,
    LIFTS,
    MINUTE,
    PRESS,
    SILENT,
    SQUAT,
    World,
)
from server.tests.workouts import (
    deliver,
    drain_for,
    hevy_workout,
    proposals_of,
    record,
    sets_as_planned,
)


@pytest.fixture
def world(sessions: sessionmaker[Session]) -> Iterator[World]:
    yield World(sessions)
    with sessions.begin() as session:
        session.execute(delete(WebhookRecording))


def in_hevy(
    world: World, lift: str, title: str, at: datetime, name: str = "w", sets: str | None = None
) -> api.Workout:
    """A workout from the routine with this title, with the sets it plans when none are given."""
    account, routine = world.gate.account, world.ours()[title]
    planned = sets or ", ".join(sets_as_planned(account, lift))
    template = {"exercise_template_id": routine.exercises[0].exercise_template_id}
    done = hevy_workout(f"{name}-{lift}", at, planned, lift, routine.id)
    exercises = (*done.exercises[:1], done.exercises[1].model_copy(update=template))
    return done.model_copy(update={"exercises": exercises})


def trained(
    world: World, lift: str, title: str, at: datetime, name: str = "w"
) -> tuple[Workout, Proposal]:
    """A workout as planned, from the routine in Hevy, and what it moves."""
    account = world.gate.account
    workout = deliver(account, in_hevy(world, lift, title, at, name), world.now)
    [proposal] = proposals_of(account, workout)
    return workout, proposal


def test_a_workout_from_between_the_acceptance_and_the_write_is_stale(world: World) -> None:
    world.with_program()
    skipped = world.propose(Skip(SQUAT))
    world.writes.fail_at[0] = ("before", SILENT)
    world.accept(skipped)
    world.now += 2 * MINUTE
    workout, moved = trained(world, SQUAT, "Squat", world.now - MINUTE)
    assert world.accept(skipped) is None
    assert world.accept(moved.id) is NotAccepted.STALE
    drain_for(world.gate.account, world.now)
    after = record(world.gate.account, str(workout.hevy_id))
    assert (after.status, after.held) == ("held", "stale")


def test_the_next_write_does_not_bring_back_what_the_one_before_it_ended(world: World) -> None:
    program = world.propose(DEMO)
    # The names of the overhead press and of the bench press, whose routines are in Hevy by then.
    world.writes.fail_at = {2: ("before", SILENT), 6: ("before", SILENT)}
    world.accept(program)
    ended = world.ended(program)
    assert [ended[lift][0] for lift in LIFTS] == ["pending", "written", "pending", "written"]
    world.now += 2 * MINUTE
    [title] = [title for title in world.ours() if title.startswith("Overhead press")]
    _, moved = trained(world, PRESS, title, world.now - MINUTE)
    assert world.accept(program) is None
    assert world.accept(moved.id) is NotAccepted.STALE


def test_a_workout_goes_on_when_another_routine_is_written_late(world: World) -> None:
    world.with_program()
    skipped = world.propose(Skip(SQUAT))
    world.writes.fail_at[0] = ("before", SILENT)
    world.accept(skipped)
    world.now += 2 * MINUTE
    _, moved = trained(world, BENCH, "Bench press", world.now - MINUTE)
    assert world.accept(skipped) is None
    assert world.accept(moved.id) is None
    assert [world.state().track(lift).week for lift in (BENCH, SQUAT)] == [2, 2]
