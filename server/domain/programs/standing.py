from dataclasses import dataclass

from ninety_engine.program import ProgramDefinition, SessionSlug
from ninety_engine.state import ProgramState


@dataclass(frozen=True)
class Standing:
    """One position for the whole program, for display only (section 8.1 of the rules)."""

    cycle: int
    week: int
    tracks_ahead: int
    tracks: int
    next_session: SessionSlug


def standing(definition: ProgramDefinition, state: ProgramState) -> Standing:
    positions = [
        ((track.cycle, track.week), session.slug)
        for session in definition.sessions
        for track in map(state.track, session.tracks)
    ]
    # The first of equals, and the sessions are in day order.
    behind, session = min(positions, key=lambda position: position[0])
    return Standing(
        cycle=behind[0],
        week=behind[1],
        tracks_ahead=sum(position > behind for position, _ in positions),
        tracks=len(positions),
        next_session=session,
    )
