"""Writing the routines a change owes, one after the other, and recording what became of each."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from ninety_engine.codec import from_json, to_json
from ninety_engine.plans import RoutinePlan
from ninety_engine.program import ProgramDefinition
from sqlalchemy.orm import Session

from server.domain.accounts.locking import lock_account
from server.domain.changes.following import follow
from server.domain.changes.models import Change, ChangeRoutine
from server.domain.hevy_routines.comparing import holds_plan
from server.domain.hevy_routines.gate import WriteGate
from server.domain.hevy_routines.writing import RoutineResult, write_routine
from server.domain.programs.catalogue import PROGRAMS
from server.domain.programs.models import Program, ProgramRoutine
from server.domain.programs.reading import read_current_program
from server.hevy.api import Routine

type Clock = Callable[[], datetime]

# How long one write keeps every other away from the same routine, for a process that died with it.
# Longer than any write takes: each request to Hevy ends after 20 seconds.
ONE_WRITE_AT_MOST = timedelta(minutes=15)


@dataclass(frozen=True)
class OwedRoutine:
    """What one write is about. `began` is its hold on the routine, which no other write has."""

    account_id: int
    change_id: int
    session: str
    definition: ProgramDefinition
    plan: RoutinePlan
    last_written: RoutinePlan | None
    began: datetime


def finish_change(gate: WriteGate, change_id: int, clock: Clock) -> None:
    """Try each routine the change still owes and Hevy does not hold."""
    with gate.account.sessions.begin() as session:
        change = session.get(Change, change_id)
        planned = [] if change is None else [one["session"] for one in change.result["plans"]]
    for slug in planned:
        finish_routine(gate, change_id, slug, clock)


def finish_routine(gate: WriteGate, change_id: int, slug: str, clock: Clock) -> None:
    """Try one routine once. Nothing happens when somebody else is writing it."""
    account = gate.account
    with account.sessions.begin() as session:
        owed = begin(session, account.account_id, change_id, slug, clock())
    if owed is None:
        return

    def keep(held: Routine | None) -> None:
        with account.sessions.begin() as session:
            keep_replaced(session, owed, held, clock())

    result = write_routine(gate, owed.definition, owed.plan, clock(), keep)
    with account.sessions.begin() as session:
        end(session, owed, result, clock())


def begin(
    session: Session, account_id: int, change_id: int, slug: str, now: datetime
) -> OwedRoutine | None:
    lock_account(session, account_id)
    row = session.get(ProgramRoutine, (account_id, slug))
    if row is None or row.change_id != change_id or row.hevy == "written":
        return None
    if row.writing_since is not None and now - row.writing_since < ONE_WRITE_AT_MOST:
        return None
    change = session.get_one(Change, change_id)
    [planned] = [one for one in change.result["plans"] if one["session"] == slug]
    row.writing_since = now
    session.get_one(ChangeRoutine, (change_id, slug)).tried_at = now
    return OwedRoutine(
        account_id=account_id,
        change_id=change_id,
        session=slug,
        definition=PROGRAMS[change.result["state"]["program"]],
        plan=from_json(RoutinePlan, planned),
        last_written=row.written_plan and from_json(RoutinePlan, row.written_plan),
        began=now,
    )


def keep_replaced(session: Session, owed: OwedRoutine, held: Routine | None, now: datetime) -> None:
    """Record what the write is about to replace.

    An earlier try of this change can have reached Hevy without our knowing. Then Hevy holds what
    this change wrote, and what it replaced is what was read before that try."""
    entry = session.get_one(ChangeRoutine, (owed.change_id, owed.session))
    if entry.read_at is not None and held is not None and has_note_of(held, owed.plan):
        return
    # Of a routine that is gone, or never was, nothing differed: `created` says that.
    differed = (
        held is not None
        and owed.last_written is not None
        and not holds_plan(session, owed.account_id, held, owed.definition, owed.last_written)
    )
    entry.replaced = held and held.model_dump(mode="json")
    entry.read_at, entry.differed = now, differed


def has_note_of(held: Routine, plan: RoutinePlan) -> bool:
    notes = [[note.content for note in exercise.pinned_notes] for exercise in held.exercises]
    return notes == [["\n".join(exercise.note)] for exercise in plan.exercises]


def end(session: Session, owed: OwedRoutine, result: RoutineResult, now: datetime) -> None:
    lock_account(session, owed.account_id)
    row = session.get_one(ProgramRoutine, (owed.account_id, owed.session), populate_existing=True)
    if row.writing_since != owed.began:
        # It took so long that somebody else went on with it, and records what comes of that.
        return
    row.writing_since = None
    written_at = now if result.hevy == "written" else None
    entry = session.get_one(ChangeRoutine, (owed.change_id, owed.session))
    entry.hevy, entry.failure = result.hevy, result.failure
    entry.pending_since = (entry.pending_since or now) if result.hevy == "pending" else None
    entry.written_at = written_at
    # New in Hevy also when an earlier try of this change created it and nobody learned of that.
    entry.created = None if written_at is None else bool(result.created or entry.replaced is None)
    if written_at is not None:
        row.written_plan, row.written_at = to_json(owed.plan), written_at
    if row.change_id != owed.change_id:
        # A newer change planned the routine meanwhile. It is that one's to write now.
        return
    row.hevy, row.failure = result.hevy, result.failure
    session.flush()
    if written_at is not None:
        reopen(session, owed, written_at)


def reopen(session: Session, owed: OwedRoutine, written_at: datetime) -> None:
    """A workout started before the routine was written used the old numbers (section 8.6)."""
    current = read_current_program(session, owed.account_id)
    assert current is not None
    tracks = {exercise.track for exercise in owed.plan.exercises}
    state = replace(
        current.state,
        tracks=tuple(
            replace(track, opened_at=max(track.opened_at, written_at))
            if track.track in tracks
            else track
            for track in current.state.tracks
        ),
    )
    program = session.get_one(Program, owed.account_id)
    program.state, program.version = to_json(state), program.version + 1
    session.flush()
    moved = replace(current, state=state, version=program.version)
    follow(session, owed.account_id, moved, from_version=current.version, reopened=tracks)
