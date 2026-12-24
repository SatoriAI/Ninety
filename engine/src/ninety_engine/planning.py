"""Turning a definition, a state and preferences into routines (sections 2, 4 and 5)."""

from collections.abc import Iterable

from ninety_engine.explaining import explained_load, note, refuse_unprintable
from ninety_engine.plans import ExercisePlan, RoutinePlan, SetPlan, SetRole
from ninety_engine.prefs import UserPrefs
from ninety_engine.program import Prescription, ProgramDefinition, Track, Week
from ninety_engine.state import ProgramState, TrackState
from ninety_engine.validating import Problem, validate_prefs, validate_program, validate_state


def refuse(problems: Iterable[Problem]) -> None:
    """Raises `ValueError` naming every problem, when there is one."""
    lines = [f"{problem.where}: {problem.message}" for problem in problems]
    if lines:
        raise ValueError("; ".join(lines))


def plan_routines(
    program: ProgramDefinition, state: ProgramState, prefs: UserPrefs
) -> tuple[RoutinePlan, ...]:
    # In this order, because the last two trust a valid program.
    refuse(validate_program(program))
    refuse(validate_prefs(program, prefs))
    refuse(validate_state(program, state))
    unit = state.tracks[0].training_max.weight.unit
    if unit is not prefs.unit:
        raise ValueError(
            f"The training maxes are in {unit.value}, the user's unit is {prefs.unit.value}"
        )
    tracks = {track.slug: track for track in program.tracks}
    return tuple(
        RoutinePlan(
            session.slug,
            tuple(_exercise(tracks[slug], state.track(slug), prefs) for slug in session.tracks),
        )
        for session in program.sessions
    )


def _exercise(definition: Track, track: TrackState, prefs: UserPrefs) -> ExercisePlan:
    # Outside week 1 the line is in no note, but the app shows it.
    refuse_unprintable(track.track, track.training_max.explanation)
    week = definition.stages[track.stage - 1].weeks[track.week - 1]
    loaded = {
        role: [
            (sets, explained_load(track.training_max.weight, sets.percent, prefs))
            for sets in prescribed
        ]
        for role, prescribed in _prescribed(week, prefs).items()
    }
    return ExercisePlan(
        track=track.track,
        lift=definition.lift,
        cycle=track.cycle,
        stage=track.stage,
        week=track.week,
        training_max=track.training_max,
        sets=tuple(
            SetPlan(role, load, sets.percent, sets.reps, sets.amrap)
            for role, block in loaded.items()
            for sets, load in block
            for _ in range(sets.times)
        ),
        note=tuple(note(track, loaded[SetRole.MAIN], loaded[SetRole.SUPPLEMENTAL])),
    )


def _prescribed(week: Week, prefs: UserPrefs) -> dict[SetRole, tuple[Prescription, ...]]:
    """What a session holds, in the order it is trained."""
    variants = {supplemental.variant: supplemental.sets for supplemental in week.supplemental}
    return {
        SetRole.WARMUP: week.warmup if prefs.warmup else (),
        SetRole.MAIN: week.main,
        SetRole.SUPPLEMENTAL: variants.get(prefs.supplemental, ()),
    }
