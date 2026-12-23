"""The engine's functions. All are pure: no clock, no I/O, no randomness; every time is an
argument. Each raises `ValueError` when `validate_program` or `validate_prefs` reports a
problem, when the state was written under another program or another revision of it, or when
a weight is not in the user's unit."""

from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal

from ninety_engine.plans import Advance, Replan, RoutinePlan
from ninety_engine.prefs import UserPrefs
from ninety_engine.program import ProgramDefinition, TrackSlug
from ninety_engine.state import Outcome, ProgramState, WorkoutResult
from ninety_engine.weights import Explained, Weight

KG_PER_LB = Decimal("0.45359237")
# `e1RM = weight x reps x E1RM_PER_REP + weight`; exactly this, not 1/30 (section 3.1).
E1RM_PER_REP = Decimal("0.0333")
# Decimal places of a weight sent to Hevy (D14).
HEVY_KG_PLACES = 3


def plan(
    program: ProgramDefinition, state: ProgramState, prefs: UserPrefs
) -> tuple[RoutinePlan, ...]:
    """One routine per session, in program order, each track at its own position.

    A set's weight is `TM x percent / 100`, rounded once to a loadable weight, and is built
    together with its explanation. The same arguments always give the same plans."""
    raise NotImplementedError


def advance(
    program: ProgramDefinition, state: ProgramState, prefs: UserPrefs, result: WorkoutResult
) -> Advance:
    """Judge a workout against `plan(program, state, prefs)` and move the tracks it completed.

    Each track of the workout's session is judged on its own (sections 8.2 and 8.3). A track
    that moves gets the workout's start as `opened_at`, so the same workout again is `stale`
    and returns the state unchanged. `prefs` are the ones the routine was last written with."""
    raise NotImplementedError


def skip(
    program: ProgramDefinition,
    state: ProgramState,
    prefs: UserPrefs,
    track: TrackSlug,
    at: datetime,
) -> Advance:
    """Move one track to its next week without a workout, recorded as `skipped`; `at`
    becomes its `opened_at` (section 8.5)."""
    raise NotImplementedError


def count_anyway(
    program: ProgramDefinition,
    state: ProgramState,
    prefs: UserPrefs,
    track: TrackSlug,
    outcome: Outcome,
    at: datetime,
) -> Advance:
    """Move one track with the outcome the user chose for a workout that was held: `complete`
    or `complete_missed` (section 8.3). No logged set is stored. `at` is that workout's start."""
    raise NotImplementedError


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
    raise NotImplementedError


def change_unit(program: ProgramDefinition, state: ProgramState, prefs: UserPrefs) -> Replan:
    """Convert every training max to the unit of `prefs`, floored to the grid without
    dividing, keeping every position, and plan every routine again (section 3.2)."""
    raise NotImplementedError


def initial_state(
    program: ProgramDefinition, training_maxes: Mapping[TrackSlug, Explained], opened_at: datetime
) -> ProgramState:
    """Every track in cycle 1, stage 1, week 1 with no results, under the program's revision.
    `training_maxes` has one entry per track slug, from `training_max_from_1rm` or
    `direct_training_max`."""
    raise NotImplementedError


def training_max_from_1rm(
    program: ProgramDefinition, prefs: UserPrefs, weight: Weight, reps: int | None = None
) -> Explained:
    """`floor_tm(1RM x prefs.tm_ratio)`. With `reps` the 1RM is estimated as
    `weight x reps x E1RM_PER_REP + weight`, within the limits of the program's `TrainingMaxRule`;
    `None` means `weight` is a tested 1RM (section 3.1)."""
    raise NotImplementedError


def direct_training_max(weight: Weight) -> Explained:
    """A training max as entered, with its line: greater than 0, at most 2 decimal places,
    not rounded (sections 3.1 and 9.2)."""
    raise NotImplementedError


def to_hevy_kg(weight: Weight) -> Weight:
    """The weight sent to Hevy, in kilograms: pounds x `KG_PER_LB`, quantized half up to
    `HEVY_KG_PLACES`; kilograms as they are (section 7.4)."""
    raise NotImplementedError
