"""The engine's functions. All are pure: no clock, no I/O, no randomness; every time is an
argument. Each raises `ValueError` when `validate_program` or `validate_prefs` reports a
problem, when the state was written under another program or another revision of it, or when
a weight is not in the user's unit."""

from collections.abc import Mapping
from datetime import datetime

from ninety_engine.advancing import advance_by_hand, advance_by_workout
from ninety_engine.estimating import E1RM_PER_REP as E1RM_PER_REP
from ninety_engine.estimating import estimated_1rm
from ninety_engine.explaining import refuse_unfit
from ninety_engine.planning import plan_routines, refuse
from ninety_engine.plans import Advance, Replan, RoutinePlan
from ninety_engine.prefs import UserPrefs
from ninety_engine.program import ProgramDefinition, TrackSlug
from ninety_engine.replanning import convert_to_unit, replace_training_max
from ninety_engine.rounding import nearer
from ninety_engine.state import Outcome, ProgramState, TrackState, WorkoutResult
from ninety_engine.validating import validate_prefs, validate_program, validate_state
from ninety_engine.weights import KG_PER_LB as KG_PER_LB
from ninety_engine.weights import Explained, Unit, Weight

# The most decimal places of a 1RM and of a training max entered directly (section 3.1).
TM_PLACES = 2
# Decimal places of a weight sent to Hevy (D14).
HEVY_KG_PLACES = 3


def plan(
    program: ProgramDefinition, state: ProgramState, prefs: UserPrefs
) -> tuple[RoutinePlan, ...]:
    """One routine per session, in program order, each track at its own position.

    A set's weight is `TM x percent / 100`, rounded once to a loadable weight, and is built
    together with its explanation. The same arguments always give the same plans."""
    return plan_routines(program, state, prefs)


def advance(
    program: ProgramDefinition, state: ProgramState, prefs: UserPrefs, result: WorkoutResult
) -> Advance:
    """Judge a workout against `plan(program, state, prefs)` and move the tracks it completed.

    Each track of the workout's session is judged on its own (sections 8.2 and 8.3). A track
    that moves gets the workout's start as `opened_at`, so the same workout again is `stale`
    and returns the state unchanged. `prefs` are the ones the routine was last written with."""
    return advance_by_workout(program, state, prefs, result)


def skip(
    program: ProgramDefinition,
    state: ProgramState,
    prefs: UserPrefs,
    track: TrackSlug,
    at: datetime,
) -> Advance:
    """Move one track to its next week without a workout, recorded as `skipped`; `at`
    becomes its `opened_at`, unless that is already later (sections 8.5 and 8.6)."""
    return advance_by_hand(program, state, prefs, track, Outcome.SKIPPED, at)


def count_anyway(
    program: ProgramDefinition,
    state: ProgramState,
    prefs: UserPrefs,
    track: TrackSlug,
    outcome: Outcome,
    at: datetime,
) -> Advance:
    """Move one track with the outcome the user chose for a workout that was held: `complete`
    or `complete_missed` (section 8.3). No logged set is stored. `at` is that workout's
    start and becomes the track's `opened_at`; a workout that did not start after `opened_at`
    is stale and is refused with a `ValueError` (section 8.6)."""
    if outcome not in (Outcome.COMPLETE, Outcome.COMPLETE_MISSED):
        raise ValueError(f"A week is counted as complete or complete_missed, not {outcome!r}")
    return advance_by_hand(program, state, prefs, track, outcome, at)


def set_training_max(
    program: ProgramDefinition,
    state: ProgramState,
    prefs: UserPrefs,
    track: TrackSlug,
    tm: Weight | Explained,
) -> Replan:
    """Replace one track's training max, keeping its position; its earlier `complete_missed`
    results in this cycle become `complete` without sets (section 6.4). A `Weight` is taken
    as entered and gets the manual-change line; an `Explained` from `training_max_from_1rm`
    keeps its own line."""
    refuse(validate_program(program))
    if isinstance(tm, Weight):
        # Only for its limits: the line of a manual change also names the old value.
        direct_training_max(tm)
    elif not isinstance(tm, Explained):
        raise ValueError(f"The training max of {track} is a Weight or an Explained, not {tm!r}")
    # Without a grid a derived training max is the exact product, however long (D4).
    elif program.training_max.grid and tm.weight.decimal_places > TM_PLACES:
        raise ValueError(
            f"The training max of {track} has at most {TM_PLACES} decimal places, "
            f"not {tm.weight.digits}"
        )
    return replace_training_max(program, state, prefs, track, tm)


def change_unit(program: ProgramDefinition, state: ProgramState, prefs: UserPrefs) -> Replan:
    """Convert every training max to the unit of `prefs`, floored to the grid without
    dividing, keeping every position, and plan every routine again (section 3.2)."""
    return convert_to_unit(program, state, prefs)


def initial_state(
    program: ProgramDefinition, training_maxes: Mapping[TrackSlug, Explained], opened_at: datetime
) -> ProgramState:
    """Every track in cycle 1, stage 1, week 1 with no results, under the program's revision.
    `training_maxes` has one entry per track slug, from `training_max_from_1rm` or
    `direct_training_max`."""
    refuse(validate_program(program))
    if not isinstance(training_maxes, Mapping):
        raise ValueError("The training maxes are a mapping with one entry per track")
    slugs = [track.slug for track in program.tracks]
    if missing := [slug for slug in slugs if slug not in training_maxes]:
        raise ValueError(f"No training max for {', '.join(missing)}")
    if unknown := [slug for slug in training_maxes if slug not in slugs]:
        raise ValueError(f"The program has no track {', '.join(map(str, unknown))}")
    for slug, tm in training_maxes.items():
        if not isinstance(tm, Explained):
            raise ValueError(f"The training max of {slug} is an Explained, not {tm!r}")
        refuse_unfit(slug, tm.explanation)
        # Without a grid a derived training max is the exact product, however long (D4).
        if program.training_max.grid and tm.weight.decimal_places > TM_PLACES:
            raise ValueError(
                f"The training max of {slug} has at most {TM_PLACES} decimal places, "
                f"not {tm.weight.digits}"
            )
    tracks = tuple(
        TrackState(
            track=slug,
            training_max=training_maxes[slug],
            cycle=1,
            stage=1,
            week=1,
            results=(),
            opened_at=opened_at,
            first_stage_tm=training_maxes[slug].weight,
        )
        for slug in slugs
    )
    state = ProgramState(program.slug, program.revision, tracks)
    refuse(validate_state(program, state))
    return state


def training_max_from_1rm(
    program: ProgramDefinition, prefs: UserPrefs, weight: Weight, reps: int | None = None
) -> Explained:
    """`floor_tm(1RM x prefs.tm_ratio)`. With `reps` the 1RM is estimated as
    `weight x reps x E1RM_PER_REP + weight`, within the limits of the program's `TrainingMaxRule`;
    `None` means `weight` is a tested 1RM (section 3.1)."""
    problems = (*validate_program(program), *validate_prefs(program, prefs))
    if problems:
        raise ValueError("; ".join(f"{problem.where}: {problem.message}" for problem in problems))
    if weight.unit is not prefs.unit:
        raise ValueError(f"The 1RM is in {weight.unit.value}, the user's unit is another")
    if weight.decimal_places > TM_PLACES:
        raise ValueError(f"A 1RM has at most {TM_PLACES} decimal places, not {weight.digits}")
    if reps is not None and type(reps) is not int:
        raise TypeError(f"Reps are a whole number, not {reps!r}")
    rule = program.training_max
    if reps is None or (reps == 1 and rule.single_rep_is_tested):
        one_rep_max = weight
        source = f"1RM {weight}"
    else:
        most = rule.estimate_max_reps
        if reps < 1 or (most is not None and reps > most):
            raise ValueError(f"A 1RM cannot be estimated from {reps} reps")
        one_rep_max = estimated_1rm(weight, reps)
        source = f"{weight} x {reps} reps: e1RM {one_rep_max}"
    product = one_rep_max.percent(prefs.tm_ratio)
    grid = next((grid for grid in rule.grid if grid.unit is weight.unit), None)
    tm = product if grid is None else product.floored(grid)
    if not tm.amount:
        raise ValueError(f"{weight} is too light for a training max")
    step = "" if tm == product else f"{product.digits} -> "
    return Explained(tm, f"{source} x {prefs.tm_ratio}% = {step}TM {tm}")


def direct_training_max(weight: Weight) -> Explained:
    """A training max as entered, with its line: greater than 0, at most 2 decimal places,
    not rounded (sections 3.1 and 9.2)."""
    if not weight.amount:
        raise ValueError("A training max is greater than 0")
    if weight.decimal_places > TM_PLACES:
        raise ValueError(
            f"A training max has at most {TM_PLACES} decimal places, not {weight.digits}"
        )
    return Explained(weight, f"TM {weight}, entered directly")


def to_hevy_kg(weight: Weight) -> Weight:
    """The weight sent to Hevy, in kilograms: pounds x `KG_PER_LB`, quantized half up to
    `HEVY_KG_PLACES`; kilograms as they are (section 7.4)."""
    if weight.unit is Unit.KG:
        return weight
    exact = weight.in_kg()
    grid = Weight(f"0.{1:0{HEVY_KG_PLACES}}", Unit.KG)
    lower = exact.floored(grid)
    return nearer(exact, lower, lower + grid, ties_up=True)
