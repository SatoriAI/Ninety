"""What a proposal would do, calculated by the engine from the program as it stands."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from enum import Enum
from functools import partial

from ninety_engine.codec import JsonValue, to_json
from ninety_engine.core import (
    change_unit,
    count_anyway,
    plan,
    set_training_max,
    skip,
    training_max_from_1rm,
)
from ninety_engine.plans import Advance, Replan, RoutinePlan
from ninety_engine.prefs import UserPrefs, default_prefs
from ninety_engine.program import TrackSlug
from ninety_engine.state import Outcome, ProgramState
from ninety_engine.validating import validate_prefs
from ninety_engine.weights import Weight

from server.domain.programs.previewing import (
    UNPLANNABLE,
    Entered,
    OneRepMax,
    Refused,
    preview_program,
)
from server.domain.programs.reading import CurrentProgram
from server.domain.proposals.models import ProposalKind


@dataclass(frozen=True)
class NewProgram:
    """`None` takes the sample training maxes, which makes a demo program."""

    slug: str
    prefs: UserPrefs
    training_maxes: Mapping[str, Entered] | None


@dataclass(frozen=True)
class NewPreferences:
    prefs: UserPrefs


@dataclass(frozen=True)
class NewTrainingMax:
    track: TrackSlug
    entered: Entered


@dataclass(frozen=True)
class Skip:
    track: TrackSlug


@dataclass(frozen=True)
class JudgedWorkout:
    """A workout that moves a track. `result` is what the engine made of it and of the program as it
    stands, by whoever holds the lock of the account since."""

    workout_id: int
    result: Advance


@dataclass(frozen=True)
class CountAnyway:
    """A held workout that is counted by hand, with the outcome that was chosen and no set. `state`
    is the program as it stands, with the track opened when that is for this workout."""

    workout_id: int
    track: TrackSlug
    outcome: Outcome
    started_at: datetime
    state: ProgramState


type Asked = NewProgram | NewPreferences | NewTrainingMax | Skip | JudgedWorkout | CountAnyway


class Missing(Enum):
    PROGRAM = "program"
    TRACK = "track"


@dataclass(frozen=True)
class Calculated:
    kind: ProposalKind
    asked: JsonValue
    tracks: frozenset[str]
    result: Advance
    prefs: UserPrefs
    demo: bool
    workout_id: int | None = None


def calculate(
    current: CurrentProgram | None, asked: Asked, now: datetime
) -> Calculated | Refused | Missing:
    if isinstance(asked, NewProgram):
        return _new_program(current, asked, now)
    if current is None:
        return Missing.PROGRAM
    if isinstance(asked, NewPreferences):
        return _new_preferences(current, asked.prefs)
    if isinstance(asked, JudgedWorkout):
        moved = [verdict.track for verdict in asked.result.verdicts if verdict.outcome is not None]
        # Its sets are stored nowhere. Only its ID says what to read again.
        named: JsonValue = {"workout_id": str(asked.workout_id)}
        calculated = _calculated(current, "workout", named, moved, asked.result)
        return replace(calculated, workout_id=asked.workout_id)
    if isinstance(asked, CountAnyway):
        return _counted(current, asked)
    if asked.track not in _tracks(current.state):
        return Missing.TRACK
    if isinstance(asked, NewTrainingMax):
        return _new_training_max(current, asked)
    try:
        result = skip(current.definition, current.state, current.prefs, asked.track, now)
    except ValueError as error:
        return Refused({"track": [str(error)]})
    return _calculated(current, "skip", {"track": asked.track}, {asked.track}, result)


def _counted(current: CurrentProgram, asked: CountAnyway) -> Calculated | Refused:
    definition, prefs = current.definition, current.prefs
    try:
        result = count_anyway(
            definition, asked.state, prefs, asked.track, asked.outcome, asked.started_at
        )
    except ValueError as error:
        return Refused({"track": [str(error)]})
    written: JsonValue = {"track": asked.track, "outcome": asked.outcome.value}
    calculated = _calculated(current, "count_anyway", written, {asked.track}, result)
    return replace(calculated, workout_id=asked.workout_id)


def _new_program(
    current: CurrentProgram | None, asked: NewProgram, now: datetime
) -> Calculated | Refused:
    planned = preview_program(asked.slug, asked.prefs, asked.training_maxes, 1, now)
    if isinstance(planned, Refused):
        return planned
    entered: JsonValue = None
    if asked.training_maxes is not None:
        entered = {track: _as_asked(value) for track, value in asked.training_maxes.items()}
    # The tracks of the program it replaces too, whose proposals it ends.
    tracks = _tracks(planned.state) | (_tracks(current.state) if current else frozenset())
    return Calculated(
        kind="program",
        asked={
            "program": asked.slug,
            "preferences": to_json(asked.prefs),
            "training_maxes": entered,
        },
        tracks=tracks,
        result=Advance(planned.state, changed_routines(current, planned.routines), ()),
        prefs=asked.prefs,
        demo=asked.training_maxes is None,
    )


def _new_preferences(current: CurrentProgram, prefs: UserPrefs) -> Calculated | Refused:
    fields: dict[str, list[str]] = {}
    for problem in validate_prefs(current.definition, prefs):
        fields.setdefault(problem.where, []).append(problem.message)
    if fields:
        return Refused(fields)
    try:
        result = _replanned(current, prefs)
    except ValueError as error:
        return Refused(_blamed_preferences(current, prefs, str(error)))
    tracks = _tracks(current.state)
    return _calculated(current, "preferences", to_json(prefs), tracks, result, prefs)


def _replanned(current: CurrentProgram, prefs: UserPrefs) -> Replan:
    definition, state = current.definition, current.state
    if prefs.unit is not current.prefs.unit:
        return change_unit(definition, state, prefs)
    return Replan(state, plan(definition, state, prefs))


def _blamed_preferences(
    current: CurrentProgram, prefs: UserPrefs, sentence: str
) -> dict[str, list[str]]:
    """The engine refuses a plan as a whole and names no field. A field is to blame when it is
    refused on its own too, with what the user has now for the rest. The engine's `sentence` is
    kept only by a field that gives the same one alone."""
    gym = default_prefs(current.definition, prefs.unit)
    usual = current.prefs
    if prefs.unit is not usual.unit:
        usual = replace(usual, bar=gym.bar, plates=gym.plates)
    # Only a change of unit is refused as such, and the unit is the bar's.
    if _refusal(partial(_replanned, current, usual)):
        return {"bar": [sentence]}
    asked = {
        name: getattr(prefs, name)
        for name in ("bar", "plates", "supplemental", "warmup", "rounding")
        if getattr(prefs, name) != getattr(usual, name)
    }
    fields = {
        name: [sentence if refusal == sentence else UNPLANNABLE]
        for name, value in asked.items()
        if (refusal := _refusal(partial(_replanned, current, replace(usual, **{name: value}))))
    }
    # Only together are they refused.
    return fields or {name: [sentence] for name in asked}


def _new_training_max(current: CurrentProgram, asked: NewTrainingMax) -> Calculated | Refused:
    entered = asked.entered
    try:
        result = _with_training_max(current, asked.track, entered)
    except ValueError as error:
        blamed = "weight"
        if isinstance(entered, OneRepMax) and entered.reps is not None:
            # The reps are to blame when the same weight is fine as a tested one-rep max.
            tested = OneRepMax(entered.weight)
            if _refusal(partial(_with_training_max, current, asked.track, tested)) is None:
                blamed = "reps"
        return Refused({blamed: [str(error)]})
    written = {"track": asked.track, "training_max": _as_asked(entered)}
    return _calculated(current, "training_max", written, {asked.track}, result)


def _with_training_max(current: CurrentProgram, track: TrackSlug, entered: Entered) -> Replan:
    definition, prefs = current.definition, current.prefs
    training_max = (
        training_max_from_1rm(definition, prefs, entered.weight, entered.reps)
        if isinstance(entered, OneRepMax)
        else entered
    )
    return set_training_max(definition, current.state, prefs, track, training_max)


def _calculated(
    current: CurrentProgram,
    kind: ProposalKind,
    asked: JsonValue,
    tracks: Iterable[str],
    result: Advance | Replan,
    prefs: UserPrefs | None = None,
) -> Calculated:
    verdicts = result.verdicts if isinstance(result, Advance) else ()
    return Calculated(
        kind=kind,
        asked=asked,
        tracks=frozenset(tracks),
        result=Advance(result.state, changed_routines(current, result.plans), verdicts),
        prefs=prefs or current.prefs,
        demo=current.demo,
    )


def changed_routines(
    current: CurrentProgram | None, planned: Iterable[RoutinePlan]
) -> tuple[RoutinePlan, ...]:
    """Without the routines that stay as they are, which nothing has to write."""
    before = plan(current.definition, current.state, current.prefs) if current else ()
    return tuple(routine for routine in planned if routine not in before)


def _tracks(state: ProgramState) -> frozenset[str]:
    return frozenset(track.track for track in state.tracks)


def _refusal(attempt: Callable[[], object]) -> str | None:
    try:
        attempt()
    except ValueError as error:
        return str(error)
    return None


def _as_asked(entered: Entered) -> JsonValue:
    if isinstance(entered, Weight):
        return {"method": "direct", "weight": _written(entered)}
    if entered.reps is None:
        return {"method": "tested_1rm", "weight": _written(entered.weight)}
    return {"method": "estimated_1rm", "weight": _written(entered.weight), "reps": entered.reps}


def _written(weight: Weight) -> JsonValue:
    return {"amount": weight.digits, "unit": weight.unit.value}
