"""Writing the routines a change owes, one after the other, and recording what became of each."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime

from ninety_engine.codec import from_json, to_json
from ninety_engine.plans import RoutinePlan
from ninety_engine.program import ProgramDefinition
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.accounts.locking import lock_account
from server.domain.changes.following import follow
from server.domain.changes.models import Change, ChangeRoutine
from server.domain.changes.opening_anew import open_anew, tracks_planned
from server.domain.changes.waiting import ONE_WRITE_AT_MOST, is_due
from server.domain.hevy_routines.comparing import holds_plan, holds_routine
from server.domain.hevy_routines.gate import WriteGate
from server.domain.hevy_routines.models import HevyRoutine
from server.domain.hevy_routines.writing import LEFT_ALONE, LeftAlone, RoutineResult, write_routine
from server.domain.programs.catalogue import PROGRAMS
from server.domain.programs.models import Program, ProgramRoutine
from server.domain.programs.reading import read_current_program
from server.hevy.api import Routine

type Clock = Callable[[], datetime]


@dataclass(frozen=True)
class OwedRoutine:
    """What one write is about. `began` is its hold on the routine, which no other write has."""

    account_id: int
    change_id: int
    session: str
    definition: ProgramDefinition
    plan: RoutinePlan
    # What Ninety last wrote: a plan, or what an undo put back.
    last_written: RoutinePlan | Routine | None
    # The routine in Hevy when this try began.
    routine_id: str | None
    # `ChangeRoutine.may_have_written` before this try.
    had_written: bool
    # For an undo, what Hevy held before the change it undoes. `None` writes the plan.
    put_back: Routine | LeftAlone | None
    began: datetime


def finish_change(gate: WriteGate, change_id: int, clock: Clock) -> None:
    """Try each routine the change still owes and Hevy does not hold."""
    with gate.account.sessions.begin() as session:
        change = session.get(Change, change_id)
        planned = [] if change is None else [one["session"] for one in change.result["plans"]]
    for slug in planned:
        finish_routine(gate, change_id, slug, clock)


def finish_routine(
    gate: WriteGate, change_id: int, slug: str, clock: Clock, *, only_when_due: bool = False
) -> RoutineResult | None:
    """Try one routine once. `None` when there was nothing to do: Hevy holds it, a newer change owes
    it, or somebody else is writing it.

    A user who asks again is not kept waiting, and may ask for one that has failed. Whoever is not
    asked tries `only_when_due`."""
    account = gate.account
    with account.sessions.begin() as session:
        owed = begin(session, account.account_id, change_id, slug, clock(), only_when_due)
    if owed is None:
        return None

    def keep(held: Routine | None) -> None:
        with account.sessions.begin() as session:
            keep_replaced(session, owed, held, clock())

    result = write_routine(gate, owed.definition, owed.plan, clock(), keep, put_back=owed.put_back)
    with account.sessions.begin() as session:
        end(session, owed, result, clock())
    return result


def begin(
    session: Session,
    account_id: int,
    change_id: int,
    slug: str,
    now: datetime,
    only_when_due: bool,
) -> OwedRoutine | None:
    lock_account(session, account_id)
    row = session.get(ProgramRoutine, (account_id, slug))
    if row is None or row.change_id != change_id or row.hevy == "written":
        return None
    if row.writing_since is not None and now - row.writing_since < ONE_WRITE_AT_MOST:
        return None
    if only_when_due and not waits_and_is_due(session, change_id, slug, now):
        return None
    change = session.get_one(Change, change_id)
    [planned] = [one for one in change.result["plans"] if one["session"] == slug]
    row.writing_since = now
    entry = session.get_one(ChangeRoutine, (change_id, slug))
    entry.tried_at = now
    if entry.hevy == "failed":
        # Asked for again, so it waits from now on: if this process dies, the worker goes on.
        entry.hevy, entry.failure, entry.pending_since = "pending", None, now
        row.hevy, row.failure = "pending", None
    return OwedRoutine(
        account_id=account_id,
        change_id=change_id,
        session=slug,
        definition=PROGRAMS[change.result["state"]["program"]],
        plan=from_json(RoutinePlan, planned),
        last_written=last_written(row),
        routine_id=routine_id(session, account_id, slug),
        had_written=entry.may_have_written,
        put_back=None if change.undoes is None else to_put_back(session, change, slug),
        began=now,
    )


def last_written(row: ProgramRoutine) -> RoutinePlan | Routine | None:
    if row.written_routine is not None:
        return Routine.from_stored(row.written_routine)
    return row.written_plan and from_json(RoutinePlan, row.written_plan)


def to_put_back(session: Session, undo: Change, slug: str) -> Routine | LeftAlone | None:
    """What Hevy held before the undone change is the user's version of the plan before it. Unless
    that plan was not in Hevy by then: the numbers would be older than the program is now, so the
    plan is written, as it is when there was no routine.

    Asked with the hold on the routine, so no try of the undone change is still going on."""
    undone = session.get_one(Change, undo.undoes)
    if not was_written_before(session, undone, slug):
        return None
    entry = session.get_one(ChangeRoutine, (undone.id, slug))
    if not entry.may_have_written:
        return LEFT_ALONE
    return entry.held_before and Routine.from_stored(entry.held_before)


def was_written_before(session: Session, change: Change, slug: str) -> bool:
    """Whether Hevy held the plan from before this change: every plan of a routine is owed by the
    change that made it, so the one before this one says how its write ended.

    Not by comparing plans. A release can word one differently, and what was recorded before it
    would not be equal to any plan made after."""
    before = (
        select(ChangeRoutine.hevy)
        .join(Change, Change.id == ChangeRoutine.change_id)
        .where(
            Change.account_id == change.account_id,
            Change.id < change.id,
            ChangeRoutine.session == slug,
        )
        .order_by(Change.id.desc())
        .limit(1)
    )
    return session.scalar(before) == "written"


def waits_and_is_due(session: Session, change_id: int, slug: str, now: datetime) -> bool:
    """Asked under the lock, because another worker can have tried it since it was found due."""
    # What does not wait has no `pending_since`, so it is never due.
    asked = select(is_due(now)).where(
        ChangeRoutine.change_id == change_id, ChangeRoutine.session == slug
    )
    return session.scalar(asked) is True


def keep_replaced(session: Session, owed: OwedRoutine, held: Routine | None, now: datetime) -> None:
    """Record what the write is about to replace.

    What Hevy holds is the user's until a write of this change can have arrived. From then on
    the reading before that write stays in `held_before`.

    Each reading is stored right before a write is sent. When an earlier try has read and Hevy now
    holds the whole plan, nothing is left to replace, whoever brought it there, and the reading
    before that stays. Anything less is replaced now, whatever the earlier try may have done. An
    undo writes what the routine was, so that takes the place of the plan."""

    def holds(written: RoutinePlan | Routine) -> bool:
        if held is None:
            return False
        if isinstance(written, Routine):
            return holds_routine(session, owed.account_id, held, owed.session, written)
        return holds_plan(session, owed.account_id, held, owed.definition, written)

    # Its removal takes the entry away.
    lock_account(session, owed.account_id)
    content = held and held.model_dump(mode="json")
    entry = session.get_one(ChangeRoutine, (owed.change_id, owed.session))
    sent = owed.put_back if isinstance(owed.put_back, Routine) else owed.plan
    if entry.read_at is not None and holds(sent):
        return
    # Of a routine that is gone, or never was, nothing differed: `created` says that.
    differed = held is not None and owed.last_written is not None and not holds(owed.last_written)
    entry.held_before = entry.held_before if entry.may_have_written else content
    entry.replaced, entry.may_have_written = content, True
    entry.read_at, entry.differed = now, differed


def end(session: Session, owed: OwedRoutine, result: RoutineResult, now: datetime) -> None:
    lock_account(session, owed.account_id)
    row = session.get_one(ProgramRoutine, (owed.account_id, owed.session), populate_existing=True)
    if row.writing_since != owed.began:
        # It took so long that somebody else went on with it, and records what comes of that.
        return
    row.writing_since = None
    written_at = now if result.hevy == "written" else None
    entry = session.get_one(ChangeRoutine, (owed.change_id, owed.session))
    created = routine_id(session, owed.account_id, owed.session) not in (None, owed.routine_id)
    if result.hevy == "failed" and not created:
        # Hevy refused it or was not asked, so this try changed nothing. It can also have taken the
        # creation of the routine and refused what came after.
        entry.may_have_written = owed.had_written
    entry.hevy, entry.failure = result.hevy, result.failure
    entry.pending_since = (entry.pending_since or now) if result.hevy == "pending" else None
    entry.written_at = written_at
    # New in Hevy also when an earlier try of this change created it and nobody learned of that.
    entry.created = None if written_at is None else bool(result.created or entry.replaced is None)
    if written_at is not None:
        row.written_plan, row.written_at = to_json(owed.plan), written_at
        # What was left alone is what it was before the undone change.
        if owed.put_back is not LEFT_ALONE or result.created:
            restored = owed.put_back if isinstance(owed.put_back, Routine) else None
            row.written_routine = restored and restored.model_dump(mode="json")
    if row.change_id != owed.change_id:
        # A newer change planned the routine meanwhile. It is that one's to write now.
        return
    row.hevy, row.failure = result.hevy, result.failure
    session.flush()
    if written_at is not None:
        reopen(session, owed, written_at)


def routine_id(session: Session, account_id: int, slug: str) -> str | None:
    """The ID in Hevy of the routine Ninety owns."""
    owned = select(HevyRoutine.hevy_id).where(
        HevyRoutine.account_id == account_id, HevyRoutine.session == slug
    )
    return session.scalar(owned)


def reopen(session: Session, owed: OwedRoutine, written_at: datetime) -> None:
    """A workout started before the routine was written used the old numbers (section 8.6)."""
    current = read_current_program(session, owed.account_id)
    assert current is not None
    tracks = tracks_planned([owed.plan])
    state = open_anew(current.state, tracks, written_at)
    program = session.get_one(Program, owed.account_id)
    program.state, program.version = to_json(state), program.version + 1
    session.flush()
    moved = replace(current, state=state, version=program.version)
    follow(session, owed.account_id, moved, from_version=current.version, reopened=tracks)
