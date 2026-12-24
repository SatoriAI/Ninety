"""Finished workouts and program variants for the tests of `advance`."""

from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from test_plan_tables import BENCH, DAYS, OPENED

from ninety_engine.core import direct_training_max, initial_state
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.prefs import default_prefs
from ninety_engine.program import LiftSlug, ProgramDefinition, SessionSlug, TrackSlug
from ninety_engine.state import (
    LoggedExercise,
    LoggedSet,
    Outcome,
    ProgramState,
    QuotedSet,
    SetKind,
    WeekResult,
    WorkoutResult,
)
from ninety_engine.weights import Unit, Weight

KG_PREFS = default_prefs(FIVE_THREE_ONE, Unit.KG)
LB_PREFS = default_prefs(FIVE_THREE_ONE, Unit.LB)


def day(number: int) -> datetime:
    """The start of a workout on a day counted from the one the program was opened."""
    return OPENED + timedelta(days=number)


def logged(sets: str) -> tuple[LoggedSet, ...]:
    """`62.5x5, 80x8 (failure)` as section 12 writes it, in kilograms."""
    parsed = []
    for one in filter(None, sets.split(", ")):
        figures, _, kind = one.partition(" ")
        weight, reps = figures.split("x")
        kind = kind.strip("()") or "normal"
        parsed.append(LoggedSet(Weight(weight, Unit.KG), int(reps), SetKind(kind)))
    return tuple(parsed)


def workout(sets: str, lift: str = BENCH, on: int = 1, session: str | None = None) -> WorkoutResult:
    """One lift, trained from its own routine unless another session is named."""
    exercise = LoggedExercise(LiftSlug(lift), logged(sets))
    return WorkoutResult(SessionSlug(session or lift), day(on), (exercise,))


def new_state(
    maxes: Mapping[TrackSlug, int],
    unit: Unit = Unit.KG,
    program: ProgramDefinition = FIVE_THREE_ONE,
) -> ProgramState:
    entered = {slug: direct_training_max(Weight(tm, unit)) for slug, tm in maxes.items()}
    return initial_state(program, entered, OPENED)


BENCH_AT_95 = new_state(dict.fromkeys(DAYS, 95))


def with_progression(**changes: Any) -> ProgramDefinition:
    """5/3/1 with another option of D10, D11 or D20."""
    tracks = []
    for track in FIVE_THREE_ONE.tracks:
        (stage,) = track.stages
        stage = replace(stage, progression=replace(stage.progression, **changes))
        tracks.append(replace(track, stages=(stage,)))
    return replace(FIVE_THREE_ONE, tracks=tuple(tracks))


def with_completion(**changes: Any) -> ProgramDefinition:
    """5/3/1 with another option of D17, D18 or D19."""
    return replace(FIVE_THREE_ONE, completion=replace(FIVE_THREE_ONE.completion, **changes))


def quote(position: int, weight: str, reps: int, prescribed: int) -> QuotedSet:
    return QuotedSet(position, Weight(weight, Unit.KG), reps, prescribed)


def complete(week: int, weight: str, reps: int, prescribed: int) -> WeekResult:
    """A complete week with the AMRAP set of 5/3/1, its third."""
    return WeekResult(week, Outcome.COMPLETE, amrap=quote(3, weight, reps, prescribed))
