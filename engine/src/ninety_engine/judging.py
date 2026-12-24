"""Judging the sets of a finished workout against the plan of a track (section 8.3)."""

from collections.abc import Sequence
from datetime import UTC, datetime

from ninety_engine.explaining import not_advanced
from ninety_engine.planning import refuse
from ninety_engine.plans import ExercisePlan, Held, SetPlan, SetRole, Verdict
from ninety_engine.program import CompletionRule, Lighter, Track
from ninety_engine.state import (
    LoggedSet,
    Outcome,
    QuotedSet,
    SetKind,
    TrackState,
    WeekResult,
    WorkoutResult,
)
from ninety_engine.validating import type_problems
from ninety_engine.weights import Unit, Weight

# A counted set: its weight in kilograms and its reps, both logged.
type Attempt = tuple[Weight, int]


def refuse_moment(moment: datetime, name: str) -> None:
    refuse(type_problems(moment, datetime, name))
    if moment.utcoffset() is None:
        raise ValueError(f"{name}: needs a timezone")


def is_stale(started_at: datetime, track: TrackState) -> bool:
    """Whether a workout started too early to count for the track (section 8.6). In UTC,
    because two times in one zone compare by the clock on the wall, which can show the same
    hour twice."""
    return started_at.astimezone(UTC) <= track.opened_at.astimezone(UTC)


def refuse_workout(workout: WorkoutResult) -> None:
    """Raises `ValueError` for a workout that cannot be compared with a plan."""
    refuse(type_problems(workout, WorkoutResult))
    refuse_moment(workout.started_at, "started_at")
    for exercise in workout.exercises:
        for number, logged in enumerate(exercise.sets, start=1):
            where = f"exercises.{exercise.lift}.sets.{number}"
            if logged.weight is not None and logged.weight.unit is not Unit.KG:
                raise ValueError(f"{where}.weight: is in kilograms, not {logged.weight}")
            if logged.reps is not None and logged.reps < 0:
                raise ValueError(f"{where}.reps: is zero or more, not {logged.reps}")


def judge(
    definition: Track,
    track: TrackState,
    planned: ExercisePlan,
    workout: WorkoutResult,
    rule: CompletionRule,
) -> WeekResult | Verdict:
    """What the workout makes of the track's week, or the verdict that holds the track.

    The checks run in the order of section 8.2. A `WeekResult` is also given for a deload,
    where it is always complete."""

    def held(reason: Held, line: str | None = None) -> Verdict:
        return Verdict(track.track, None, reason, line)

    if is_stale(workout.started_at, track):
        return held(Held.STALE)
    week = definition.stages[track.stage - 1].weeks[track.week - 1]
    main = [planned_set for planned_set in planned.sets if planned_set.role is SetRole.MAIN]
    attempts = [
        attempt
        for exercise in workout.exercises
        if exercise.lift == definition.lift
        for attempt in _attempts(exercise.sets)
    ]
    if len(attempts) < len(main):
        line = not_advanced(track, definition.name, len(attempts), len(main))
        return held(Held.PARTIAL, line)
    matched = _match(main, attempts, rule.tolerance)
    if matched is None:
        if rule.lighter is Lighter.HOLD:
            return held(Held.OFF_PLAN)
        missed = rule.lighter is Lighter.MISSED
        result = WeekResult(track.week, Outcome.COMPLETE_MISSED if missed else Outcome.COMPLETE)
    else:
        extra = [one for one in planned.sets if one.role is SetRole.SUPPLEMENTAL]
        after = attempts[matched[-1] + 1 :]
        if rule.supplemental_required and _match(extra, after, rule.tolerance) is None:
            return held(Held.PARTIAL)
        result = _result(track.week, main, [attempts[index] for index in matched])
    if not week.judged:
        return WeekResult(track.week, Outcome.COMPLETE)
    if result.outcome is Outcome.COMPLETE_MISSED and not rule.missed_reps_advance:
        return held(Held.MISSED_REPS)
    return result


def _attempts(sets: Sequence[LoggedSet]) -> list[Attempt]:
    """The sets that count, in workout order. No reps at all is a failed attempt and counts."""
    return [
        (logged.weight, logged.reps)
        for logged in sets
        if logged.kind in (SetKind.NORMAL, SetKind.FAILURE)
        and logged.weight is not None
        and logged.reps is not None
    ]


def _match(
    planned: Sequence[SetPlan], attempts: Sequence[Attempt], tolerance: Weight
) -> tuple[int, ...] | None:
    """The index of one attempt for each planned set, in workout order, each heavy enough:
    the choice with the most weights as prescribed, and of those the earliest."""
    # `best[start]` is the choice for the planned sets seen so far, the last ones first, among
    # the attempts from `start` on: how many weights are as prescribed, and the indices.
    best: list[tuple[int, tuple[int, ...]] | None] = [(0, ())] * (len(attempts) + 1)
    for one in reversed(planned):
        prescribed = one.load.weight.in_kg()
        chosen: list[tuple[int, tuple[int, ...]] | None] = [None] * (len(attempts) + 1)
        for start in reversed(range(len(attempts))):
            chosen[start] = later = chosen[start + 1]
            weight, _ = attempts[start]
            rest = best[start + 1]
            if rest is None or weight + tolerance < prescribed:
                continue
            exact = rest[0] + (weight <= prescribed + tolerance)
            if later is None or exact >= later[0]:
                chosen[start] = (exact, (start, *rest[1]))
        best = chosen
    return None if best[0] is None else best[0][1]


def _result(week: int, main: Sequence[SetPlan], matched: Sequence[Attempt]) -> WeekResult:
    quotes = [
        QuotedSet(position, weight, reps, planned.reps)
        for position, (planned, (weight, reps)) in enumerate(
            zip(main, matched, strict=True), start=1
        )
    ]
    missed = next((quote for quote in quotes if quote.reps < quote.prescribed_reps), None)
    return WeekResult(
        week,
        Outcome.COMPLETE if missed is None else Outcome.COMPLETE_MISSED,
        amrap=quotes[-1] if main[-1].amrap else None,
        missed=missed,
    )
