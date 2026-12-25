"""A workout nobody trained, for a demo program."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from ninety_engine.core import plan, to_hevy_kg
from ninety_engine.plans import SetRole
from ninety_engine.program import TrackSlug
from ninety_engine.state import LoggedExercise, LoggedSet, WorkoutResult
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.locking import lock_account
from server.domain.programs.reading import CurrentProgram, read_current_program
from server.domain.proposals.calculating import Missing
from server.domain.workouts.judging import Accept, judge_result
from server.domain.workouts.models import Workout
from server.domain.workouts.recalculating import look_again
from server.domain.workouts.viewing import WorkoutView


class SimulatedResult(Enum):
    AS_PLANNED = "as_planned"
    MISSED_REPS = "missed_reps"
    PARTIAL = "partial"


class NotSimulated(Enum):
    NOT_DEMO = "not_demo"


def simulate(
    sessions: sessionmaker[Session],
    account_id: int,
    track: TrackSlug,
    asked: SimulatedResult,
    now: datetime,
    accept: Accept,
) -> WorkoutView | Missing | NotSimulated:
    """Record and judge it like one that was read from Hevy, and let `accept` do its part with no
    transaction open."""
    with sessions.begin() as session:
        judged = judge_simulated(session, account_id, track, asked, now)
    if not isinstance(judged, Judged):
        return judged
    if judged.proposal_id is not None:
        accept(judged.proposal_id)
    [workout] = look_again(sessions, account_id, [judged.workout_id], now)
    return workout


@dataclass(frozen=True)
class Judged:
    workout_id: int
    proposal_id: int | None


def judge_simulated(
    session: Session, account_id: int, track: TrackSlug, asked: SimulatedResult, now: datetime
) -> Judged | Missing | NotSimulated:
    """Its sets are made here, judged and dropped."""
    lock_account(session, account_id)
    program = read_current_program(session, account_id)
    if program is None:
        return Missing.PROGRAM
    if not program.demo:
        return NotSimulated.NOT_DEMO
    if track not in [one.track for one in program.state.tracks]:
        return Missing.TRACK
    record = Workout(
        account_id=account_id,
        source="demo",
        status="queued",
        verdicts=[],
        recorded_at=now,
        queued_at=now,
        attempts=0,
    )
    session.add(record)
    session.flush()
    result = simulated_workout(program, track, asked, now)
    return Judged(record.id, judge_result(session, record, result, now, asked_by_user=True))


def simulated_workout(
    program: CurrentProgram, track: TrackSlug, asked: SimulatedResult, now: datetime
) -> WorkoutResult:
    [(session, exercise)] = [
        (routine.session, exercise)
        for routine in plan(program.definition, program.state, program.prefs)
        for exercise in routine.exercises
        if exercise.track == track
    ]
    planned = [one for one in exercise.sets if one.role is SetRole.MAIN]
    # In the kilograms Hevy would have.
    logged = [LoggedSet(to_hevy_kg(one.load.weight), one.reps) for one in planned]
    if asked is SimulatedResult.PARTIAL:
        logged.pop()
    elif asked is SimulatedResult.MISSED_REPS:
        logged[-1] = LoggedSet(logged[-1].weight, planned[-1].reps - 1)
    return WorkoutResult(session, now, (LoggedExercise(exercise.lift, tuple(logged)),))
