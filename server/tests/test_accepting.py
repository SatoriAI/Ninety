"""Accepting a proposal: what moves, what Hevy is sent, and what is left at every point where it can
stop. What one routine's write does is in `test_hevy_routines.py`."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from threading import Barrier
from typing import Any

import pytest
from ninety_engine.codec import from_json
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.plans import Advance
from ninety_engine.prefs import Plate, default_prefs
from ninety_engine.state import ProgramState
from ninety_engine.weights import Unit, Weight
from pydantic import SecretStr
from sqlalchemy import Engine, event, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.hevy_access import NotConnected
from server.domain.accounts.locking import AccountGone, lock_account
from server.domain.accounts.models import Account, SessionKind
from server.domain.base import Base
from server.domain.changes.accepting import NotAccepted, accept, apply
from server.domain.changes.finishing import finish_routine
from server.domain.changes.listing import newest_changes
from server.domain.changes.models import Actor, Change, ChangeRoutine
from server.domain.changes.opening_anew import open_anew
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.hevy_routines.gate import WriteGate, WriteRefused
from server.domain.hevy_routines.models import HevyBefore, HevyRoutine
from server.domain.programs.models import Program, ProgramRoutine
from server.domain.proposals.calculating import (
    Asked,
    NewPreferences,
    NewProgram,
    NewTrainingMax,
    Skip,
)
from server.domain.proposals.deciding import reject
from server.domain.proposals.models import Proposal
from server.domain.proposals.proposing import propose
from server.domain.settings.switches import Switches, replace_switches
from server.domain.workouts.models import Workout
from server.hevy.api import PinnedNote, RepRange, Routine, RoutineFolder
from server.hevy.api_stub import HevyApiStub
from server.hevy.errors import HevyError, HevyUnavailable
from server.hevy.local_stub import own_exercises
from server.tests.accounts import remove_while_it_writes, wait_for_a_blocked_query
from server.tests.test_hevy_access import SEALER, ScriptedHevy, attach
from server.tests.test_hevy_routines import USERS_FOLDER, USERS_ROUTINE, Died, ScriptedWrites

START = datetime.now(UTC)
MINUTE = timedelta(minutes=1)
KG = default_prefs(FIVE_THREE_ONE, Unit.KG)
DEMO = NewProgram(FIVE_THREE_ONE.slug, KG, None)
PRESS, DEADLIFT, BENCH, SQUAT = (track.slug for track in FIVE_THREE_ONE.tracks)
LIFTS = [PRESS, DEADLIFT, BENCH, SQUAT]
SILENT = HevyUnavailable("no answer")
EIGHT = RepRange(start=8, end=12)


class Reads(HevyApiStub):
    """The user's Hevy, that can do something before it answers."""

    before: Callable[[], object] = staticmethod(lambda: None)

    def routines(self, access: SecretStr) -> list[Routine]:
        self.before()
        return super().routines(access)

    def routine_folders(self, access: SecretStr) -> list[RoutineFolder]:
        self.before()
        return super().routine_folders(access)


class World:
    """One account, its Hevy, and a clock that only moves by hand."""

    def __init__(self, sessions: sessionmaker[Session], user: str = "user-1") -> None:
        self.sessions, self.now = sessions, START
        self.hevy = Reads(own_exercises(), [USERS_FOLDER], [USERS_ROUTINE])
        self.writes = ScriptedWrites(self.hevy)
        with sessions.begin() as session:
            self.account = attach(session, "old", START + timedelta(days=2), user)
        self.oauth = ScriptedHevy()

    @property
    def gate(self) -> WriteGate:
        reads = HevyAccount(self.account, self.sessions, self.oauth, SEALER, self.hevy)
        return WriteGate(reads, self.writes)

    def clock(self) -> datetime:
        return self.now

    def propose(self, asked: Asked, by: Any = "user") -> int:
        with self.sessions.begin() as session:
            proposal = propose(session, self.account, by, asked, self.now)
            assert isinstance(proposal, Proposal), proposal
            return proposal.id

    def accept(self, proposal_id: int, by: Actor = "user") -> NotAccepted | None:
        return accept(self.gate, proposal_id, by, self.clock)

    def with_program(self) -> "World":
        assert self.accept(self.propose(DEMO)) is None
        self.now += MINUTE
        self.writes.calls.clear()
        return self

    def change(self, proposal_id: int) -> Change:
        with self.sessions() as session:
            return session.scalars(select(Change).where(Change.proposal_id == proposal_id)).one()

    def results(self, proposal_id: int) -> dict[str, ChangeRoutine]:
        change_id = self.change(proposal_id).id
        with self.sessions() as session:
            asked = select(ChangeRoutine).where(ChangeRoutine.change_id == change_id)
            return {entry.session: entry for entry in session.scalars(asked)}

    def ended(self, proposal_id: int) -> dict[str, tuple[str, str | None]]:
        return {k: (v.hevy, v.failure) for k, v in self.results(proposal_id).items()}

    def owed(self, slug: str) -> ProgramRoutine:
        with self.sessions() as session:
            return session.get_one(ProgramRoutine, (self.account, slug))

    def program(self) -> Program:
        with self.sessions() as session:
            return session.get_one(Program, self.account)

    def state(self) -> ProgramState:
        return from_json(ProgramState, self.program().state)

    def proposal(self, proposal_id: int) -> Proposal:
        with self.sessions() as session:
            return session.get_one(Proposal, proposal_id)

    def ours(self) -> dict[str, Routine]:
        ours = [one for one in self.hevy.stored_routines if one.id != "users-routine"]
        assert len({one.title for one in ours}) == len(ours)
        return {one.title: one for one in ours}

    def train(self, title: str) -> Routine:
        """What a finished workout leaves in the routine: one set fewer than was planned."""
        routine = self.ours()[title]
        sets = routine.exercises[0].sets[:-1]
        done = routine.exercises[0].model_copy(update={"sets": sets})
        trained = routine.model_copy(update={"exercises": (done,)})
        self.hevy.stored_routines[self.hevy.stored_routines.index(routine)] = trained
        return trained

    def counted(self, model: type[Base]) -> int:
        rows = select(func.count()).select_from(model)
        with self.sessions() as session:
            return session.scalar(rows.where(model.__table__.c.account_id == self.account)) or 0

    def first_proposal(self) -> int:
        with self.sessions() as session:
            return session.scalars(select(func.min(Proposal.id))).one()

    def stored(self) -> list[str]:
        """Everything that accepting could move."""
        tables = ("programs", "program_routines", "changes", "change_routines", "hevy_routines")
        with self.sessions() as session:
            rows = [str(row) for t in tables for row in session.execute(text(f"SELECT * FROM {t}"))]
            rows += session.scalars(select(Proposal.status)).all()
        return rows


@pytest.fixture
def world(sessions: sessionmaker[Session]) -> World:
    return World(sessions)


WRITTEN, PENDING = ("written", None), ("pending", None)


def test_accepting_a_program_creates_its_routines_and_records_the_change(world: World) -> None:
    proposal = world.propose(DEMO)
    world.now += MINUTE
    assert world.accept(proposal) is None
    assert list(world.ours()) == ["Overhead press", "Deadlift", "Bench press", "Squat"]
    assert world.ended(proposal) == dict.fromkeys(LIFTS, WRITTEN)
    for slug, entry in world.results(proposal).items():
        assert (entry.created, entry.differed, entry.replaced) == (True, False, None)
        assert entry.written_at == world.now
        row = world.owed(slug)
        assert (row.change_id, row.hevy, row.written_at) == (entry.change_id, "written", world.now)
    change = world.change(proposal)
    assert (change.kind, change.applied_by, change.state_before) == ("program", "user", None)
    calculated = world.proposal(proposal).result
    assert change.result == calculated | {"state": world.program().state}
    # Once by the change, and once by each routine that was written.
    assert world.program().version == 5
    assert {track.opened_at for track in world.state().tracks} == {world.now}
    assert world.proposal(proposal).status == "applied"


def test_accepting_a_change_writes_only_its_routine_and_keeps_what_it_replaced(
    world: World,
) -> None:
    world.with_program()
    before, state = world.ours(), world.state()
    proposal = world.propose(Skip(SQUAT))
    world.now += MINUTE
    assert world.accept(proposal) is None
    assert world.writes.calls == ["update"]
    after = world.ours()
    assert {title for title in after if after[title].exercises != before[title].exercises} == {
        "Squat"
    }
    [entry] = world.results(proposal).values()
    assert entry.replaced == before["Squat"].model_dump(mode="json")
    assert (entry.created, entry.differed) == (False, False)
    squat = world.state().track(SQUAT)
    assert (squat.week, squat.opened_at) == (2, world.now)
    assert world.state().track(BENCH) == state.track(BENCH)
    assert world.change(proposal).routines_before == {
        "squat": world.change(world.first_proposal()).result["plans"][3]
    }


def test_what_the_user_changed_in_hevy_is_kept_and_told(world: World) -> None:
    world.with_program()
    squat = world.ours()["Squat"]
    edited = squat.model_copy(update={"title": "My squat", "exercises": squat.exercises * 2})
    world.hevy.stored_routines[world.hevy.stored_routines.index(squat)] = edited
    proposal = world.propose(Skip(SQUAT))
    world.accept(proposal)
    [entry] = world.results(proposal).values()
    assert (entry.differed, entry.replaced) == (True, edited.model_dump(mode="json"))
    assert "Squat" in world.ours()


@pytest.mark.parametrize("asked", [DEMO, Skip(SQUAT)], ids=["program", "skip"])
@pytest.mark.parametrize(
    ("failure", "answer"),
    [
        (SILENT, NotAccepted.HEVY_UNAVAILABLE),
        (HevyError("status 403"), NotAccepted.HEVY_UNAVAILABLE),
        (NotConnected(), NotAccepted.HEVY_NOT_CONNECTED),
    ],
    ids=["silent", "refusing", "lost"],
)
def test_nothing_changes_when_hevy_cannot_be_reached_before_anything_was_attempted(
    world: World, asked: Asked, failure: Exception, answer: NotAccepted
) -> None:
    if asked is not DEMO:
        world.with_program()
    proposal = world.propose(asked)
    before = world.stored()

    def fail() -> None:
        raise failure

    world.hevy.before = fail
    assert world.accept(proposal) is answer
    assert (world.stored(), world.writes.calls) == (before, [])
    world.hevy.before = lambda: None
    assert world.accept(proposal) is None


def test_a_change_that_alters_no_routine_asks_hevy_nothing(world: World) -> None:
    world.with_program()
    # Lighter plates than the plan needs change no weight.
    plates = (*KG.plates, Plate(Weight(50, Unit.KG)))
    proposal = world.propose(NewPreferences(replace(KG, plates=plates)))
    world.hevy.before = lambda: pytest.fail("Hevy must not be asked")
    assert world.accept(proposal) is None
    assert world.ended(proposal) == {}


@pytest.mark.parametrize(
    ("failure", "ended"),
    [
        (SILENT, PENDING),
        (HevyError("Hevy refused a write with 400"), ("failed", "hevy_refused")),
        (NotConnected(), ("failed", "hevy_not_connected")),
    ],
    ids=["silent", "refused", "lost"],
)
def test_once_hevy_was_reached_the_change_stands_whatever_becomes_of_a_routine(
    world: World, failure: Exception, ended: tuple[str, str | None]
) -> None:
    proposal = world.propose(DEMO)
    # The folder, then two calls for each routine. The third is the first one's own name.
    world.writes.fail_at[2] = ("before", failure)
    assert world.accept(proposal) is None
    assert world.ended(proposal) == {**dict.fromkeys(LIFTS, WRITTEN), PRESS: ended}
    row = world.owed(PRESS)
    assert (row.hevy, row.failure) == ended
    entry = world.results(proposal)[PRESS]
    assert (entry.written_at, entry.created) == (None, None)
    assert entry.pending_since == (START if ended == PENDING else None)


def test_a_free_account_without_room_gets_the_routines_that_fit_and_later_the_rest(
    world: World,
) -> None:
    world.writes.most_routines = 3
    proposal = world.propose(DEMO)
    assert world.accept(proposal) is None
    full = ("failed", "hevy_routine_limit")
    assert world.ended(proposal) == {
        PRESS: WRITTEN,
        DEADLIFT: WRITTEN,
        BENCH: full,
        SQUAT: full,
    }
    world.hevy.stored_routines.remove(USERS_ROUTINE)
    world.writes.most_routines = 4
    world.writes.calls.clear()
    kept = world.ours()
    world.now += MINUTE
    assert world.accept(proposal) is None
    assert world.ended(proposal) == dict.fromkeys(LIFTS, WRITTEN)
    # Only the missing ones, and the change is the same one.
    assert world.writes.calls == ["create", "update"] * 2
    assert all(world.ours()[title] == routine for title, routine in kept.items())
    assert world.counted(Change) == 1


def test_accepting_again_writes_nothing_hevy_already_holds(world: World) -> None:
    proposal = world.propose(DEMO)
    world.accept(proposal)
    world.writes.calls.clear()
    world.hevy.before = lambda: pytest.fail("Hevy must not be asked")
    before = world.stored()
    assert world.accept(proposal) is None
    assert (world.writes.calls, world.stored()) == ([], before)


def test_a_lift_is_opened_when_its_change_is_accepted_and_again_when_it_is_written(
    world: World,
) -> None:
    world.with_program()
    before = world.state()
    proposal = world.propose(Skip(SQUAT))
    world.now += MINUTE
    world.writes.fail_at[0] = ("before", SILENT)
    for _ in range(2):
        world.accept(proposal)
        assert world.state().track(SQUAT).opened_at == world.now
        world.now += MINUTE
    for lift in (PRESS, DEADLIFT, BENCH):
        assert world.state().track(lift) == before.track(lift)


def test_no_lift_is_opened_earlier_than_it_already_was(world: World) -> None:
    state = world.with_program().state()
    assert open_anew(state, [SQUAT], START - MINUTE) == state


# Trying again

WITHOUT_WARMUP = NewPreferences(replace(KG, warmup=False))


@pytest.mark.parametrize("asked", [WITHOUT_WARMUP, Skip(SQUAT)], ids=["same note", "new note"])
@pytest.mark.parametrize("arrived", [False, True], ids=["lost", "arrived"])
def test_what_a_later_try_replaces_is_what_hevy_holds_then(
    world: World, asked: Asked, arrived: bool
) -> None:
    world.with_program()
    proposal = world.propose(asked)
    for call in range(4):
        world.writes.fail_at[call] = ("after" if arrived else "before", SILENT)
    assert world.accept(proposal) is None
    assert world.ended(proposal)[SQUAT] == PENDING
    trained = world.train("Squat")
    world.now += 16 * MINUTE
    world.writes.fail_at.clear()
    assert world.accept(proposal) is None
    entry = world.results(proposal)[SQUAT]
    assert (entry.hevy, entry.created, entry.differed) == ("written", False, True)
    assert (entry.replaced, entry.read_at) == (trained.model_dump(mode="json"), world.now)


def test_a_write_that_arrived_without_an_answer_keeps_what_it_replaced(world: World) -> None:
    world.with_program()
    trained = world.train("Squat")
    proposal = world.propose(WITHOUT_WARMUP)
    for call in range(4):
        world.writes.fail_at[call] = ("after", SILENT)
    world.accept(proposal)
    read_at = world.now
    world.now += MINUTE
    assert world.accept(proposal) is None
    assert world.writes.calls == ["update"] * 4
    entry = world.results(proposal)[SQUAT]
    assert (entry.replaced, entry.differed) == (trained.model_dump(mode="json"), True)
    # When it arrived is not known, so the lift is open from when Ninety learned of it.
    assert (entry.read_at, entry.written_at) == (read_at, world.now)
    assert world.state().track(SQUAT).opened_at == world.now


def test_what_a_routine_held_before_the_change_stays_in_the_record(world: World) -> None:
    world.with_program()
    squat = world.ours()["Squat"]
    # The user's own exercise beside Ninety's.
    theirs = squat.model_copy(update={"exercises": squat.exercises * 2})
    world.hevy.stored_routines[world.hevy.stored_routines.index(squat)] = theirs
    proposal = world.propose(Skip(SQUAT))
    world.writes.fail_at[0] = ("after", SILENT)
    world.accept(proposal)
    trained = world.train("Squat")
    world.now += MINUTE
    assert world.accept(proposal) is None
    [entry] = world.results(proposal).values()
    assert entry.held_before == theirs.model_dump(mode="json")
    assert (entry.replaced, entry.read_at) == (trained.model_dump(mode="json"), world.now)


REFUSED = HevyError("Hevy refused a write with 400")


@pytest.mark.parametrize("failure", [REFUSED, NotConnected()], ids=["refused", "lost"])
def test_what_the_user_changes_before_any_write_arrived_is_what_the_change_found(
    world: World, failure: Exception
) -> None:
    world.with_program()
    proposal = world.propose(Skip(SQUAT))
    world.writes.fail_at = {0: ("before", failure), 1: ("after", SILENT)}
    world.accept(proposal)
    [entry] = world.results(proposal).values()
    assert not entry.may_have_written
    edited = world.train("Squat")
    world.accept(proposal)
    # This one arrived, and nobody knows. What comes after it is not the user's any more.
    trained = world.train("Squat")
    assert world.accept(proposal) is None
    [entry] = world.results(proposal).values()
    assert entry.may_have_written
    assert entry.held_before == edited.model_dump(mode="json")
    assert entry.replaced == trained.model_dump(mode="json")


def test_a_refusal_after_silence_does_not_say_that_nothing_was_written(world: World) -> None:
    world.with_program()
    before = world.ours()["Squat"]
    proposal = world.propose(Skip(SQUAT))
    world.writes.fail_at = {0: ("after", SILENT), 1: ("before", REFUSED)}
    world.accept(proposal)
    world.train("Squat")
    world.accept(proposal)
    [entry] = world.results(proposal).values()
    assert (entry.hevy, entry.may_have_written) == ("failed", True)
    world.train("Squat")
    assert world.accept(proposal) is None
    [entry] = world.results(proposal).values()
    assert entry.held_before == before.model_dump(mode="json")


def test_a_routine_that_was_created_and_not_named_was_not_there_before_the_change(
    world: World,
) -> None:
    proposal = world.propose(DEMO)
    world.writes.fail_at[2] = ("before", REFUSED)
    world.accept(proposal)
    entry = world.results(proposal)[PRESS]
    assert (entry.hevy, entry.may_have_written) == ("failed", True)
    [title] = [title for title in world.ours() if title.startswith("Overhead press")]
    world.train(title)
    assert world.accept(proposal) is None
    assert world.results(proposal)[PRESS].held_before is None


def test_a_routine_made_again_during_a_refused_try_is_not_the_users(world: World) -> None:
    world.with_program()
    before = world.ours()["Squat"]
    proposal = world.propose(Skip(SQUAT))

    def remove(name: str) -> None:
        # Between the reading and the update.
        world.writes.meanwhile = lambda _: None
        world.hevy.stored_routines.remove(before)

    world.writes.meanwhile = remove
    world.writes.fail_at[2] = ("before", REFUSED)
    world.accept(proposal)
    assert world.writes.calls == ["update", "create", "update"]
    [title] = [title for title in world.ours() if title.startswith("Squat (Ninety ")]
    world.train(title)
    assert world.accept(proposal) is None
    [entry] = world.results(proposal).values()
    assert entry.held_before == before.model_dump(mode="json")


def test_what_a_full_account_refused_was_not_written(world: World) -> None:
    world.writes.most_routines = 1
    proposal = world.propose(DEMO)
    world.accept(proposal)
    assert not any(entry.may_have_written for entry in world.results(proposal).values())


@pytest.mark.parametrize("changed", ["rep range", "second note", "title"])
def test_the_smallest_change_of_the_user_is_told_and_kept(world: World, changed: str) -> None:
    world.with_program()
    squat = world.ours()["Squat"]
    first, *others = squat.exercises[0].sets
    change: dict[str, object] = {"sets": (first.model_copy(update={"rep_range": EIGHT}), *others)}
    if changed == "second note":
        note = PinnedNote(content="Belt")
        change = {"pinned_notes": (*squat.exercises[0].pinned_notes, note)}
    theirs = squat.model_copy(update={"exercises": (squat.exercises[0].model_copy(update=change),)})
    if changed == "title":
        theirs = squat.model_copy(update={"title": "Leg day"})
    world.hevy.stored_routines[world.hevy.stored_routines.index(squat)] = theirs
    proposal = world.propose(Skip(SQUAT))
    world.accept(proposal)
    [entry] = world.results(proposal).values()
    assert (entry.differed, entry.held_before) == (True, theirs.model_dump(mode="json"))


def test_what_was_first_found_missing_stays_missing_in_the_record(world: World) -> None:
    proposal = world.propose(DEMO)
    world.writes.fail_at[2] = ("before", SILENT)
    world.accept(proposal)
    [title] = [title for title in world.ours() if title.startswith("Overhead press")]
    trained = world.train(title)
    assert world.accept(proposal) is None
    entry = world.results(proposal)[PRESS]
    assert (entry.held_before, entry.replaced) == (None, trained.model_dump(mode="json"))


def test_a_routine_removed_before_a_later_try_is_created_and_replaced_nothing(
    world: World,
) -> None:
    world.with_program()
    proposal = world.propose(Skip(SQUAT))
    world.writes.fail_at[0] = ("before", SILENT)
    world.accept(proposal)
    world.hevy.stored_routines.remove(world.ours()["Squat"])
    assert world.accept(proposal) is None
    [entry] = world.results(proposal).values()
    assert (entry.replaced, entry.created, entry.differed) == (None, True, False)


def test_what_ninety_never_finished_writing_does_not_differ_from_what_it_wrote(
    world: World,
) -> None:
    program = world.propose(DEMO)
    world.writes.fail_at[2] = ("before", SILENT)
    world.accept(program)
    heavier = world.propose(NewTrainingMax(PRESS, Weight(50, Unit.KG)))
    assert world.accept(heavier) is None
    [entry] = world.results(heavier).values()
    assert (entry.created, entry.differed) == (True, False)
    assert entry.replaced is not None
    assert entry.replaced["title"].startswith("Overhead press (Ninety ")


def test_every_try_is_noted_and_the_first_one_that_stayed_pending_counts(world: World) -> None:
    world.with_program()
    proposal = world.propose(Skip(SQUAT))
    world.writes.fail_at = {0: ("before", SILENT), 1: ("before", SILENT)}
    first = world.now
    for _ in range(2):
        world.accept(proposal)
        [entry] = world.results(proposal).values()
        assert (entry.pending_since, entry.tried_at) == (first, world.now)
        world.now += MINUTE


def test_a_routine_is_taken_hold_of_under_the_lock_of_the_account(
    world: World, database: Engine
) -> None:
    world.with_program()
    proposal = world.propose(Skip(SQUAT))
    world.writes.fail_at[0] = ("before", SILENT)
    world.accept(proposal)
    change_id, first = world.change(proposal).id, world.now
    world.now += MINUTE
    with ThreadPoolExecutor(1) as threads:
        with world.sessions.begin() as session:
            lock_account(session, world.account)
            trying = threads.submit(finish_routine, world.gate, change_id, SQUAT, world.clock)
            wait_for_a_blocked_query(database)
            assert world.results(proposal)[SQUAT].tried_at == first
        trying.result(30)
    assert world.ended(proposal) == {SQUAT: WRITTEN}


# Where it can stop


class Steps:
    """Counts whatever leaves something behind: each commit, and each write Hevy carried out. Dies
    right after one of them. Dying anywhere else leaves what the step before it left."""

    def __init__(self, world: World, at: int) -> None:
        self.count, self.at, self._sessions = 0, at, world.sessions
        event.listen(world.sessions, "after_commit", self.step)
        world.writes.after = self.step

    def step(self, *_: object) -> None:
        self.count += 1
        if self.count == self.at:
            raise Died

    def stop_counting(self) -> None:
        self.at = 0
        event.remove(self._sessions, "after_commit", self.step)


def accept_again(world: World, proposal: int) -> None:
    assert world.accept(proposal) is None


def stop_everywhere(
    make: Callable[[], tuple[World, int]],
    finished: Callable[[World, int], None],
    go_on: Callable[[World, int], None] = accept_again,
) -> None:
    """Accept once for each step, dying there, and go on after the holds ran out."""
    world, proposal = make()
    steps = Steps(world, 0)
    world.accept(proposal)
    steps.stop_counting()
    # Each routine goes through the same steps, so after the first one some are enough.
    routines = len(world.results(proposal))
    first = steps.count if routines == 1 else 2 * steps.count // routines
    assert first > 10
    for at in (*range(1, first), *range(first, steps.count + 1, 7)):
        world, proposal = make()
        steps = Steps(world, at)
        with pytest.raises(Died):
            world.accept(proposal)
        steps.stop_counting()
        recorded(world)
        world.now += 16 * MINUTE
        go_on(world, proposal)
        finished(world, proposal)
        recorded(world)


def recorded(world: World) -> None:
    """Whatever Ninety made in Hevy is named by a change, and found by its ID or its code."""
    with world.sessions() as session:
        rows = session.scalars(
            select(HevyRoutine).where(HevyRoutine.account_id == world.account)
        ).all()
        owed = select(func.count()).where(ChangeRoutine.account_id == world.account)
        if world.writes.calls:
            assert session.scalar(owed)
    for routine in world.ours().values():
        assert [row for row in rows if row.hevy_id == routine.id or row.code in routine.title]


@pytest.fixture
def new_world(sessions: sessionmaker[Session]) -> Iterator[Callable[[], World]]:
    made = iter(range(1000))
    yield lambda: World(sessions, f"stopping-{next(made)}")


def test_wherever_a_new_program_stops_accepting_again_finishes_it(
    new_world: Callable[[], World],
) -> None:
    def make() -> tuple[World, int]:
        world = new_world()
        return world, world.propose(DEMO)

    def finished(world: World, proposal: int) -> None:
        assert sorted(world.ours()) == ["Bench press", "Deadlift", "Overhead press", "Squat"]
        assert [folder.title for folder in world.hevy.folders] == ["Ninety", "Mine"]
        assert world.ended(proposal) == dict.fromkeys(LIFTS, WRITTEN)
        for entry in world.results(proposal).values():
            assert (entry.created, entry.differed, entry.replaced) == (True, False, None)

    stop_everywhere(make, finished)


def test_wherever_a_change_stops_accepting_again_finishes_it_and_keeps_what_was_replaced(
    new_world: Callable[[], World],
) -> None:
    held: dict[int, Routine] = {}

    def make() -> tuple[World, int]:
        world = new_world().with_program()
        held[world.account] = world.train("Squat")
        return world, world.propose(Skip(SQUAT))

    def finished(world: World, proposal: int) -> None:
        [entry] = world.results(proposal).values()
        assert (entry.hevy, entry.created, entry.differed) == ("written", False, True)
        assert entry.replaced == held[world.account].model_dump(mode="json")
        assert world.state().track(SQUAT).week == 2
        assert world.counted(Change) == 2

    stop_everywhere(make, finished)


@pytest.mark.parametrize("problem", [WriteRefused("ours"), ValueError("ours")])
def test_a_mistake_of_ours_leaves_the_change_whole_and_its_routines_owed(
    world: World, problem: Exception
) -> None:
    proposal = world.propose(DEMO)
    world.writes.fail_at[1] = ("before", problem)
    with pytest.raises(type(problem)):
        world.accept(proposal)
    assert world.ended(proposal) == dict.fromkeys(LIFTS, PENDING)
    assert world.proposal(proposal).status == "applied"
    world.now += 16 * MINUTE
    assert world.accept(proposal) is None
    assert world.ended(proposal) == dict.fromkeys(LIFTS, WRITTEN)


# Two at once


def test_two_accepts_at_once_make_one_change_and_write_each_routine_once(world: World) -> None:
    proposal = world.propose(DEMO)
    together = Barrier(2, timeout=10)

    def go() -> NotAccepted | None:
        together.wait()
        return world.accept(proposal)

    with ThreadPoolExecutor(2) as threads:
        assert [one.result(30) for one in [threads.submit(go) for _ in "ab"]] == [None, None]
    assert world.counted(Change) == 1
    world.now += 16 * MINUTE
    world.accept(proposal)
    assert world.ended(proposal) == dict.fromkeys(LIFTS, WRITTEN)
    assert len(world.ours()) == 4
    assert (world.writes.calls.count("create"), world.writes.calls.count("update")) == (4, 4)


def test_a_routine_that_is_being_written_is_left_alone_for_15_minutes(world: World) -> None:
    world.with_program()
    proposal = world.propose(Skip(SQUAT))
    world.writes.fail_at[0] = ("after", Died())
    with pytest.raises(Died):
        world.accept(proposal)
    world.now += 15 * MINUTE - timedelta(seconds=1)
    assert world.accept(proposal) is None
    assert world.ended(proposal) == {SQUAT: PENDING}
    world.now += timedelta(seconds=1)
    assert world.accept(proposal) is None
    assert world.ended(proposal) == {SQUAT: WRITTEN}
    # Hevy had taken it before the process died, so it was not sent again.
    assert world.writes.calls == ["update"]


def test_a_write_that_lost_its_hold_records_nothing(world: World) -> None:
    world.with_program()
    proposal = world.propose(Skip(SQUAT))

    def somebody_else_goes_on(_: str) -> None:
        with world.sessions.begin() as session:
            session.execute(update(ProgramRoutine).values(writing_since=START))

    world.writes.meanwhile = somebody_else_goes_on
    assert world.accept(proposal) is None
    assert world.ended(proposal) == {SQUAT: PENDING}
    assert world.owed(SQUAT).writing_since == START


def test_a_routine_planned_again_while_it_is_written_is_the_newer_changes_to_write(
    world: World,
) -> None:
    world.with_program()
    older = world.propose(Skip(SQUAT))
    newer: list[int] = []

    def accept_another(_: str) -> None:
        if not newer:
            newer.append(world.propose(NewTrainingMax(SQUAT, Weight(90, Unit.KG))))
            assert world.accept(newer[0]) is None

    world.writes.meanwhile = accept_another
    assert world.accept(older) is None
    assert world.ended(older) == {SQUAT: WRITTEN}
    assert world.ended(newer[0]) == {SQUAT: PENDING}
    row = world.owed(SQUAT)
    assert (row.hevy, row.change_id) == ("pending", world.change(newer[0]).id)
    # What Hevy took is the older plan, and it opened nothing for the newer one.
    assert row.written_plan == world.change(older).result["plans"][0]
    opened_at = world.state().track(SQUAT).opened_at
    world.now += MINUTE
    # The older change has nothing left to finish.
    world.writes.calls.clear()
    assert world.accept(older) is None
    assert world.writes.calls == []
    assert world.accept(newer[0]) is None
    assert world.ended(newer[0]) == {SQUAT: WRITTEN}
    assert world.state().track(SQUAT).opened_at == world.now > opened_at


def test_a_routine_taken_over_between_two_steps_is_not_written_for_the_older_change(
    world: World,
) -> None:
    world.with_program()
    older = world.propose(Skip(SQUAT))
    world.writes.fail_at[0] = ("before", SILENT)
    world.accept(older)
    newer = world.propose(NewTrainingMax(SQUAT, Weight(90, Unit.KG)))
    world.writes.fail_at[1] = ("before", SILENT)
    world.accept(newer)
    calls = list(world.writes.calls)
    finish_routine(world.gate, world.change(older).id, SQUAT, world.clock)
    assert world.writes.calls == calls


def test_what_hevy_held_before_a_change_is_read_again_when_it_is_accepted(world: World) -> None:
    world.with_program()
    proposal = world.propose(Skip(SQUAT))
    other: Any = world.owed(BENCH).written_plan
    with world.sessions.begin() as session:
        squat = update(ProgramRoutine).where(ProgramRoutine.session == SQUAT)
        session.execute(squat.values(written_plan=other))
    world.accept(proposal)
    assert world.change(proposal).routines_before == {SQUAT: other}


@pytest.mark.parametrize("call", ["read", "create", "update"])
def test_an_account_removed_meanwhile_ends_the_request_and_leaves_nothing_stored(
    world: World, call: str
) -> None:
    proposal = world.propose(DEMO)

    def remove(name: str) -> None:
        if name == call:
            with world.sessions.begin() as session:
                remove_while_it_writes(session, "user-1")

    world.writes.meanwhile = remove
    if call == "read":
        world.hevy.before = lambda: remove("read")
    with pytest.raises(AccountGone):
        world.accept(proposal)
    with world.sessions() as session:
        for model in (Account, Program, Change, ChangeRoutine, HevyRoutine):
            assert session.scalar(select(func.count()).select_from(model)) == 0


def test_a_proposal_rejected_while_hevy_is_reached_is_not_applied(world: World) -> None:
    proposal = world.propose(DEMO)

    def refuse() -> None:
        world.hevy.before = lambda: None
        with world.sessions.begin() as session:
            assert reject(session, session.get_one(Proposal, proposal), "user", START) is None

    world.hevy.before = refuse
    assert world.accept(proposal) is NotAccepted.REJECTED
    assert (world.writes.calls, world.counted(Program)) == ([], 0)


# Who may


def let_assistants(world: World, on: bool) -> None:
    with world.sessions.begin() as session:
        replace_switches(session, world.account, Switches(mcp_writes=on))


def test_an_assistant_accepts_only_while_the_user_lets_it(world: World) -> None:
    world.with_program()
    proposal = world.propose(Skip(SQUAT))
    assert world.accept(proposal, "assistant") is NotAccepted.MCP_WRITES_OFF
    let_assistants(world, True)
    # Asked again after Hevy answered.
    world.hevy.before = lambda: let_assistants(world, False)
    assert world.accept(proposal, "assistant") is NotAccepted.MCP_WRITES_OFF
    assert (world.writes.calls, world.state().track(SQUAT).week) == ([], 1)
    world.hevy.before = lambda: None
    let_assistants(world, True)
    assert world.accept(proposal, "assistant") is None
    assert world.change(proposal).applied_by == "assistant"
    let_assistants(world, False)
    assert world.accept(proposal, "assistant") is NotAccepted.MCP_WRITES_OFF


def test_what_an_assistant_was_let_to_accept_is_written_to_the_end(world: World) -> None:
    world.with_program()
    let_assistants(world, True)
    proposal = world.propose(WITHOUT_WARMUP)
    world.writes.meanwhile = lambda _: let_assistants(world, False)
    assert world.accept(proposal, "assistant") is None
    assert world.ended(proposal) == dict.fromkeys(LIFTS, WRITTEN)
    assert world.accept(proposal, "assistant") is NotAccepted.MCP_WRITES_OFF


@pytest.mark.parametrize("by", ["user", "assistant"])
def test_only_the_user_accepts_the_first_change_whoever_proposed_it(
    world: World, by: SessionKind
) -> None:
    let_assistants(world, True)
    proposal = world.propose(DEMO, by)
    assert world.proposal(proposal).first_change
    before, folders = world.stored(), list(world.hevy.folders)
    world.hevy.before = lambda: pytest.fail("Hevy must not be asked")
    assert world.accept(proposal, "assistant") is NotAccepted.FOR_THE_USER
    assert (world.stored(), world.writes.calls, world.hevy.folders) == (before, [], folders)
    assert (world.counted(Program), world.counted(HevyBefore)) == (0, 0)
    world.hevy.before = lambda: None
    assert world.accept(proposal) is None
    assert world.ended(proposal) == dict.fromkeys(LIFTS, WRITTEN)


def test_only_the_user_finishes_a_first_change_that_failed(world: World) -> None:
    let_assistants(world, True)
    world.writes.most_routines = 1
    proposal = world.propose(DEMO)
    assert world.accept(proposal) is None
    full = ("failed", "hevy_routine_limit")
    assert world.ended(proposal) == dict.fromkeys(LIFTS, full)
    world.writes.most_routines = 5
    before, calls = world.stored(), list(world.writes.calls)
    assert world.accept(proposal, "assistant") is NotAccepted.FOR_THE_USER
    assert (world.stored(), world.writes.calls) == (before, calls)
    assert world.accept(proposal) is None
    assert world.ended(proposal) == dict.fromkeys(LIFTS, WRITTEN)


def without_exercises(world: World) -> int:
    """The user's first change, of which nothing reached Hevy: it has no exercise for the lifts."""
    templates, world.hevy.templates = world.hevy.templates, []
    first = world.propose(DEMO)
    assert world.accept(first) is None
    world.hevy.templates = templates
    assert world.ended(first) == dict.fromkeys(LIFTS, ("failed", "not_written_by_ninety"))
    assert (world.writes.calls, world.counted(HevyBefore)) == ([], 0)
    return first


def test_until_the_user_has_written_to_hevy_an_assistant_accepts_nothing(world: World) -> None:
    let_assistants(world, True)
    without_exercises(world)
    skipped = world.propose(Skip(SQUAT), "assistant")
    # There is a program, so this is not the first change. It would be the first write.
    assert not world.proposal(skipped).first_change
    before, folders = world.stored(), list(world.hevy.folders)
    world.hevy.before = lambda: pytest.fail("Hevy must not be asked")
    assert world.accept(skipped, "assistant") is NotAccepted.FOR_THE_USER
    with world.sessions.begin() as session:
        # What moves the program asks again.
        refused = apply(session, world.account, skipped, "assistant", world.now)
    assert refused is NotAccepted.FOR_THE_USER
    assert (world.stored(), world.writes.calls, world.hevy.folders) == (before, [], folders)
    assert world.counted(HevyBefore) == 0
    world.hevy.before = lambda: None
    copied: list[int] = []
    world.writes.meanwhile = lambda _: copied.append(world.counted(HevyBefore))
    assert world.accept(skipped) is None
    assert (world.writes.calls, copied) == (["folder", "create", "update"], [1, 1, 1])
    assert world.accept(world.propose(Skip(BENCH), "assistant"), "assistant") is None


def test_a_change_the_user_accepts_while_an_assistant_waits_for_hevy_is_the_users(
    world: World,
) -> None:
    world.with_program()
    let_assistants(world, True)
    proposal = world.propose(Skip(SQUAT))

    def the_user_is_first() -> None:
        world.hevy.before = lambda: None
        assert world.accept(proposal) is None

    world.hevy.before = the_user_is_first
    assert world.accept(proposal, "assistant") is None
    assert world.change(proposal).applied_by == "user"
    assert (world.writes.calls, world.counted(Change)) == (["update"], 2)


def test_a_proposal_of_somebody_else_is_not_there(
    world: World, sessions: sessionmaker[Session]
) -> None:
    other = World(sessions, "user-2")
    proposal = other.propose(DEMO)
    assert world.accept(proposal) is NotAccepted.NOT_FOUND
    assert world.accept(10**12) is NotAccepted.NOT_FOUND
    other.accept(proposal)
    assert world.accept(proposal) is NotAccepted.NOT_FOUND
    assert world.writes.calls == []


@pytest.mark.parametrize("finishing_it", [False, True], ids=["accepting", "finishing"])
def test_accepting_never_writes_a_routine_that_is_not_ninetys(
    world: World, finishing_it: bool
) -> None:
    world.with_program()
    proposal = world.propose(Skip(SQUAT))
    if finishing_it:
        world.writes.fail_at[0] = ("before", SILENT)
        assert world.accept(proposal) is None
    with world.sessions.begin() as session:
        squat = update(HevyRoutine).where(HevyRoutine.session == SQUAT)
        session.execute(squat.values(hevy_id="users-routine"))
    calls = list(world.writes.calls)
    with pytest.raises(WriteRefused):
        world.accept(proposal)
    assert world.writes.calls == calls
    assert USERS_ROUTINE in world.hevy.stored_routines


# What waits


def test_the_proposals_for_other_lifts_follow_what_is_accepted_and_written(world: World) -> None:
    world.with_program()
    squat, bench = world.propose(Skip(SQUAT)), world.propose(Skip(BENCH))
    overlapping = world.propose(NewTrainingMax(PRESS, Weight(50, Unit.KG)), "assistant")
    press = world.propose(Skip(PRESS))
    world.now += MINUTE
    assert world.accept(squat) is None
    assert world.proposal(overlapping).status == "stale"
    for waiting, track in ((bench, BENCH), (press, PRESS)):
        proposal = world.proposal(waiting)
        assert (proposal.status, proposal.program_version) == ("pending", world.program().version)
        assert proposal.state_before == world.program().state
        after = from_json(Advance, proposal.result)
        assert (after.state.track(track).week, after.state.track(SQUAT)) == (
            2,
            world.state().track(SQUAT),
        )
        assert [str(plan.session) for plan in after.plans] == [track]
        assert list(proposal.routines_before) == [track]
    assert world.accept(bench) is None
    assert world.accept(press) is None
    assert [track.week for track in world.state().tracks] == [2, 1, 2, 2]


def test_a_late_write_reopens_the_lift_and_what_was_proposed_for_it_goes_on(world: World) -> None:
    world.with_program()
    skipped = world.propose(Skip(SQUAT))
    world.writes.fail_at[0] = ("before", SILENT)
    world.accept(skipped)
    heavier = world.propose(NewTrainingMax(SQUAT, Weight(90, Unit.KG)))
    world.now += MINUTE
    assert world.accept(skipped) is None
    proposal = world.proposal(heavier)
    assert (proposal.status, proposal.program_version) == ("pending", world.program().version)
    after = from_json(Advance, proposal.result).state.track(SQUAT)
    assert (after.opened_at, after.training_max.weight) == (world.now, Weight(90, Unit.KG))
    assert proposal.routines_before == {SQUAT: world.change(skipped).result["plans"][0]}
    assert world.accept(heavier) is None


def test_a_late_write_leaves_the_preferences_that_were_proposed(world: World) -> None:
    world.with_program()
    skipped = world.propose(Skip(SQUAT))
    world.writes.fail_at[0] = ("before", SILENT)
    world.accept(skipped)
    without = world.propose(WITHOUT_WARMUP)
    assert world.accept(skipped) is None
    assert world.accept(without) is None
    assert world.program().preferences["warmup"] is False


def test_what_waits_for_somebody_else_is_left_alone(
    world: World, sessions: sessionmaker[Session]
) -> None:
    other = World(sessions, "user-2").with_program()
    waiting = other.propose(NewTrainingMax(BENCH, Weight(90, Unit.KG)))
    world.with_program()
    assert world.program().version == other.program().version

    def stored() -> dict[str, object]:
        row = other.proposal(waiting)
        return {column.name: getattr(row, column.name) for column in Proposal.__table__.columns}

    before = stored()
    world.accept(world.propose(Skip(SQUAT)))
    assert stored() == before


def test_a_new_program_starts_now_and_a_change_of_it_does_not(world: World) -> None:
    world.with_program()
    started = world.program().created_at
    world.accept(world.propose(Skip(SQUAT)))
    assert world.program().created_at == started
    world.accept(world.propose(DEMO))
    assert world.program().created_at == world.now > started


# The log


def test_only_the_newest_change_that_is_not_the_first_can_be_undone(world: World) -> None:
    def undoable() -> list[bool]:
        with world.sessions() as session:
            return [entry.can_undo for entry in newest_changes(session, world.account, 10)]

    world.with_program()
    assert undoable() == [False]
    world.accept(world.propose(Skip(SQUAT)))
    assert undoable() == [True, False]
    world.accept(world.propose(Skip(BENCH)))
    assert undoable() == [True, False, False]
    with world.sessions.begin() as session:
        newest = newest_changes(session, world.account, 1)[0].change
        copied = {
            column.name: getattr(newest, column.name)
            for column in Change.__table__.columns
            if column.name != "id"
        }
        undo = copied | {"kind": "undo", "proposal_id": None, "undoes": newest.id}
        undo["result"] = newest.result | {"plans": []}
        session.add(Change(**undo))
    assert undoable() == [False, False, True, False]
    with world.sessions() as session:
        undone = newest_changes(session, world.account, 10)[1]
        assert undone.undone_by == newest_changes(session, world.account, 1)[0].change.id


@pytest.mark.parametrize(
    ("constraint", "statement"),
    [
        (
            "changes_proposal_id_key",
            "UPDATE changes SET proposal_id = (SELECT min(id) FROM proposals)",
        ),
        ("known_change_kind", "UPDATE changes SET kind = 'other'"),
        ("known_actor", "UPDATE changes SET applied_by = 'nobody'"),
        ("proposal_unless_undo", "UPDATE changes SET proposal_id = NULL"),
        ("undoes_when_undo", "UPDATE changes SET undoes = id"),
        ("program_before_is_whole", "UPDATE changes SET demo_before = NULL WHERE kind = 'skip'"),
        (
            "only_a_program_comes_first",
            "UPDATE changes SET state_before = NULL, preferences_before = NULL, demo_before = NULL",
        ),
        ("known_hevy_write", "UPDATE change_routines SET hevy = 'lost'"),
        ("known_failure", "UPDATE change_routines SET hevy = 'failed', failure = 'other'"),
        ("failure_when_failed", "UPDATE change_routines SET failure = 'hevy_refused'"),
        ("result_when_written", "UPDATE change_routines SET written_at = NULL"),
        ("since_when_pending", "UPDATE change_routines SET pending_since = now()"),
        ("read_before_replaced", "UPDATE change_routines SET differed = NULL"),
        (
            "read_before_written",
            "UPDATE change_routines SET read_at = NULL, differed = NULL, replaced = NULL,"
            " held_before = NULL, may_have_written = false",
        ),
        (
            "read_before_held",
            "UPDATE change_routines SET hevy = 'pending', pending_since = now(), written_at = NULL,"
            " created = NULL, read_at = NULL, differed = NULL, replaced = NULL,"
            " may_have_written = false",
        ),
        (
            "read_before_sent",
            "UPDATE change_routines SET read_at = NULL, differed = NULL, replaced = NULL,"
            " held_before = NULL",
        ),
        ("owed_by_a_change", "UPDATE program_routines SET change_id = 0"),
        (
            "proposal_of_the_account",
            "UPDATE changes SET proposal_id = (SELECT max(id) FROM proposals) WHERE kind = 'skip'",
        ),
        (
            "undone_of_the_account",
            "UPDATE changes SET kind = 'undo', proposal_id = NULL,"
            " undoes = (SELECT max(id) FROM changes) WHERE kind = 'skip'",
        ),
        (
            "workout_of_the_account",
            "UPDATE changes SET workout_id = (SELECT max(id) FROM workouts)",
        ),
    ],
)
def test_the_database_refuses_what_no_code_path_should_write(
    world: World, sessions: sessionmaker[Session], constraint: str, statement: str
) -> None:
    world.with_program()
    world.accept(world.propose(Skip(SQUAT)))
    # What is newest belongs to somebody else.
    other = World(sessions, "user-2").with_program()
    other.propose(Skip(BENCH))
    with sessions.begin() as session:
        theirs = {"account_id": other.account, "source": "hevy", "hevy_id": "w", "status": "failed"}
        session.add(Workout(**theirs, verdicts=[], attempts=0))
    with world.sessions() as session, pytest.raises(IntegrityError, match=constraint):
        session.execute(text(statement))
