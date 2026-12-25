"""Judging one workout, and storing what came of it."""

from collections.abc import Callable, Collection
from dataclasses import replace
from datetime import datetime
from typing import Any, cast

from ninety_engine.codec import from_json, to_json
from ninety_engine.core import advance
from ninety_engine.program import TrackSlug
from ninety_engine.state import ProgramState, TrackState, WorkoutResult
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.accounts.locking import lock_account
from server.domain.changes.models import Change
from server.domain.hevy_routines.models import HevyExercise, HevyRoutine
from server.domain.programs.reading import read_current_program
from server.domain.proposals.calculating import JudgedWorkout
from server.domain.proposals.listing import holders
from server.domain.proposals.models import Proposal
from server.domain.proposals.proposing import mark_stale, propose
from server.domain.settings.switches import read_switches
from server.domain.workouts.following import NOT_QUEUED
from server.domain.workouts.mapping import as_result
from server.domain.workouts.models import Workout
from server.hevy import api

# Accepts a proposal by its ID, or leaves it to the user. It commits by itself, so it is called with
# no transaction open.
type Accept = Callable[[int], None]


def judge_workout(
    session: Session,
    record: Workout,
    read: api.Workout,
    now: datetime,
    *,
    asked_by_user: bool = False,
    stands_for: int | None = None,
) -> int | None:
    lock_account(session, record.account_id)
    routines, lifts = routines_of(session, record.account_id), lifts_of(session, record.account_id)
    result = as_result(read, routines, lifts)
    return judge_result(
        session, record, result, now, asked_by_user=asked_by_user, stands_for=stands_for
    )


def judge_result(
    session: Session,
    record: Workout,
    result: WorkoutResult,
    now: datetime,
    *,
    asked_by_user: bool = False,
    stands_for: int | None = None,
) -> int | None:
    """Hold the workout, or propose what it moves. Only a `queued` one is judged, so that whatever
    was decided about a workout stands, however often it arrives. In a dry run `record` is made up,
    and `stands_for` the one there is of the same workout.

    The account stays locked until the transaction ends: two workouts are judged one after the
    other, and against the program as it is then.

    Return the ID of the proposal when it is for `Accept`: automatic mode is on, and either nobody
    has judged the workout before or the user asks for it now. Any other proposal can be one the
    user has seen waiting, or waits because of one."""
    account_id = record.account_id
    mark_stale(session, account_id, now)
    # It was read before the lock, so another process can have judged it since.
    session.refresh(record)
    if record.status != "queued":
        return None
    # Set by the first judging, whatever came of it.
    never_judged = record.started_at is None
    record.started_at, record.session = result.started_at, result.session
    switches = read_switches(session, account_id)
    if switches.paused:
        settle(record, "held", "paused")
        return None
    current = read_current_program(session, account_id)
    if current is None:
        settle(record, "held", "no_program")
        return None
    tracks = {
        track
        for routine in current.definition.sessions
        if routine.slug == result.session
        for track in routine.tracks
    }
    if tracks & holders(session, account_id).keys():
        settle(record, "held", "awaiting_decision")
        return None
    state = state_to_judge_by(session, account_id, stands_for or record.id, current.state, tracks)
    advanced = advance(current.definition, state, current.prefs, result)
    verdicts = cast(Any, to_json(advanced))["verdicts"]
    if advanced.reason is not None:
        settle(record, "held", advanced.reason.value, verdicts)
        return None
    proposal = propose(session, account_id, "workout", JudgedWorkout(record.id, advanced), now)
    # For the type checker: there is a program, and nothing holds the tracks.
    assert isinstance(proposal, Proposal)
    settle(record, "proposed", None, verdicts)
    return proposal.id if switches.automatic and (never_judged or asked_by_user) else None


def state_to_judge_by(
    session: Session,
    account_id: int,
    workout_id: int,
    state: ProgramState,
    tracks: Collection[TrackSlug],
) -> ProgramState:
    """The program as it stands, but for a workout whose change was undone. Nobody but the user asks
    for that one, and the undo opened its lift after it. So it is judged by when the lift was opened
    before the change, as long as the lift stands where it stood then (section 8.7 of the rules).

    A workout that is judged was undone if a change names it, or it would be `counted`, and its lift
    would stand elsewhere. The undos name it too, and change nothing: they came after it, and so did
    the time at which its lift was opened then.
    One that was counted and undone more than once has the first of those times: the later ones
    are of undoing it."""
    changes = session.scalars(
        select(Change.state_before)
        .where(
            # For the index, and nothing can show it: the workout is of the account anyway.
            Change.account_id == account_id,
            Change.workout_id == workout_id,
        )
        .order_by(Change.id.desc())
    )
    # Each is older than the one before it, so the first one is what stays.
    opened = {
        where_it_stands(track): track.opened_at
        for before in changes
        for track in from_json(ProgramState, before).tracks
        if track.track in tracks
    }
    return replace(
        state,
        tracks=tuple(
            replace(track, opened_at=opened.get(where_it_stands(track), track.opened_at))
            for track in state.tracks
        ),
    )


def where_it_stands(track: TrackState) -> tuple[object, ...]:
    return track.track, track.cycle, track.week, track.training_max.weight


def settle(record: Workout, status: Any, held: str | None, verdicts: Any = ()) -> None:
    record.status, record.held, record.verdicts = status, held, list(verdicts)
    for name, value in NOT_QUEUED.items():
        setattr(record, name, value)


def routines_of(session: Session, account_id: int) -> dict[str, str]:
    """The session of each routine Ninety owns, by the routine's ID in Hevy."""
    rows = session.scalars(select(HevyRoutine).where(HevyRoutine.account_id == account_id))
    return {row.hevy_id: row.session for row in rows if row.hevy_id is not None}


def lifts_of(session: Session, account_id: int) -> dict[str, str]:
    rows = session.scalars(select(HevyExercise).where(HevyExercise.account_id == account_id))
    return {row.template_id: row.lift for row in rows}
