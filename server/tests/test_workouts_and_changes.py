"""Where a workout and the write of a change meet, over the whole way from Hevy and back."""

import dataclasses
from collections.abc import Callable, Iterator
from datetime import datetime

import pytest
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.prefs import default_prefs
from ninety_engine.weights import Unit, Weight
from pydantic import SecretStr
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.locking import AccountGone
from server.domain.accounts.models import HevyConnection
from server.domain.accounts.removing import remove_account
from server.domain.changes.accepting import NotAccepted
from server.domain.proposals.calculating import (
    Asked,
    NewPreferences,
    NewProgram,
    NewTrainingMax,
    Skip,
)
from server.domain.proposals.models import Proposal
from server.domain.webhooks.models import WebhookRecording
from server.domain.workouts import draining
from server.domain.workouts.models import Workout
from server.domain.workouts.queueing import CLAIM_LASTS, MOST_ATTEMPTS, queue_deliveries
from server.hevy.api import Workout as HevyWorkout
from server.hevy.errors import HevyError
from server.tests.test_accepting import (
    BENCH,
    DEMO,
    KG,
    LIFTS,
    MINUTE,
    PRESS,
    SILENT,
    SQUAT,
    Reads,
    World,
)
from server.tests.test_hevy_access import REFUSED, ScriptedHevy
from server.tests.test_hevy_routines import ScriptedWrites
from server.tests.workouts import (
    announce,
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


def done_as_planned(
    world: World, lift: str, title: str, at: datetime, name: str = "", sets: str = ""
) -> HevyWorkout:
    """A workout as planned, or with other `sets`, from the routine in Hevy."""
    routine = world.ours()[title]
    sets = sets or ", ".join(sets_as_planned(world.gate.account, lift))
    template = {"exercise_template_id": routine.exercises[0].exercise_template_id}
    done = hevy_workout(name or f"w-{lift}", at, sets, lift, routine.id)
    exercises = (*done.exercises[:1], done.exercises[1].model_copy(update=template))
    return done.model_copy(update={"exercises": exercises})


def trained(world: World, lift: str, title: str, at: datetime) -> tuple[Workout, Proposal]:
    """And what it moves."""
    account = world.gate.account
    workout = deliver(account, done_as_planned(world, lift, title, at), world.now)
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


# What still waits to be judged when a change is accepted


class Watched(Reads):
    """Notes each workout it is asked for, and can do something or fail before it answers."""

    def __init__(self, world: World) -> None:
        super().__init__(world.hevy.templates, world.hevy.folders, world.hevy.stored_routines)
        self.asked: list[str] = []
        self.meanwhile: Callable[[], object] = lambda: None
        self.failure: Exception | None = None

    def workout(self, access: SecretStr, workout_id: str) -> HevyWorkout | None:
        self.asked.append(workout_id)
        self.meanwhile()
        if self.failure is not None:
            raise self.failure
        return super().workout(access, workout_id)


@pytest.fixture
def hevy(world: World) -> Watched:
    """With a program, whose routines were written a while ago."""
    world.with_program()
    world.hevy = Watched(world)
    world.writes = ScriptedWrites(world.hevy)
    world.now += 10 * MINUTE
    return world.hevy


def announced(world: World, hevy: Watched, lift: str = BENCH, title: str = "Bench press") -> str:
    """Trained a minute ago, and the worker did not come round since."""
    done = done_as_planned(world, lift, title, world.now - MINUTE)
    hevy.workouts.append(done)
    announce(world.sessions, done.id)
    return done.id


HEAVIER = NewTrainingMax(BENCH, Weight(100, Unit.KG))
POUNDS = NewPreferences(default_prefs(FIVE_THREE_ONE, Unit.LB))
OWN = NewProgram("531", KG, {lift: Weight(100, Unit.KG) for lift in LIFTS})
WARMER = NewPreferences(dataclasses.replace(KG, warmup=False))


@pytest.mark.parametrize("asked", [HEAVIER, WARMER, POUNDS, Skip(BENCH), OWN])
@pytest.mark.parametrize("queued", [False, True], ids=["recorded", "queued"])
def test_a_workout_that_waits_is_judged_first_and_displaces_what_an_assistant_proposed(
    world: World, hevy: Watched, asked: Asked, queued: bool
) -> None:
    proposal = world.propose(asked, "assistant")
    name = announced(world, hevy)
    if queued:
        queue_deliveries(world.sessions, world.now)
    before = world.program().version
    assert world.accept(proposal) is NotAccepted.STALE
    workout = record(world.gate.account, name)
    assert (workout.status, workout.held) == ("proposed", None)
    assert world.proposal(proposal).status == "stale"
    assert (world.program().version, hevy.asked) == (before, [name])
    # Nothing is lost: the workout's own proposal is accepted, without asking Hevy for it again.
    [moved] = proposals_of(world.gate.account, workout)
    assert world.accept(moved.id) is None
    assert (world.state().track(BENCH).week, hevy.asked) == (2, [name])


@pytest.mark.parametrize("asked", [HEAVIER, WARMER, POUNDS, Skip(BENCH), OWN])
def test_a_workout_that_waits_for_what_the_user_proposed_is_judged_before_it_is_accepted(
    world: World, hevy: Watched, asked: Asked
) -> None:
    """The proposal holds the track, so the workout was held for it and is stale afterwards."""
    proposal = world.propose(asked)
    name = announced(world, hevy)
    assert world.accept(proposal) is None
    workout = record(world.gate.account, name)
    assert (workout.status, workout.held, workout.queued_at) == ("held", "stale", None)
    assert hevy.asked == [name]


def test_a_workout_for_another_track_moves_it_and_the_change_goes_on(
    world: World, hevy: Watched
) -> None:
    proposal = world.propose(HEAVIER, "assistant")
    name = announced(world, hevy, SQUAT, "Squat")
    assert world.accept(proposal) is None
    [moved] = proposals_of(world.gate.account, record(world.gate.account, name))
    assert moved.status == "pending"
    assert world.accept(moved.id) is None
    assert world.state().track(SQUAT).week == 2


def test_the_own_proposal_of_a_workout_reads_no_other(world: World, hevy: Watched) -> None:
    account = world.gate.account
    squat = done_as_planned(world, SQUAT, "Squat", world.now - MINUTE)
    [moved] = proposals_of(account, deliver(account, squat, world.now))
    announced(world, hevy)
    hevy.asked.clear()
    assert world.accept(moved.id) is None
    assert hevy.asked == []


@pytest.mark.parametrize("asked", [HEAVIER, NewPreferences(dataclasses.replace(KG, tm_ratio=85))])
def test_while_a_workout_cannot_be_read_nothing_changes_and_the_next_request_goes_on(
    world: World, hevy: Watched, asked: Asked
) -> None:
    """Also for a change that writes no routine, and otherwise asks Hevy for nothing."""
    proposal = world.propose(asked)
    name = announced(world, hevy)
    before = world.stored()
    hevy.failure = SILENT
    for _ in range(MOST_ATTEMPTS + 1):
        assert world.accept(proposal) is NotAccepted.HEVY_UNAVAILABLE
    assert (world.stored(), world.writes.calls) == (before, [])
    assert record(world.gate.account, name).status == "queued"
    hevy.failure = None
    # It is not due yet, which only the worker waits for.
    assert world.accept(proposal) is None


@pytest.mark.parametrize("failure", [None, HevyError("status 400")], ids=["gone", "refused"])
def test_a_workout_that_cannot_be_read_at_all_holds_up_one_request(
    world: World, hevy: Watched, failure: HevyError | None
) -> None:
    proposal = world.propose(HEAVIER)
    name = announced(world, hevy)
    hevy.workouts.clear()
    hevy.failure = failure
    before = world.stored()
    assert world.accept(proposal) is NotAccepted.HEVY_UNAVAILABLE
    assert (world.stored(), record(world.gate.account, name).status) == (before, "failed")
    assert world.accept(proposal) is None


def test_without_access_to_hevy_the_answer_says_so_and_nothing_changes(
    world: World, hevy: Watched
) -> None:
    proposal = world.propose(NewPreferences(dataclasses.replace(KG, tm_ratio=85)))
    announced(world, hevy)
    world.oauth = ScriptedHevy(REFUSED)
    with world.sessions.begin() as session:
        session.execute(update(HevyConnection).values(access_expires_at=world.now))
    before = world.stored()
    assert world.accept(proposal) is NotAccepted.HEVY_NOT_CONNECTED
    assert world.stored() == before


def test_a_request_judges_so_many_and_the_next_the_rest(
    world: World, hevy: Watched, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(draining, "MOST_BEFORE_A_CHANGE", 2)
    names = [f"w{minute}" for minute in (3, 2, 1)]
    for minute, name in zip((3, 2, 1), names, strict=True):
        at = world.now - minute * MINUTE
        hevy.workouts.append(done_as_planned(world, SQUAT, "Squat", at, name))
        announce(world.sessions, name)
    proposal = world.propose(HEAVIER)
    assert world.accept(proposal) is NotAccepted.HEVY_UNAVAILABLE
    assert hevy.asked == names[:2]
    assert world.accept(proposal) is None
    assert hevy.asked == names


def test_a_request_judges_ten(world: World, hevy: Watched) -> None:
    for minute in range(11, 0, -1):
        at, name = world.now - minute * MINUTE, f"w{minute}"
        hevy.workouts.append(done_as_planned(world, SQUAT, "Squat", at, name))
        announce(world.sessions, name)
    proposal = world.propose(HEAVIER)
    assert world.accept(proposal) is NotAccepted.HEVY_UNAVAILABLE
    assert hevy.asked == [f"w{minute}" for minute in range(11, 1, -1)]
    assert world.accept(proposal) is None
    assert hevy.asked[10:] == ["w1"]


def test_nothing_of_another_account_is_read_or_stands_in_the_way(
    world: World, hevy: Watched
) -> None:
    other = World(world.sessions, "user-2")
    announce(world.sessions, "theirs", "user-2")
    queue_deliveries(world.sessions, world.now, other.account)
    announce(world.sessions, "theirs-too", "user-2")
    assert world.accept(world.propose(HEAVIER)) is None
    assert hevy.asked == []
    with world.sessions() as session:
        waiting = session.scalars(select(Workout)).all()
    assert [(one.hevy_id, one.status, one.attempts) for one in waiting] == [("theirs", "queued", 0)]


def test_no_connection_is_held_while_the_waiting_workouts_are_read(
    world: World, hevy: Watched
) -> None:
    taken: list[int] = []
    hevy.meanwhile = lambda: taken.append(world.sessions.kw["bind"].pool.checkedout())
    announced(world, hevy)
    world.accept(world.propose(HEAVIER))
    assert taken == [0]


@pytest.mark.parametrize("first", ["worker", "acceptance"])
def test_a_workout_that_the_worker_reads_at_the_same_moment_is_judged_once(
    world: World, hevy: Watched, first: str
) -> None:
    proposal = world.propose(HEAVIER, "assistant")
    name = announced(world, hevy)
    account, answers = world.gate.account, []

    def the_other() -> None:
        hevy.meanwhile = lambda: None
        if first == "worker":
            answers.append(world.accept(proposal))
        else:
            drain_for(account, world.now + CLAIM_LASTS)

    hevy.meanwhile = the_other
    if first == "worker":
        drain_for(account, world.now)
    else:
        answers.append(world.accept(proposal))
    assert answers == [NotAccepted.STALE]
    assert hevy.asked == [name, name]
    workout = record(account, name)
    assert (workout.status, len(proposals_of(account, workout))) == ("proposed", 1)


def test_an_applied_proposal_that_is_accepted_again_judges_nothing(
    world: World, hevy: Watched
) -> None:
    proposal = world.propose(HEAVIER)
    assert world.accept(proposal) is None
    announced(world, hevy)
    assert world.accept(proposal) is None
    assert hevy.asked == []


def test_an_account_removed_while_its_workouts_are_read_is_gone(
    world: World, hevy: Watched
) -> None:
    def remove() -> None:
        with world.sessions.begin() as session:
            remove_account(session, "user-1")

    proposal = world.propose(HEAVIER)
    announced(world, hevy)
    hevy.meanwhile = remove
    with pytest.raises(AccountGone):
        world.accept(proposal)
