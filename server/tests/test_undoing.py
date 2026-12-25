"""Undoing the last change: what goes back, what is written, and what follows. What one write does
is in `test_accepting.py` and `test_hevy_routines.py`."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from itertools import count
from threading import Barrier
from typing import Any

import pytest
from ninety_engine.codec import from_json
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.plans import Advance
from ninety_engine.prefs import Plate, default_prefs
from ninety_engine.program import TrackSlug
from ninety_engine.state import Outcome
from ninety_engine.weights import Unit, Weight
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.hevy_access import NotConnected
from server.domain.accounts.models import SessionKind
from server.domain.changes.accepting import NotAccepted
from server.domain.changes.listing import logged
from server.domain.changes.models import Actor, Change, ChangeRoutine
from server.domain.changes.retrying import finish_what_waits
from server.domain.changes.undoing import NotUndone, undo
from server.domain.hevy_routines.describing import exercises_of
from server.domain.hevy_routines.gate import WriteRefused
from server.domain.hevy_routines.models import HevyBefore, HevyRoutine
from server.domain.proposals.calculating import (
    Asked,
    CountAnyway,
    NewPreferences,
    NewProgram,
    NewTrainingMax,
    Skip,
)
from server.domain.proposals.deciding import reject
from server.domain.proposals.models import Proposal
from server.domain.proposals.proposing import PROPOSAL_LIFETIME, mark_stale
from server.domain.settings.switches import Switches, replace_switches
from server.domain.webhooks.models import WebhookRecording
from server.domain.workouts.counting import NotCounted, propose_count
from server.domain.workouts.dry_running import DryRun, dry_run
from server.domain.workouts.models import Workout
from server.domain.workouts.recalculating import recalculate_one
from server.domain.workouts.viewing import view
from server.hevy.api import PinnedNote, RepRange, Routine, RoutineExercise, RoutineSet
from server.hevy.contents import ExerciseContent
from server.hevy.errors import HevyError
from server.tests.test_accepting import (
    BENCH,
    DEADLIFT,
    KG,
    LIFTS,
    MINUTE,
    PENDING,
    PRESS,
    SILENT,
    SQUAT,
    START,
    WRITTEN,
    Steps,
    World,
    recorded,
    without_exercises,
)
from server.tests.test_hevy_routines import USERS_ROUTINE, Died
from server.tests.test_workouts_and_changes import done_as_planned, trained
from server.tests.workouts import announce, deliver, drain_for, record

HOUR = timedelta(hours=1)
REFUSED = HevyError("Hevy refused a write with 400")


class UndoWorld(World):
    def undo(self, change_id: int, by: Actor = "user") -> int | NotUndone:
        return undo(self.gate, change_id, by, self.clock)

    def undone(self, change_id: int) -> int:
        undo_id = self.undo(change_id)
        assert isinstance(undo_id, int), undo_id
        return undo_id

    def made(self, asked: Asked) -> int:
        """The change that accepting it makes."""
        proposal = self.propose(asked)
        assert self.accept(proposal) is None
        self.now += MINUTE
        return self.change(proposal).id

    def entries(self, change_id: int) -> dict[str, ChangeRoutine]:
        with self.sessions() as session:
            asked = select(ChangeRoutine).where(ChangeRoutine.change_id == change_id)
            return {entry.session: entry for entry in session.scalars(asked)}

    def ends(self, change_id: int) -> dict[str, tuple[str, str | None]]:
        return {slug: (one.hevy, one.failure) for slug, one in self.entries(change_id).items()}

    def pending(self) -> int:
        with self.sessions() as session:
            return session.scalars(select(Proposal.id).where(Proposal.status == "pending")).one()

    def reject(self, proposal_id: int) -> None:
        with self.sessions.begin() as session:
            proposal = session.get_one(Proposal, proposal_id)
            assert reject(session, proposal, "user", self.now) is None

    def work(self) -> None:
        finish_what_waits(self.sessions, lambda *_: self.gate, self.clock)

    def change_routine(self, title: str, edit: Callable[[Routine], Routine]) -> Routine:
        routine = self.ours()[title]
        edited = edit(routine)
        self.hevy.stored_routines[self.hevy.stored_routines.index(routine)] = edited
        return edited

    def held(self) -> dict[str, tuple[ExerciseContent, ...]]:
        return {title: exercises_of(one) for title, one in self.ours().items()}

    def stands(self) -> object:
        """The program, but for when each track was opened."""
        row, state = self.program(), self.state()
        tracks = [replace(track, opened_at=START) for track in state.tracks]
        return tracks, row.preferences, row.demo, row.created_at


@pytest.fixture
def world(sessions: sessionmaker[Session]) -> Iterator[UndoWorld]:
    world = UndoWorld(sessions)
    world.with_program()
    yield world
    with sessions.begin() as session:
        session.execute(delete(WebhookRecording))


def made_their_own(routine: Routine) -> Routine:
    """All a user can put in a routine, and Ninety never plans."""
    first, *others = routine.exercises[0].sets
    ranged = first.model_copy(update={"rep_range": RepRange(start=8, end=12), "reps": None})
    notes = (*routine.exercises[0].pinned_notes, PinnedNote(content="Belt"))
    lift = routine.exercises[0].model_copy(
        update={"sets": (ranged, *others), "pinned_notes": notes}
    )
    carry = RoutineExercise(
        index=1,
        title="Carry",
        exercise_template_id="CARRY",
        sets=(
            RoutineSet(index=0, type="dropset", weight_kg=24, distance_meters=40),
            RoutineSet(index=1, type="failure", duration_seconds=60),
        ),
    )
    return routine.model_copy(
        update={"title": f"My {routine.title.lower()}", "exercises": (lift, carry)}
    )


POUNDS = NewPreferences(default_prefs(FIVE_THREE_ONE, Unit.LB))
WITHOUT_WARMUP = NewPreferences(replace(KG, warmup=False))
ENTERED: dict[str, Any] = {lift: Weight(100, Unit.KG) for lift in LIFTS}
HEAVIER = NewTrainingMax(SQUAT, Weight(150, Unit.KG))


@pytest.mark.parametrize(
    ("asked", "planned"),
    [
        (Skip(SQUAT), [SQUAT]),
        (HEAVIER, [SQUAT]),
        (WITHOUT_WARMUP, LIFTS),
        (POUNDS, LIFTS),
        (NewProgram("531", KG, ENTERED), LIFTS),
        ("a workout", [SQUAT]),
        ("a workout counted by hand", [SQUAT]),
    ],
    ids=["skip", "training max", "preferences", "unit", "program", "workout", "by hand"],
)
def test_an_undo_puts_back_the_program_and_what_the_user_had_done_as_planned(
    world: UndoWorld, asked: Any, planned: list[str]
) -> None:
    for title in list(world.ours()):
        world.change_routine(title, made_their_own)
    if isinstance(asked, str):
        world.now += HOUR
        done = done_as_planned(world, SQUAT, "My squat", world.now - MINUTE)
        if asked != "a workout":
            done = done_as_planned(world, SQUAT, "My squat", world.now - MINUTE, sets="20x5")
        workout = deliver(world.gate.account, done, world.now)
        asked = CountAnyway(workout.id, SQUAT, Outcome.COMPLETE, done.start_time, world.state())
        if workout.status == "proposed":
            asked = None
    before, held, opened = world.stands(), world.held(), world.state()
    if asked is None:
        proposal = world.pending()
        assert world.accept(proposal) is None
        change = world.change(proposal).id
        world.now += MINUTE
    else:
        change = world.made(asked)
    assert world.stands() != before
    assert world.held() != held
    world.writes.calls.clear()
    made = world.undone(change)
    assert (world.stands(), world.held()) == (before, held)
    assert world.writes.calls == ["update"] * len(planned)
    assert world.ends(made) == dict.fromkeys(planned, WRITTEN)
    for lift in LIFTS:
        row = world.owed(lift)
        assert row.hevy == "written"
        assert (row.change_id == made) == (lift in planned)
        at = world.now if lift in planned else opened.track(lift).opened_at
        assert world.state().track(lift).opened_at == at
    with world.sessions() as session:
        [entry] = logged(session, world.account, [session.get_one(Change, made)])
        undone = session.get_one(Change, change)
    assert (entry.change.kind, entry.change.undoes, entry.change.proposal_id) == (
        "undo",
        change,
        None,
    )
    assert entry.change.workout_id == undone.workout_id
    # It reads like any other change: from the program as it was undone to the one before.
    assert entry.change.state_before is not None and undone.state_before is not None
    assert entry.change.state_before["tracks"] != undone.state_before["tracks"]
    assert entry.change.preferences_before == undone.preferences_after
    assert entry.change.routines_before == {one["session"]: one for one in undone.result["plans"]}
    assert entry.change.result["state"] == world.program().state


def test_a_change_that_wrote_no_routine_is_undone_without_hevy(world: UndoWorld) -> None:
    before = world.stands()
    plates = (*KG.plates, Plate(Weight(50, Unit.KG)))
    change = world.made(NewPreferences(replace(KG, plates=plates)))
    world.hevy.before = lambda: pytest.fail("Hevy must not be asked")
    made = world.undone(change)
    assert (world.stands(), world.ends(made)) == (before, {})


# What is written back


def test_what_goes_back_is_from_before_the_change_and_not_from_its_last_write(
    world: UndoWorld,
) -> None:
    theirs = world.change_routine("Squat", made_their_own)
    proposal = world.propose(Skip(SQUAT))
    world.writes.fail_at[0] = ("after", SILENT)
    world.accept(proposal)
    world.train("Squat")
    world.now += MINUTE
    world.accept(proposal)
    world.undone(world.change(proposal).id)
    assert world.held()["My squat"] == exercises_of(theirs)


def test_a_change_that_wrote_nothing_leaves_the_routine_as_the_user_has_it(
    world: UndoWorld,
) -> None:
    proposal = world.propose(Skip(SQUAT))
    world.writes.fail_at[0] = ("before", REFUSED)
    world.accept(proposal)
    theirs = world.change_routine("Squat", made_their_own)
    world.writes.calls.clear()
    made = world.undone(world.change(proposal).id)
    assert (world.writes.calls, world.ends(made)) == ([], {SQUAT: WRITTEN})
    assert world.held()["My squat"] == exercises_of(theirs)
    assert world.state().track(SQUAT).week == 1


def test_a_routine_that_was_gone_before_the_change_stays_with_the_plan_before_it(
    world: UndoWorld,
) -> None:
    squat = world.ours()["Squat"]
    world.hevy.stored_routines.remove(squat)
    change = world.made(Skip(SQUAT))
    [created] = world.entries(change).values()
    assert (created.created, created.held_before) == (True, None)
    made = world.undone(change)
    assert world.ends(made) == {SQUAT: WRITTEN}
    assert world.held()["Squat"] == exercises_of(squat)


def test_a_routine_that_hevy_held_with_older_numbers_gets_the_plan_before_the_change(
    world: UndoWorld,
) -> None:
    skipped = world.propose(Skip(SQUAT))
    world.writes.fail_at[0] = ("before", REFUSED)
    world.accept(skipped)
    # Week 2 is not in Hevy when the next change writes over week 1.
    before = world.stands()
    world.undone(world.made(HEAVIER))
    assert world.stands() == before
    planned = world.owed(SQUAT).written_plan
    assert planned == world.change(skipped).result["plans"][0]
    [note] = world.ours()["Squat"].exercises[0].pinned_notes
    assert note.content.startswith("Cycle 1, week 2")


def test_a_change_that_never_read_the_routine_leaves_it_alone(world: UndoWorld) -> None:
    theirs = world.change_routine("Squat", made_their_own)
    proposal = world.propose(Skip(SQUAT))

    def answer_once() -> None:
        world.hevy.before = fail

    def fail() -> None:
        raise SILENT

    world.hevy.before = answer_once
    world.accept(proposal)
    world.hevy.before = lambda: None
    [entry] = world.results(proposal).values()
    assert (entry.hevy, entry.read_at) == ("pending", None)
    world.writes.calls.clear()
    made = world.undone(world.change(proposal).id)
    assert (world.writes.calls, world.ends(made)) == ([], {SQUAT: WRITTEN})
    assert world.held()["My squat"] == exercises_of(theirs)


def test_a_change_after_an_undo_compares_with_what_the_undo_wrote(world: UndoWorld) -> None:
    world.change_routine("Squat", made_their_own)
    first = world.made(Skip(SQUAT))
    assert world.entries(first)[SQUAT].differed
    world.undone(first)
    plan = world.owed(SQUAT).written_plan
    start = world.stands(), world.held()
    # Nobody has touched it since.
    second = world.made(HEAVIER)
    assert not world.entries(second)[SQUAT].differed
    with world.sessions() as session:
        assert session.get_one(Change, second).routines_before == {SQUAT: plan}
    # The plan of the second change took the place of what the undo wrote.
    third = world.made(Skip(SQUAT))
    assert not world.entries(third)[SQUAT].differed
    world.undone(third)
    world.undone(second)
    assert (world.stands(), world.held()) == start
    world.train("My squat")
    assert world.entries(world.made(HEAVIER))[SQUAT].differed


def test_what_an_undo_left_alone_is_still_what_was_written_before(world: UndoWorld) -> None:
    world.change_routine("Squat", made_their_own)
    world.undone(world.made(Skip(SQUAT)))
    refused = world.propose(HEAVIER)
    world.writes.fail_at[len(world.writes.calls)] = ("before", REFUSED)
    world.accept(refused)
    world.undone(world.change(refused).id)
    assert not world.entries(world.made(Skip(SQUAT)))[SQUAT].differed


def test_another_routine_that_hevy_does_not_hold_says_nothing_about_this_one(
    world: UndoWorld,
) -> None:
    theirs = world.change_routine("Squat", made_their_own)
    benched = world.propose(Skip(BENCH))
    world.writes.fail_at[0] = ("before", REFUSED)
    world.accept(benched)
    world.undone(world.made(Skip(SQUAT)))
    assert world.held()["My squat"] == exercises_of(theirs)


def test_what_hevy_refused_somebody_else_says_nothing_about_this_account(
    world: UndoWorld, sessions: sessionmaker[Session]
) -> None:
    theirs = world.change_routine("Squat", made_their_own)
    other = UndoWorld(sessions, "user-2")
    other.with_program()
    refused = other.propose(Skip(SQUAT))
    other.writes.fail_at[0] = ("before", REFUSED)
    other.accept(refused)
    assert other.ended(refused) == {SQUAT: ("failed", "hevy_refused")}
    world.undone(world.made(Skip(SQUAT)))
    assert world.held()["My squat"] == exercises_of(theirs)


def test_a_release_that_words_plans_differently_does_not_lose_what_the_user_had(
    world: UndoWorld,
) -> None:
    theirs = world.change_routine("Squat", made_their_own)
    change = world.made(Skip(SQUAT))
    with world.sessions.begin() as session:
        # What an older release had written of the same plan.
        worded = text(
            "UPDATE changes SET"
            " routines_before = replace(routines_before::text, 'TM', 'Max')::jsonb"
        )
        session.execute(worded)
    world.undone(change)
    assert world.held()["My squat"] == exercises_of(theirs)


def test_a_routine_removed_after_the_change_is_created_as_it_was(world: UndoWorld) -> None:
    theirs = world.change_routine("Squat", made_their_own)
    change = world.made(Skip(SQUAT))
    world.hevy.stored_routines.remove(world.ours()["Squat"])
    [entry] = world.entries(world.undone(change)).values()
    assert (entry.hevy, entry.created) == ("written", True)
    assert world.held()["My squat"] == exercises_of(theirs)


def test_an_undo_that_arrived_without_an_answer_is_not_sent_again(world: UndoWorld) -> None:
    world.change_routine("Squat", made_their_own)
    change = world.made(Skip(SQUAT))
    skipped = world.ours()["Squat"]
    world.writes.calls.clear()
    world.writes.fail_at[0] = ("after", SILENT)
    made = world.undone(change)
    assert world.ends(made) == {SQUAT: PENDING}
    world.now += MINUTE
    assert world.undone(change) == made
    assert (world.writes.calls, world.ends(made)) == (["update"], {SQUAT: WRITTEN})
    [entry] = world.entries(made).values()
    assert entry.replaced == entry.held_before == skipped.model_dump(mode="json")
    assert world.state().track(SQUAT).opened_at == world.now


def test_the_worker_finishes_an_undo_and_never_the_change_it_undid(world: UndoWorld) -> None:
    held = world.held()
    proposal = world.propose(Skip(SQUAT))
    world.writes.fail_at = {0: ("after", SILENT), 1: ("before", SILENT)}
    world.accept(proposal)
    change = world.change(proposal).id
    made = world.undone(change)
    assert (world.ends(change), world.ends(made)) == ({SQUAT: PENDING}, {SQUAT: PENDING})
    world.now += HOUR
    world.work()
    assert world.ends(change) == {SQUAT: ("failed", "taken_over")}
    assert world.ends(made) == {SQUAT: WRITTEN}
    assert world.held() == held
    for _ in range(3):
        world.now += HOUR
        world.work()
    assert world.held() == held


@pytest.mark.parametrize("finishing", [False, True], ids=["undoing", "finishing"])
def test_an_undo_never_writes_a_routine_that_is_not_ninetys(
    world: UndoWorld, finishing: bool
) -> None:
    change = world.made(Skip(SQUAT))
    if finishing:
        world.writes.fail_at[len(world.writes.calls)] = ("before", SILENT)
        world.undone(change)
    with world.sessions.begin() as session:
        squat = update(HevyRoutine).where(HevyRoutine.session == SQUAT)
        session.execute(squat.values(hevy_id="users-routine"))
    calls = list(world.writes.calls)
    with pytest.raises(WriteRefused):
        world.undo(change)
    assert world.writes.calls == calls
    assert USERS_ROUTINE in world.hevy.stored_routines


# Which change, and for whom


def test_undoing_walks_back_one_change_at_a_time_and_never_over_the_first(
    world: UndoWorld,
) -> None:
    first = world.change(world.first_proposal()).id
    start = world.stands(), world.held()
    skipped = world.made(Skip(SQUAT))
    middle = world.stands(), world.held()
    lighter = world.made(NewTrainingMax(BENCH, Weight(60, Unit.KG)))
    for older in (first, skipped):
        assert world.undo(older) is NotUndone.NOT_UNDOABLE
    made = world.undone(lighter)
    assert (world.stands(), world.held()) == middle
    assert world.undo(made) is NotUndone.NOT_UNDOABLE
    world.undone(skipped)
    assert (world.stands(), world.held()) == start
    assert world.undo(first) is NotUndone.NOT_UNDOABLE


def test_a_program_that_was_replaced_starts_when_it_did(world: UndoWorld) -> None:
    created = [world.program().created_at]
    for _ in range(2):
        world.made(NewProgram("531", KG, ENTERED))
        created.append(world.program().created_at)
    assert len(set(created)) == 3
    with world.sessions() as session:
        made = session.scalars(select(Change.id).order_by(Change.id.desc())).all()
    for change, start in zip(made, created[1::-1], strict=False):
        world.undone(change)
        assert world.program().created_at == start


def test_what_was_changed_and_undone_in_between_does_not_say_when_a_program_started(
    world: UndoWorld,
) -> None:
    created = world.program().created_at
    world.made(Skip(SQUAT))
    world.undone(world.made(NewProgram("531", KG, ENTERED)))
    assert world.program().created_at == created
    world.undone(world.made(NewProgram("531", KG, ENTERED)))
    assert world.program().created_at == created


def test_a_lift_that_a_late_write_opened_stays_open_from_then(world: UndoWorld) -> None:
    benched = world.propose(Skip(BENCH))
    world.writes.fail_at[0] = ("before", SILENT)
    world.accept(benched)
    change = world.made(Skip(SQUAT))
    world.accept(benched)
    opened = world.state().track(BENCH).opened_at
    world.now += MINUTE
    world.undone(change)
    assert world.state().track(BENCH).opened_at == opened == world.now - MINUTE


def test_undoing_again_answers_with_the_undo_that_was_made(world: UndoWorld) -> None:
    change = world.made(Skip(SQUAT))
    made = world.undone(change)
    # Whatever has been accepted since.
    world.made(Skip(BENCH))
    stored = world.stored()
    world.hevy.before = lambda: pytest.fail("Hevy must not be asked")
    assert world.undone(change) == made
    assert world.stored() == stored


def test_an_assistant_undoes_only_while_the_user_lets_it(world: UndoWorld) -> None:
    def switch(on: bool) -> None:
        with world.sessions.begin() as session:
            replace_switches(session, world.account, Switches(mcp_writes=on))

    change = world.made(Skip(SQUAT))
    stored = world.stored()
    assert world.undo(change, "assistant") is NotUndone.MCP_WRITES_OFF
    switch(True)
    # Asked again after Hevy answered.
    world.hevy.before = lambda: switch(False)
    assert world.undo(change, "assistant") is NotUndone.MCP_WRITES_OFF
    assert world.stored() == stored
    world.hevy.before = lambda: None
    switch(True)
    made = world.undo(change, "assistant")
    assert isinstance(made, int)
    with world.sessions() as session:
        assert session.get_one(Change, made).applied_by == "assistant"
    switch(False)
    assert world.undo(change, "assistant") is NotUndone.MCP_WRITES_OFF


def test_an_assistant_does_not_undo_the_first_change_either(world: UndoWorld) -> None:
    with world.sessions.begin() as session:
        replace_switches(session, world.account, Switches(mcp_writes=True))
    stored = world.stored()
    first = world.change(world.first_proposal()).id
    assert world.undo(first, "assistant") is NotUndone.NOT_UNDOABLE
    assert (world.stored(), world.writes.calls) == (stored, [])


def test_an_undo_by_an_assistant_is_never_the_first_write_to_hevy(
    sessions: sessionmaker[Session],
) -> None:
    """Of the program and of the change that is undone nothing reached Hevy, for want of an
    exercise. The undo writes the plan from before the change, and would create the routine."""
    world = UndoWorld(sessions)
    with sessions.begin() as session:
        replace_switches(session, world.account, Switches(mcp_writes=True))
    without_exercises(world)
    templates, world.hevy.templates = world.hevy.templates, []
    change = world.made(Skip(SQUAT))
    world.hevy.templates = templates
    stored = world.stored()
    world.hevy.before = lambda: pytest.fail("Hevy must not be asked")
    assert world.undo(change, "assistant") is NotUndone.FOR_THE_USER
    assert (world.stored(), world.writes.calls) == (stored, [])
    assert world.counted(HevyBefore) == 0
    world.hevy.before = lambda: None
    made = world.undone(change)
    assert (world.writes.calls, world.ends(made)) == (
        ["folder", "create", "update"],
        {SQUAT: WRITTEN},
    )
    assert world.counted(HevyBefore) == 1


def test_a_change_of_somebody_else_is_not_there(
    world: UndoWorld, sessions: sessionmaker[Session]
) -> None:
    other = UndoWorld(sessions, "user-2")
    other.with_program()
    theirs = other.made(Skip(SQUAT))
    assert world.undo(theirs) is NotUndone.NOT_FOUND
    assert world.undo(10**12) is NotUndone.NOT_FOUND
    other.undone(theirs)
    assert world.undo(theirs) is NotUndone.NOT_FOUND


@pytest.mark.parametrize(
    ("failure", "answer"),
    [
        (SILENT, NotUndone.HEVY_UNAVAILABLE),
        (REFUSED, NotUndone.HEVY_UNAVAILABLE),
        (NotConnected(), NotUndone.HEVY_NOT_CONNECTED),
    ],
    ids=["silent", "refusing", "lost"],
)
def test_nothing_is_undone_when_hevy_cannot_be_reached(
    world: UndoWorld, failure: Exception, answer: NotUndone
) -> None:
    change = world.made(Skip(SQUAT))
    stored = world.stored()

    def fail() -> None:
        raise failure

    world.hevy.before = fail
    world.writes.calls.clear()
    assert world.undo(change) is answer
    assert (world.stored(), world.writes.calls) == (stored, [])


# What follows


def test_proposals_for_the_undone_lift_end_and_the_others_go_on(world: UndoWorld) -> None:
    change = world.made(Skip(SQUAT))
    world.now += HOUR
    squats, moved = trained(world, SQUAT, "Squat", world.now - MINUTE)
    benches, bench = trained(world, BENCH, "Bench press", world.now - MINUTE)
    press = world.propose(Skip(PRESS))
    world.undone(change)
    account = world.gate.account
    # In the transaction of the undo: nobody has looked since.
    assert world.proposal(moved.id).status == "stale"
    assert record(account, str(squats.hevy_id)).status == "queued"
    for waiting, lift in ((bench.id, BENCH), (press, PRESS)):
        proposal = world.proposal(waiting)
        assert (proposal.status, proposal.program_version) == ("pending", world.program().version)
        assert proposal.state_before == world.program().state
        after = from_json(Advance, proposal.result).state
        assert (after.track(lift).week, after.track(SQUAT)) == (2, world.state().track(SQUAT))
    drain_for(account, world.now)
    # It was done on the plan that was undone.
    judged = record(account, str(squats.hevy_id))
    assert (judged.status, judged.held) == ("held", "stale")
    assert record(account, str(benches.hevy_id)).status == "proposed"
    assert world.accept(bench.id) is None
    assert world.accept(press) is None
    assert [track.week for track in world.state().tracks] == [2, 1, 2, 1]


def test_the_workouts_that_wait_are_judged_before_the_undo(world: UndoWorld) -> None:
    change = world.made(Skip(SQUAT))
    world.now += HOUR
    bench = done_as_planned(world, BENCH, "Bench press", world.now - MINUTE)
    announce(world.sessions, bench.id)
    before = world.stored()
    # Hevy does not have it, so nobody knows what it would have moved.
    assert world.undo(change) is NotUndone.WORKOUTS_UNJUDGED
    assert world.stored() == before
    other = done_as_planned(world, DEADLIFT, "Deadlift", world.now - MINUTE)
    world.hevy.workouts.append(other)
    announce(world.sessions, other.id)
    world.undone(change)
    account = world.gate.account
    assert record(account, bench.id).status == "failed"
    assert record(account, other.id).status == "proposed"
    assert world.accept(world.pending()) is None
    assert [track.week for track in world.state().tracks] == [1, 2, 1, 1]


def recalculated(world: UndoWorld, workout: Workout) -> tuple[str, str | None]:
    views = recalculate_one(world.gate.account, workout.id, world.now, lambda _: None)
    assert isinstance(views, list), views
    return views[0].status, views[0].held


def test_an_undone_workout_counts_again_only_when_the_user_asks(world: UndoWorld) -> None:
    account = world.gate.account
    world.now += HOUR
    workout, moved = trained(world, SQUAT, "Squat", world.now - MINUTE)
    for _ in range(2):
        assert world.accept(moved.id) is None
        assert record(account, str(workout.hevy_id)).status == "counted"
        world.now += MINUTE
        world.undone(world.change(moved.id).id)
        for _ in range(3):
            drain_for(account, world.now)
        assert record(account, str(workout.hevy_id)).status == "undone"
        assert recalculated(world, workout) == ("proposed", None)
        with world.sessions() as session:
            row = session.get_one(Workout, workout.id)
            assert row.started_at is not None
            assert row.started_at < world.state().track(SQUAT).opened_at
        moved = world.proposal(world.pending())
        after = from_json(Advance, moved.result).state.track(SQUAT)
        assert (after.week, moved.workout_id) == (2, workout.id)
        # Rejected and asked for again, it is still the undone one.
        world.reject(moved.id)
        assert recalculated(world, workout) == ("proposed", None)
        moved = world.proposal(world.pending())
    assert world.accept(moved.id) is None
    assert world.state().track(SQUAT).week == 2


def test_a_dry_run_says_of_an_undone_workout_what_judging_it_again_does(world: UndoWorld) -> None:
    account = world.gate.account
    world.now += HOUR
    workout, moved = trained(world, SQUAT, "Squat", world.now - MINUTE)

    def held() -> list[str | None]:
        """Of the recorded one, and of the same one as the newest in Hevy."""
        runs = [dry_run(account, workout.id, newest, world.now) for newest in (False, True)]
        assert all(isinstance(one, DryRun) for one in runs)
        return [one.held for one in runs if isinstance(one, DryRun)]

    world.accept(moved.id)
    assert held() == ["stale", "stale"]
    world.undone(world.change(moved.id).id)
    assert held() == [None, None]
    world.made(HEAVIER)
    assert held() == ["stale", "stale"]
    assert recalculated(world, workout) == ("held", "stale")


def test_judging_an_undone_workout_again_opens_no_other_lift_earlier(world: UndoWorld) -> None:
    world.now += HOUR
    workout, moved = trained(world, SQUAT, "Squat", world.now - MINUTE)
    world.accept(moved.id)
    world.undone(world.change(moved.id).id)
    world.undone(world.made(NewTrainingMax(BENCH, Weight(60, Unit.KG))))
    bench = world.state().track(BENCH)
    assert recalculated(world, workout) == ("proposed", None)
    assert world.accept(world.pending()) is None
    assert world.state().track(BENCH) == bench


@pytest.mark.parametrize("since", [HEAVIER, Skip(SQUAT)], ids=["training max", "week"])
def test_an_undone_workout_is_stale_once_its_lift_stands_elsewhere(
    world: UndoWorld, since: Asked
) -> None:
    world.now += HOUR
    workout, moved = trained(world, SQUAT, "Squat", world.now - MINUTE)
    world.accept(moved.id)
    world.undone(world.change(moved.id).id)
    world.made(Skip(DEADLIFT))
    assert recalculated(world, workout) == ("proposed", None)
    world.reject(world.pending())
    world.made(since)
    assert recalculated(world, workout) == ("held", "stale")


def test_only_the_workout_whose_change_was_undone_is_excepted(world: UndoWorld) -> None:
    account = world.gate.account
    world.now += HOUR
    _, moved = trained(world, SQUAT, "Squat", world.now - 2 * MINUTE)
    waiting = deliver(
        account, done_as_planned(world, SQUAT, "Squat", world.now - MINUTE, "x"), world.now
    )
    assert waiting.held == "awaiting_decision"
    world.accept(moved.id)
    world.undone(world.change(moved.id).id)
    assert recalculated(world, waiting) == ("held", "stale")


# Counting by hand again


def by_hand(
    world: UndoWorld, workout: Workout, lift: TrackSlug = SQUAT, by: SessionKind = "user"
) -> object:
    """The ID of the proposal, or why there is none."""
    with world.sessions.begin() as session:
        answer = propose_count(
            session, world.account, by, workout.id, lift, Outcome.COMPLETE, world.now
        )
        return answer.id if isinstance(answer, Proposal) else answer


def seen(world: UndoWorld, workout: Workout) -> tuple[str, str | None, bool]:
    with world.sessions.begin() as session:
        mark_stale(session, world.account, world.now)
        [one] = view(session, world.account, [session.get_one(Workout, workout.id)])
        return one.status, one.held, one.can_count


def counted_and_undone(world: UndoWorld, workout: Workout, lift: TrackSlug = SQUAT) -> None:
    proposal = by_hand(world, workout, lift)
    assert isinstance(proposal, int), proposal
    assert world.accept(proposal) is None
    assert seen(world, workout) == ("counted", None, False)
    world.now += MINUTE
    world.undone(world.change(proposal).id)
    world.now += MINUTE


@pytest.fixture
def partial(world: UndoWorld) -> Workout:
    """One that moves nothing by itself."""
    world.now += HOUR
    done = done_as_planned(world, SQUAT, "Squat", world.now - MINUTE, sets="20x5")
    workout = deliver(world.gate.account, done, world.now)
    assert (workout.status, workout.held) == ("held", "partial")
    return workout


def test_a_count_by_hand_that_was_undone_can_be_made_again(
    world: UndoWorld, partial: Workout
) -> None:
    for _ in range(2):
        counted_and_undone(world, partial)
        assert seen(world, partial) == ("undone", None, True)
    # Read again, it is held for what it was held for, and can be counted all the same.
    assert recalculated(world, partial) == ("held", "partial")
    assert seen(world, partial) == ("held", "partial", True)
    proposal = by_hand(world, partial)
    assert isinstance(proposal, int)
    assert world.accept(proposal) is None
    assert world.state().track(SQUAT).week == 2


def test_a_second_count_that_expires_leaves_the_workout_undone(
    world: UndoWorld, partial: Workout
) -> None:
    counted_and_undone(world, partial)
    assert isinstance(by_hand(world, partial, by="assistant"), int)
    assert seen(world, partial) == ("undone", None, True)
    assert isinstance(by_hand(world, partial), int)
    assert seen(world, partial) == ("proposed", None, False)
    world.now += PROPOSAL_LIFETIME
    assert seen(world, partial) == ("undone", None, True)


def test_an_undone_count_is_closed_once_its_lift_stands_elsewhere(
    world: UndoWorld, partial: Workout
) -> None:
    counted_and_undone(world, partial)
    world.made(HEAVIER)
    assert seen(world, partial) == ("undone", None, False)
    assert by_hand(world, partial) is NotCounted.CLOSED


def test_what_the_engine_counted_is_not_counted_by_hand_after_an_undo(world: UndoWorld) -> None:
    world.now += HOUR
    workout, moved = trained(world, SQUAT, "Squat", world.now - MINUTE)
    world.accept(moved.id)
    world.undone(world.change(moved.id).id)
    assert seen(world, workout) == ("undone", None, False)
    assert by_hand(world, workout) is NotCounted.CLOSED


def test_only_the_lift_that_was_counted_is_open_for_it_again(world: UndoWorld) -> None:
    world.now += HOUR
    done = done_as_planned(world, SQUAT, "Squat", world.now - MINUTE)
    workout = deliver(world.gate.account, done.model_copy(update={"routine_id": None}), world.now)
    assert workout.held == "not_ninety"
    counted_and_undone(world, workout)
    # The bench stands where it stood, and was opened later.
    world.undone(world.made(NewTrainingMax(BENCH, Weight(60, Unit.KG))))
    assert by_hand(world, workout, BENCH) is NotCounted.CLOSED
    assert isinstance(by_hand(world, workout), int)


def test_a_count_for_another_lift_after_an_undo_opens_the_first_no_earlier(
    world: UndoWorld,
) -> None:
    world.now += HOUR
    done = done_as_planned(world, SQUAT, "Squat", world.now - MINUTE)
    workout = deliver(world.gate.account, done.model_copy(update={"routine_id": None}), world.now)
    counted_and_undone(world, workout)
    squat = world.state().track(SQUAT)
    proposal = by_hand(world, workout, BENCH)
    assert isinstance(proposal, int)
    assert world.accept(proposal) is None
    assert (world.state().track(BENCH).week, world.state().track(SQUAT)) == (2, squat)


def test_it_is_the_last_change_that_says_whether_it_was_counted_by_hand(
    world: UndoWorld, partial: Workout
) -> None:
    counted_and_undone(world, partial)
    assert partial.started_at is not None
    corrected = done_as_planned(world, SQUAT, "Squat", partial.started_at)
    world.hevy.workouts[:] = [corrected.model_copy(update={"id": partial.hevy_id})]
    assert recalculated(world, partial) == ("proposed", None)
    proposal = world.pending()
    assert world.accept(proposal) is None
    world.undone(world.change(proposal).id)
    assert seen(world, partial) == ("undone", None, False)


# At once, and where it can stop


def test_two_undos_at_once_make_one(world: UndoWorld) -> None:
    held = world.held()
    change = world.made(Skip(SQUAT))
    world.writes.calls.clear()
    together = Barrier(2, timeout=10)

    def go() -> int | NotUndone:
        together.wait()
        return world.undo(change)

    with ThreadPoolExecutor(2) as threads:
        first, second = [one.result(30) for one in [threads.submit(go) for _ in "ab"]]
    assert first == second
    with world.sessions() as session:
        undos = select(func.count()).select_from(Change).where(Change.kind == "undo")
        assert session.scalar(undos) == 1
    assert (world.writes.calls, world.held()) == (["update"], held)


def test_a_change_accepted_meanwhile_is_not_undone_unseen(world: UndoWorld) -> None:
    change, bench = world.made(Skip(SQUAT)), world.propose(Skip(BENCH))

    def accept() -> None:
        world.hevy.before = lambda: None
        assert world.accept(bench) is None

    world.hevy.before = accept
    assert world.undo(change) is NotUndone.NOT_UNDOABLE
    assert [world.state().track(lift).week for lift in (SQUAT, BENCH)] == [2, 2]


def test_a_change_that_is_still_being_written_is_undone_after_it(world: UndoWorld) -> None:
    held = world.held()
    proposal = world.propose(Skip(SQUAT))
    made: list[int] = []

    def meanwhile(_: str) -> None:
        world.writes.meanwhile = lambda _: None
        made.append(world.undone(world.change(proposal).id))
        assert world.ends(made[0]) == {SQUAT: PENDING}

    world.writes.meanwhile = meanwhile
    world.accept(proposal)
    assert world.held() != held
    world.now += HOUR
    world.work()
    assert (world.ends(made[0]), world.held()) == ({SQUAT: WRITTEN}, held)


def test_a_proposal_of_the_undone_lift_cannot_be_accepted_any_more(world: UndoWorld) -> None:
    change = world.made(Skip(SQUAT))
    again = world.propose(Skip(SQUAT))
    world.undone(change)
    assert world.accept(again) is NotAccepted.STALE


@pytest.fixture
def new_world(sessions: sessionmaker[Session]) -> Iterator[Callable[[], UndoWorld]]:
    made = count()
    yield lambda: UndoWorld(sessions, f"undoing-{next(made)}")


@pytest.mark.parametrize("by_the_worker", [False, True], ids=["again", "by the worker"])
def test_wherever_an_undo_stops_it_is_finished(
    new_world: Callable[[], UndoWorld], by_the_worker: bool
) -> None:
    def stopping_at(at: int) -> int:
        world = new_world()
        world.with_program()
        world.change_routine("Squat", made_their_own)
        before = world.stands(), world.held()
        change = world.made(Skip(SQUAT))
        skipped = world.ours()["Squat"].model_dump(mode="json")
        world.writes.calls.clear()
        steps = Steps(world, at)
        if at:
            with pytest.raises(Died):
                world.undo(change)
        else:
            world.undo(change)
        steps.stop_counting()
        recorded(world)
        world.now += 16 * MINUTE
        if by_the_worker:
            world.work()
        else:
            world.undone(change)
        with world.sessions() as session:
            made = session.scalar(select(Change.id).where(Change.undoes == change))
        if made is None:
            assert world.writes.calls == []
            assert by_the_worker
            return steps.count
        assert (world.stands(), world.held()) == before
        assert world.ends(made) == {SQUAT: WRITTEN}
        assert world.writes.calls == ["update"]
        [entry] = world.entries(made).values()
        assert entry.replaced == skipped
        return steps.count

    steps = stopping_at(0)
    assert steps > 8
    for at in range(1, steps + 1):
        stopping_at(at)
