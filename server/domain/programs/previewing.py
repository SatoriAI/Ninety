"""A planned week from what somebody typed. Every number is the engine's; nothing is stored."""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime

from ninety_engine.core import direct_training_max, initial_state, plan, training_max_from_1rm
from ninety_engine.plans import RoutinePlan
from ninety_engine.prefs import UserPrefs, default_prefs
from ninety_engine.program import ProgramDefinition, TrackSlug
from ninety_engine.state import Outcome, ProgramState, WeekResult
from ninety_engine.validating import validate_prefs
from ninety_engine.weights import Explained, Weight

from server.domain.programs.catalogue import PROGRAMS, first_weeks, sample_training_maxes


@dataclass(frozen=True)
class OneRepMax:
    """A tested one-rep max or, with `reps`, a set to estimate one from."""

    weight: Weight
    reps: int | None = None


# For a field found by a retry, whose own sentence would be about values nobody sent.
UNPLANNABLE = "cannot be planned with"

# A bare weight is a training max as entered.
type Entered = Weight | OneRepMax


@dataclass(frozen=True)
class Preview:
    program: ProgramDefinition
    prefs: UserPrefs
    state: ProgramState
    routines: tuple[RoutinePlan, ...]


@dataclass(frozen=True)
class Refused:
    """The path of each wrong field in the request, with what is wrong about it."""

    fields: dict[str, list[str]]


def preview_program(
    slug: str,
    prefs: UserPrefs,
    entered: Mapping[str, Entered] | None,
    week: int,
    now: datetime,
) -> Preview | Refused:
    """Every track in `week` of its first cycle. `None` takes the sample training maxes."""
    program = PROGRAMS.get(slug)
    if program is None:
        return Refused({"program": ["is not a program Ninety offers"]})
    fields: dict[str, list[str]] = {}
    for problem in validate_prefs(program, prefs):
        fields.setdefault(f"preferences.{problem.where}", []).append(problem.message)
    if week > len(first_weeks(program)):
        fields["week"] = [f"is one of the {len(first_weeks(program))} weeks of this program"]
    tracks = [track.slug for track in program.tracks]
    # Before anything is calculated, so a long list of made-up tracks costs nothing.
    if entered is not None and entered.keys() != set(tracks):
        fields["training_maxes"] = [f"needs one entry for each of {', '.join(tracks)}"]
    if fields:
        return Refused(fields)

    training_maxes: dict[TrackSlug, Explained] = {}
    asked = sample_training_maxes(program, prefs.unit) if entered is None else entered
    for track in tracks:
        try:
            training_maxes[track] = _training_max(program, prefs, asked[track])
        except ValueError as error:
            fields[f"training_maxes.{track}"] = [str(error)]
    if fields:
        return Refused(fields)
    try:
        return _planned(program, prefs, training_maxes, week, now)
    except ValueError as error:
        blamed = _blamed(program, prefs, training_maxes, week, now, str(error))
        # Nothing on its own when only the combination is refused.
        return Refused(blamed or {"training_maxes": [str(error)]})


def _training_max(program: ProgramDefinition, prefs: UserPrefs, entered: Entered) -> Explained:
    if isinstance(entered, OneRepMax):
        return training_max_from_1rm(program, prefs, entered.weight, entered.reps)
    if entered.unit is not prefs.unit:
        raise ValueError(f"The training max is in {entered.unit.value}, the bar is in another unit")
    return direct_training_max(entered)


def _planned(
    program: ProgramDefinition,
    prefs: UserPrefs,
    training_maxes: Mapping[TrackSlug, Explained],
    week: int,
    now: datetime,
) -> Preview:
    started = initial_state(program, training_maxes, now)
    # A state in a later week holds a result for each judged week before it. A completed week
    # changes nothing before the cycle ends, so the training max stays the one entered.
    results = tuple(
        WeekResult(number, Outcome.COMPLETE)
        for number, left in enumerate(first_weeks(program)[: week - 1], start=1)
        if left.judged
    )
    tracks = tuple(replace(track, week=week, results=results) for track in started.tracks)
    state = replace(started, tracks=tracks)
    return Preview(program, prefs, state, plan(program, state, prefs))


def _blamed(
    program: ProgramDefinition,
    prefs: UserPrefs,
    training_maxes: Mapping[TrackSlug, Explained],
    week: int,
    now: datetime,
    sentence: str,
) -> dict[str, list[str]]:
    """The engine refuses a plan as a whole and names no field. A field is to blame when it is
    refused on its own too, with sample training maxes and a gym's equipment for the rest. The
    engine's `sentence` is kept only by a field that gives the same one alone: any other would
    be about the samples."""
    defaults = default_prefs(program, prefs.unit)
    usual = replace(prefs, bar=defaults.bar, plates=defaults.plates)
    samples = {
        track: direct_training_max(weight)
        for track, weight in sample_training_maxes(program, prefs.unit).items()
    }
    alone = {
        f"training_maxes.{track}": (usual, samples | {track: training_max})
        for track, training_max in training_maxes.items()
    }
    alone["preferences.bar"] = (replace(usual, bar=prefs.bar), samples)
    alone["preferences.plates"] = (replace(usual, plates=prefs.plates), samples)
    fields: dict[str, list[str]] = {}
    for field, (with_prefs, with_maxes) in alone.items():
        try:
            _planned(program, with_prefs, with_maxes, week, now)
        except ValueError as error:
            fields[field] = [sentence if str(error) == sentence else UNPLANNABLE]
    return fields
