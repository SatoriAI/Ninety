"""Moving tracks by a workout, a skip or a week counted by hand (section 8)."""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import datetime

from ninety_engine.judging import is_stale, judge, refuse_moment, refuse_workout
from ninety_engine.planning import plan_routines
from ninety_engine.plans import Advance, Verdict
from ninety_engine.prefs import UserPrefs
from ninety_engine.program import ProgramDefinition, TrackSlug
from ninety_engine.progressing import leave_week
from ninety_engine.state import Outcome, ProgramState, TrackState, WeekResult, WorkoutResult


def advance_by_workout(
    program: ProgramDefinition, state: ProgramState, prefs: UserPrefs, workout: WorkoutResult
) -> Advance:
    routines = plan_routines(program, state, prefs)
    refuse_workout(workout)
    definitions = {track.slug: track for track in program.tracks}
    verdicts: list[Verdict] = []
    moved: dict[TrackSlug, TrackState] = {}
    for routine in routines:
        if routine.session != workout.session:
            continue
        for planned in routine.exercises:
            slug = planned.track
            definition, track = definitions[slug], state.track(slug)
            result = judge(definition, track, planned, workout, program.completion)
            if isinstance(result, Verdict):
                verdicts.append(result)
                continue
            verdicts.append(Verdict(slug, result.outcome, None, None))
            moved[slug] = leave_week(
                program, definition, track, result, workout.started_at, prefs.tm_ratio
            )
    return _advanced(program, state, prefs, moved, verdicts)


def advance_by_hand(
    program: ProgramDefinition,
    state: ProgramState,
    prefs: UserPrefs,
    slug: TrackSlug,
    outcome: Outcome,
    at: datetime,
) -> Advance:
    """Leaves the week of one track with an outcome and no logged sets."""
    # For its refusals: the state has to be one that can be planned.
    plan_routines(program, state, prefs)
    refuse_moment(at, "at")
    track = state.track(slug)
    # `at` is the start of a workout, except for a skip, which is the user's own act.
    if outcome is not Outcome.SKIPPED and is_stale(at, track):
        raise ValueError(
            f"A workout from {at.isoformat()} is stale and cannot be counted: "
            f"{slug} is open since {track.opened_at.isoformat()}"
        )
    definition = next(one for one in program.tracks if one.slug == slug)
    judged = definition.stages[track.stage - 1].weeks[track.week - 1].judged
    if outcome is Outcome.COMPLETE_MISSED and not judged:
        # Reps cannot be missed in a deload (section 8.3).
        outcome = Outcome.COMPLETE
    result = WeekResult(track.week, outcome)
    moved = {slug: leave_week(program, definition, track, result, at, prefs.tm_ratio)}
    return _advanced(program, state, prefs, moved, [Verdict(slug, outcome, None, None)])


def _advanced(
    program: ProgramDefinition,
    state: ProgramState,
    prefs: UserPrefs,
    moved: Mapping[TrackSlug, TrackState],
    verdicts: Sequence[Verdict],
) -> Advance:
    if not moved:
        return Advance(state, (), tuple(verdicts))
    tracks = tuple(moved.get(track.track, track) for track in state.tracks)
    after = replace(state, tracks=tracks)
    routines = tuple(
        routine
        for routine in plan_routines(program, after, prefs)
        if any(exercise.track in moved for exercise in routine.exercises)
    )
    return Advance(after, routines, tuple(verdicts))
