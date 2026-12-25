"""Undoing the last change: the program goes back in one transaction, and then its routines do."""

from datetime import datetime
from enum import Enum

from ninety_engine.codec import from_json, to_json
from ninety_engine.core import plan
from ninety_engine.plans import Advance
from ninety_engine.prefs import UserPrefs
from ninety_engine.state import ProgramState
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from server.domain.changes.accepting import cannot_reach_hevy, owe_routines
from server.domain.changes.allowing import the_user_wrote_first
from server.domain.changes.finishing import Clock, finish_change
from server.domain.changes.following import follow, tracks_of
from server.domain.changes.listing import undoable_change
from server.domain.changes.models import Actor, Change
from server.domain.changes.opening_anew import never_earlier, open_anew, tracks_planned
from server.domain.hevy_routines.gate import WriteGate
from server.domain.programs.catalogue import PROGRAMS
from server.domain.programs.models import Program
from server.domain.programs.reading import read_current_program
from server.domain.proposals.models import Proposal
from server.domain.proposals.proposing import mark_stale, written_plans
from server.domain.settings.switches import read_switches
from server.domain.workouts.draining import judge_waiting
from server.domain.workouts.models import Workout


class NotUndone(Enum):
    NOT_FOUND = "not_found"
    MCP_WRITES_OFF = "mcp_writes_off"
    FOR_THE_USER = "assistant_not_allowed"
    NOT_UNDOABLE = "change_not_undoable"
    HEVY_NOT_CONNECTED = "hevy_not_connected"
    HEVY_UNAVAILABLE = "hevy_unavailable"
    WORKOUTS_UNJUDGED = "workouts_unjudged"


def undo(gate: WriteGate, change_id: int, applied_by: Actor, clock: Clock) -> int | NotUndone:
    """Return the ID of the undo, whatever became of its routines, and also when it was made before:
    then the routines it still owes are tried again.

    It commits by itself, one transaction at a time, and none is open while Hevy answers."""
    account_id, sessions = gate.account.account_id, gate.account.sessions
    with sessions.begin() as session:
        found = look_up(session, account_id, change_id, applied_by, clock())
        if isinstance(found, NotUndone):
            return found
        not_made = found.id == change_id
        waits_for_hevy = not_made and bool(found.result["plans"])
    if waits_for_hevy and (unreachable := cannot_reach_hevy(gate, clock())):
        return NotUndone(unreachable.value)
    if not_made and (unjudged := judge_waiting(gate.account, clock())):
        return NotUndone(unjudged.value)
    with sessions.begin() as session:
        found = look_up(session, account_id, change_id, applied_by, clock())
        if isinstance(found, NotUndone):
            return found
        # Somebody else can have undone it a moment ago.
        made = found.id != change_id
        undo_id = found.id if made else put_back(session, found, applied_by, clock())
    finish_change(gate, undo_id, clock)
    return undo_id


def look_up(
    session: Session, account_id: int, change_id: int, applied_by: Actor, now: datetime
) -> Change | NotUndone:
    """The change when it can be undone, and its undo when it has been. Asked twice, like
    `look_up` in `accepting.py`."""
    mark_stale(session, account_id, now)
    change = session.scalar(
        select(Change).where(Change.id == change_id, Change.account_id == account_id)
    )
    if change is None:
        return NotUndone.NOT_FOUND
    if applied_by == "assistant" and not read_switches(session, account_id).mcp_writes:
        return NotUndone.MCP_WRITES_OFF
    if applied_by == "assistant" and not the_user_wrote_first(session, account_id):
        # An undo writes the plan from before, and would create the routine for it.
        return NotUndone.FOR_THE_USER
    if made := session.scalar(select(Change).where(Change.undoes == change_id)):
        return made
    return change if undoable_change(session, account_id) == change_id else NotUndone.NOT_UNDOABLE


def put_back(session: Session, change: Change, applied_by: Actor, now: datetime) -> int:
    """Move the program back and record the undo, all or nothing. Return the ID of the undo."""
    account_id = change.account_id
    current = read_current_program(session, account_id)
    # For the type checker: there is a program since the change, and only the first had none before.
    assert current is not None and change.proposal_id is not None
    prefs = from_json(UserPrefs, change.preferences_before)
    # Written routines have opened tracks since then, also of older changes.
    state = never_earlier(from_json(ProgramState, change.state_before), current.state)
    planned = {routine["session"] for routine in change.result["plans"]}
    plans = tuple(
        routine
        for routine in plan(PROGRAMS[state.program], state, prefs)
        if routine.session in planned
    )
    state = open_anew(state, tracks_planned(plans), now)
    program = session.get_one(Program, account_id)
    program.state, program.preferences = to_json(state), change.preferences_before
    assert change.demo_before is not None  # For the type checker, as above.
    program.demo, program.version = change.demo_before, current.version + 1
    if change.kind == "program":
        program.created_at = start_of_the_program_before(session, change)
    undone = Change(
        account_id=account_id,
        kind="undo",
        applied_by=applied_by,
        created_at=now,
        workout_id=change.workout_id,
        undoes=change.id,
        state_before=to_json(current.state),
        preferences_before=to_json(current.prefs),
        demo_before=current.demo,
        routines_before=written_plans(session, account_id, planned),
        result=to_json(Advance(state, plans, ())),
        preferences_after=change.preferences_before,
        demo_after=change.demo_before,
    )
    session.add(undone)
    session.flush()
    owe_routines(session, undone, [str(routine.session) for routine in plans], now)
    # It is `counted`: a workout counts by one change, and this is the one.
    session.execute(update(Workout).where(Workout.id == change.workout_id).values(status="undone"))
    moved = read_current_program(session, account_id)
    assert moved is not None
    touched = tracks_of(session, session.get_one(Proposal, change.proposal_id))
    follow(session, account_id, moved, from_version=current.version, undone=touched)
    # What did not follow ends here, and the workouts behind it are judged again.
    mark_stale(session, account_id, now)
    return undone.id


def start_of_the_program_before(session: Session, change: Change) -> datetime:
    """A program starts when the change that makes it is accepted. Those in between were undone."""
    undone = select(Change.undoes).where(
        Change.account_id == change.account_id, Change.undoes.is_not(None)
    )
    return session.scalars(
        select(Change.created_at)
        .where(
            Change.account_id == change.account_id,
            Change.kind == "program",
            Change.id < change.id,
            Change.id.not_in(undone),
        )
        .order_by(Change.id.desc())
        .limit(1)
    ).one()
