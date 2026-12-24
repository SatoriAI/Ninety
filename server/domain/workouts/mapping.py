"""A workout as Hevy has it, in the engine's terms."""

from collections.abc import Mapping

from ninety_engine.program import LiftSlug, SessionSlug
from ninety_engine.state import LoggedExercise, LoggedSet, SetKind, WorkoutResult
from ninety_engine.weights import Unit, Weight

from server.hevy.api import NotUsable, Workout, WorkoutSet

KINDS = {
    "normal": SetKind.NORMAL,
    "warmup": SetKind.WARMUP,
    "failure": SetKind.FAILURE,
    "dropset": SetKind.DROPSET,
}


def as_result(
    workout: Workout, sessions: Mapping[str, str], lifts: Mapping[str, str]
) -> WorkoutResult:
    """`sessions` are the routines Ninety owns, by their ID in Hevy, and `lifts` the lifts by the ID
    of their exercise template. No title decides anything, and what is in neither is left out."""
    session = None if workout.routine_id is None else sessions.get(workout.routine_id)
    logged: dict[str, list[LoggedSet]] = {}
    for exercise in workout.exercises:
        lift = lifts.get(exercise.exercise_template_id)
        if lift is not None:
            # A lift can be in a workout more than once; its sets are judged as one row.
            counted = logged.setdefault(lift, [])
            counted += [one for one in map(as_logged_set, exercise.sets) if one is not None]
    return WorkoutResult(
        session=None if session is None else SessionSlug(session),
        started_at=workout.start_time,
        exercises=tuple(
            LoggedExercise(LiftSlug(lift), tuple(sets)) for lift, sets in logged.items()
        ),
    )


def as_logged_set(logged: WorkoutSet) -> LoggedSet | None:
    """`None` for a set of a type nobody can count. A value nobody can judge by is no value, and
    never 0, which would be a failed attempt or an empty bar."""
    kind = None if isinstance(logged.type, NotUsable) else KINDS.get(logged.type)
    if kind is None:
        return None
    weight, reps = logged.weight_kg, logged.reps
    return LoggedSet(
        weight=None
        if weight is None or isinstance(weight, NotUsable)
        # Plain digits, without the exponent a number in JSON can have.
        else Weight(f"{weight:f}", Unit.KG),
        reps=None if isinstance(reps, NotUsable) else reps,
        kind=kind,
    )
