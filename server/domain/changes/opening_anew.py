"""When a track is opened anew (sections 8.6 and 8.7 of docs/RULES-531.md)."""

from collections.abc import Collection, Iterable
from dataclasses import replace
from datetime import datetime

from ninety_engine.plans import RoutinePlan
from ninety_engine.state import ProgramState


def tracks_planned(plans: Iterable[RoutinePlan]) -> set[str]:
    return {exercise.track for routine in plans for exercise in routine.exercises}


def open_anew(state: ProgramState, tracks: Collection[str], at: datetime) -> ProgramState:
    """What started before `at` was done on the old numbers. A track that a workout opened later
    than that stays as it is, or that workout could count twice."""
    return replace(
        state,
        tracks=tuple(
            replace(track, opened_at=max(track.opened_at, at)) if track.track in tracks else track
            for track in state.tracks
        ),
    )


def never_earlier(state: ProgramState, current: ProgramState) -> ProgramState:
    """With no track opened earlier than it is in `current`."""
    opened = {track.track: track.opened_at for track in current.tracks}
    return replace(
        state,
        tracks=tuple(
            replace(track, opened_at=max(track.opened_at, opened.get(track.track, track.opened_at)))
            for track in state.tracks
        ),
    )
