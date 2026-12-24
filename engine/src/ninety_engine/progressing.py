"""Moving a track out of its week, and the training max that follows (sections 6 and 8.4)."""

from dataclasses import replace
from datetime import UTC, datetime

from ninety_engine.estimating import estimated_1rm
from ninety_engine.explaining import complete_cause, missed_cause, skipped_cause
from ninety_engine.program import (
    AddIncrements,
    FromFirstStage,
    Keep,
    ProgramDefinition,
    Reestimate,
    ScaleTo,
    StageMove,
    Step,
    Track,
    TrainingMaxRule,
)
from ninety_engine.rounding import quoted
from ninety_engine.state import Outcome, TrackState, WeekResult
from ninety_engine.weights import Explained, Weight


def leave_week(
    program: ProgramDefinition,
    definition: Track,
    track: TrackState,
    result: WeekResult,
    opened_at: datetime,
    ratio: int,
) -> TrackState:
    """The track in its next week, or in week 1 of its next cycle on the training max its
    results give. A week that is not judged leaves no result."""
    stage = definition.stages[track.stage - 1]
    at_once = stage.progression.missed_applies_at_once
    missed_before = _first(track.results, Outcome.COMPLETE_MISSED) is not None
    if stage.weeks[track.week - 1].judged:
        track = replace(track, results=(*track.results, result))
    # Never back: an earlier time would let a workout that was counted count again.
    opened_at = max(track.opened_at, opened_at, key=lambda moment: moment.astimezone(UTC))
    track = replace(track, opened_at=opened_at)
    missed = _first(track.results, Outcome.COMPLETE_MISSED) is not None
    if track.week < len(stage.weeks):
        if at_once and missed and not missed_before:
            track = _on(track, _next_training_max(program, definition, track, ratio))
        return replace(track, week=track.week + 1)
    # A miss that changed the training max at once does not change it again.
    settled = at_once and missed_before
    tm = track.training_max if settled else _next_training_max(program, definition, track, ratio)
    step, _ = _step(program, definition, track)
    to_stage = {
        StageMove.STAY: track.stage,
        StageMove.NEXT: track.stage + 1,
        StageMove.FIRST: 1,
    }[step.stage]
    opened = replace(track, cycle=track.cycle + 1, stage=to_stage, week=1, results=())
    return _on(opened, tm)


def _on(track: TrackState, tm: Explained) -> TrackState:
    """The track on a training max, which is also its first-stage one while it is there."""
    first_stage_tm = tm.weight if track.stage == 1 else track.first_stage_tm
    return replace(track, training_max=tm, first_stage_tm=first_stage_tm)


def _first(results: tuple[WeekResult, ...], outcome: Outcome) -> WeekResult | None:
    return next((result for result in results if result.outcome is outcome), None)


def _step(program: ProgramDefinition, definition: Track, track: TrackState) -> tuple[Step, str]:
    """What the results of the cycle ask for, and the part of the line that says why: any
    miss, then any skip, then all complete (section 6)."""
    rule = definition.stages[track.stage - 1].progression
    unit = track.training_max.weight.unit
    if missed := _first(track.results, Outcome.COMPLETE_MISSED):
        return rule.missed, missed_cause(missed, unit, program.completion.lighter)
    if skipped := _first(track.results, Outcome.SKIPPED):
        return rule.skipped, skipped_cause(skipped)
    return rule.complete, complete_cause(track.results[-1], unit)


def _next_training_max(
    program: ProgramDefinition, definition: Track, track: TrackState, ratio: int
) -> Explained:
    """The training max after the results of the cycle, with its line (section 9.2). A change
    that would leave nothing on the bar leaves the training max as it is, and says so."""
    step, cause = _step(program, definition, track)
    tm = track.training_max.weight
    increment = next(one for one in definition.increments if one.unit is tm.unit)
    match step.tm:
        case Keep():
            weight, change = tm, f"TM stays {tm}"
        case AddIncrements(count) if count > 0:
            weight = tm + increment.times(count)
            change = f"TM {tm.digits} -> {weight}"
        case AddIncrements(count):
            weight, change = _shifted(tm, tm, count, increment, "TM")
        case FromFirstStage(count):
            weight, change = _shifted(tm, track.first_stage_tm, count, increment, "first-stage TM")
        case ScaleTo(percent):
            weight, change = _scaled(tm, percent, program.training_max)
        case Reestimate(fallback):
            weight, change = _reestimated(track, ratio, program.training_max) or _scaled(
                tm, fallback, program.training_max
            )
    return Explained(weight, f"{cause}{change}")


def _shifted(
    tm: Weight, base: Weight, count: int, increment: Weight, name: str
) -> tuple[Weight, str]:
    step = increment.times(abs(count))
    change = f"{name} {base.digits} {'+' if count > 0 else '-'} {abs(count)} x {increment.digits}"
    if count < 0 and base <= step:
        return tm, f"{change} -> 0: TM stays {tm}"
    weight = base + step if count > 0 else base - step
    return weight, f"{change} = {weight}"


def _scaled(tm: Weight, percent: int, rule: TrainingMaxRule) -> tuple[Weight, str]:
    exact = tm.percent(percent)
    weight = _floored(exact, rule)
    change = f"TM {tm.digits} x {percent}% = "
    if not weight.amount:
        return tm, f"{change}{exact.digits} -> 0: TM stays {tm}"
    return weight, f"{change}{'' if weight == exact else f'{exact.digits} -> '}{weight}"


def _reestimated(track: TrackState, ratio: int, rule: TrainingMaxRule) -> tuple[Weight, str] | None:
    """The estimate from the missed AMRAP set of the first missed week, or `None` where
    section 6.2 leaves it undefined or section 3.1 allows no estimate. It is made from the
    weight as the line quotes it, so that it can be repeated by hand."""
    tm = track.training_max.weight
    week = _first(track.results, Outcome.COMPLETE_MISSED)
    missed = week.missed if week else None
    if week is None or missed is None or missed != week.amrap or not missed.reps:
        return None
    if rule.estimate_max_reps is not None and missed.reps > rule.estimate_max_reps:
        return None
    weight = quoted(missed.weight, tm.unit)
    tested = missed.reps == 1 and rule.single_rep_is_tested
    one_rep_max = weight if tested else estimated_1rm(weight, missed.reps)
    exact = one_rep_max.percent(ratio)
    estimate = _floored(exact, rule)
    if not estimate.amount or estimate > tm:
        return tm, f"re-estimate -> {estimate.digits}: TM stays {tm}"
    step = "" if estimate == exact else f"{exact.digits} -> "
    source = f"{'1RM' if tested else 'e1RM'} {one_rep_max.digits}"
    return estimate, f"{source} x {ratio}% = {step}TM {estimate}"


def _floored(weight: Weight, rule: TrainingMaxRule) -> Weight:
    """`floor_tm` (section 3.2); the exact weight in a program without a grid (D4)."""
    grid = next((grid for grid in rule.grid if grid.unit is weight.unit), None)
    return weight if grid is None else weight.floored(grid)
