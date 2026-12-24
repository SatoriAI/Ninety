"""Keeping what waits for a decision in step with a program that moved under it."""

from collections.abc import Collection
from dataclasses import replace

from ninety_engine.codec import from_json, to_json
from ninety_engine.core import plan
from ninety_engine.plans import Advance
from ninety_engine.prefs import UserPrefs
from ninety_engine.state import ProgramState
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.programs.catalogue import PROGRAMS
from server.domain.programs.reading import CurrentProgram
from server.domain.proposals.calculating import changed_routines
from server.domain.proposals.models import Proposal, ProposalTrack
from server.domain.proposals.proposing import written_plans


def follow(
    session: Session,
    account_id: int,
    current: CurrentProgram,
    *,
    from_version: int,
    reopened: Collection[str] = (),
    counted: int | None = None,
) -> None:
    """Calculate the pending proposals again for the program as it is now, in the transaction that
    moved it from `from_version`. What does not follow becomes stale by its version.

    None of them touches a track that was changed, because a track has one pending proposal at most
    and it was the one accepted. `reopened` are the tracks whose routine was written, which moves
    nothing but their `opened_at`: a workout done before is stale then (section 8.6), and anything
    else goes on. `counted` is the workout that was, and one moves at most one lift (8.2)."""
    pending = session.scalars(
        select(Proposal).where(
            Proposal.account_id == account_id,
            Proposal.status == "pending",
            Proposal.program_version == from_version,
        )
    ).all()
    for proposal in pending:
        own = tracks_of(session, proposal)
        of_a_workout = proposal.workout_id is not None
        if not (of_a_workout and (own & set(reopened) or proposal.workout_id == counted)):
            _calculate_again(session, proposal, own, current)


def _calculate_again(
    session: Session, proposal: Proposal, own: set[str], current: CurrentProgram
) -> None:
    """Its own tracks are as it left them, because nothing else could change them. Only they come
    from its result."""
    result = from_json(Advance, proposal.result)
    if {track.track for track in result.state.tracks} <= own:
        after = result.state
    else:
        taken = {track.track: track for track in result.state.tracks if track.track in own}
        tracks = tuple(taken.get(track.track, track) for track in current.state.tracks)
        after = replace(current.state, tracks=tracks)
    after = _not_reopened_earlier(after, current.state)
    prefs = (
        from_json(UserPrefs, proposal.preferences_after)
        if proposal.kind in ("preferences", "program")
        else current.prefs
    )
    plans = changed_routines(current, plan(PROGRAMS[after.program], after, prefs))
    proposal.program_version = current.version
    proposal.state_before = to_json(current.state)
    proposal.preferences_before = to_json(current.prefs)
    proposal.routines_before = written_plans(
        session, proposal.account_id, {routine.session for routine in plans}
    )
    proposal.result = to_json(Advance(after, plans, result.verdicts))
    proposal.preferences_after = to_json(prefs)
    session.flush()


def _not_reopened_earlier(after: ProgramState, current: ProgramState) -> ProgramState:
    opened = {track.track: track.opened_at for track in current.tracks}
    return replace(
        after,
        tracks=tuple(
            replace(track, opened_at=max(track.opened_at, opened.get(track.track, track.opened_at)))
            for track in after.tracks
        ),
    )


def tracks_of(session: Session, proposal: Proposal) -> set[str]:
    asked = select(ProposalTrack.track).where(ProposalTrack.proposal_id == proposal.id)
    return set(session.scalars(asked))
