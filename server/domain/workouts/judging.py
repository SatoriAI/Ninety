"""Judging one workout, and storing what came of it."""

from datetime import datetime
from typing import Any, cast

from ninety_engine.codec import to_json
from ninety_engine.core import advance
from ninety_engine.state import WorkoutResult
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.accounts.locking import lock_account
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


def judge_workout(session: Session, record: Workout, read: api.Workout, now: datetime) -> None:
    lock_account(session, record.account_id)
    routines, lifts = routines_of(session, record.account_id), lifts_of(session, record.account_id)
    judge_result(session, record, as_result(read, routines, lifts), now)


def judge_result(session: Session, record: Workout, result: WorkoutResult, now: datetime) -> None:
    """Hold the workout, or propose what it moves. Only a `queued` one is judged, so that whatever
    was decided about a workout stands, however often it arrives.

    The account stays locked until the transaction ends: two workouts are judged one after the
    other, and against the program as it is then."""
    account_id = record.account_id
    mark_stale(session, account_id, now)
    # It was read before the lock, so another process can have judged it since.
    session.refresh(record)
    if record.status != "queued":
        return
    record.started_at, record.session = result.started_at, result.session
    if read_switches(session, account_id).paused:
        return settle(record, "held", "paused")
    current = read_current_program(session, account_id)
    if current is None:
        return settle(record, "held", "no_program")
    tracks = {
        track
        for routine in current.definition.sessions
        if routine.slug == result.session
        for track in routine.tracks
    }
    if tracks & holders(session, account_id).keys():
        return settle(record, "held", "awaiting_decision")
    advanced = advance(current.definition, current.state, current.prefs, result)
    verdicts = cast(Any, to_json(advanced))["verdicts"]
    if advanced.reason is not None:
        return settle(record, "held", advanced.reason.value, verdicts)
    proposal = propose(session, account_id, "workout", JudgedWorkout(record.id, advanced), now)
    # For the type checker: there is a program, and nothing holds the tracks.
    assert isinstance(proposal, Proposal)
    settle(record, "proposed", None, verdicts)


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
