"""Changes that move no track: a training max set by hand and a change of unit (sections 3.2
and 6.4). Neither touches `opened_at`: the server moves it when it writes the routines, and
until then no workout that was counted can count again (section 8.6)."""

from dataclasses import replace

from ninety_engine.explaining import manual_change, refuse_unfit
from ninety_engine.planning import plan_routines, refuse
from ninety_engine.plans import Replan
from ninety_engine.prefs import UserPrefs
from ninety_engine.program import ProgramDefinition, TrackSlug
from ninety_engine.rounding import converted_training_max
from ninety_engine.state import Outcome, ProgramState, TrackState, WeekResult
from ninety_engine.validating import validate_prefs, validate_program, validate_state
from ninety_engine.weights import Explained, Unit, Weight

# `floor_tm` after a change of unit in a program without a grid (section 3.2): a weight in
# kilograms has no exact decimal in pounds.
DEFAULT_GRID = {Unit.KG: Weight("0.5", Unit.KG), Unit.LB: Weight(1, Unit.LB)}


def replace_training_max(
    program: ProgramDefinition,
    state: ProgramState,
    prefs: UserPrefs,
    slug: TrackSlug,
    tm: Weight | Explained,
) -> Replan:
    # For its refusals: the state has to be one that can be planned.
    plan_routines(program, state, prefs)
    track = state.track(slug)
    weight = tm if isinstance(tm, Weight) else tm.weight
    if weight.unit is not prefs.unit:
        raise ValueError(
            f"The training max of {slug} is in {weight.unit.value}, "
            f"the user's unit is {prefs.unit.value}"
        )
    explained = manual_change(track.training_max.weight, tm) if isinstance(tm, Weight) else tm
    refuse_unfit(slug, explained.explanation)
    changed = replace(
        track,
        training_max=explained,
        results=tuple(_corrected(result) for result in track.results),
        first_stage_tm=weight if track.stage == 1 else track.first_stage_tm,
    )
    tracks = tuple(changed if one.track == slug else one for one in state.tracks)
    after = replace(state, tracks=tracks)
    routines = tuple(
        routine
        for routine in plan_routines(program, after, prefs)
        if any(exercise.track == slug for exercise in routine.exercises)
    )
    return Replan(after, routines)


def _corrected(result: WeekResult) -> WeekResult:
    """The change by hand answers the miss, which must not lower the new training max too."""
    if result.outcome is Outcome.COMPLETE_MISSED:
        return WeekResult(result.week, Outcome.COMPLETE)
    return result


def convert_to_unit(program: ProgramDefinition, state: ProgramState, prefs: UserPrefs) -> Replan:
    # In this order, because the last two trust a valid program.
    refuse(validate_program(program))
    refuse(validate_prefs(program, prefs))
    refuse(validate_state(program, state))
    grids = program.training_max.grid or DEFAULT_GRID.values()
    grid = next(grid for grid in grids if grid.unit is prefs.unit)
    after = replace(state, tracks=tuple(_converted(track, grid) for track in state.tracks))
    return Replan(after, plan_routines(program, after, prefs))


def _converted(track: TrackState, grid: Weight) -> TrackState:
    """The track in the unit of `grid`. Its results keep their logged sets in kilograms."""
    try:
        tm = converted_training_max(track.training_max.weight, grid)
        first = tm if track.stage == 1 else converted_training_max(track.first_stage_tm, grid)
    except ValueError as error:
        raise ValueError(f"{track.track}: {error}") from error
    refuse_unfit(track.track, tm.explanation)
    return replace(track, training_max=tm, first_stage_tm=first.weight)
