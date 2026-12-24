"""What an ended proposal leaves behind, whichever way it ended."""

from collections.abc import Collection
from datetime import datetime
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.programs.catalogue import PROGRAMS
from server.domain.proposals.models import Proposal, ProposalTrack
from server.domain.workouts.following import follow_decision, let_go, outdate_waiting, queue_waiting


def follow_the_end(
    session: Session,
    account_id: int,
    ended: Collection[int],
    how: Literal["applied", "rejected", "stale"],
    now: datetime,
) -> None:
    """The workout a proposal names, and those that waited for its tracks, in the transaction that
    ended it. Only for proposals that this transaction ended, so each is followed once."""
    named = session.execute(
        select(Proposal.workout_id, Proposal.origin).where(
            Proposal.id.in_(ended), Proposal.workout_id.is_not(None)
        )
    )
    for workout_id, origin in named.all():
        assert workout_id is not None  # For the type checker: the query leaves those out.
        if how == "stale":
            let_go(session, workout_id, now)
        # An assistant's proposal to count a workout leaves it as it is until it is applied.
        elif how == "applied" or origin != "assistant":
            follow_decision(session, workout_id, how)
    waited_for = _sessions_of(session, ended)
    if waited_for and how == "applied":
        outdate_waiting(session, account_id, waited_for)
    elif waited_for:
        queue_waiting(session, account_id, waited_for, now)


def _sessions_of(session: Session, ended: Collection[int]) -> set[str]:
    """The sessions that train a track of these proposals, in the program they were calculated from.
    None for a first program, which no workout can have waited for."""
    touched = session.execute(
        select(ProposalTrack.track, Proposal.state_before["program"].as_string())
        .join(Proposal, Proposal.id == ProposalTrack.proposal_id)
        .where(Proposal.id.in_(ended), Proposal.state_before.is_not(None))
    )
    return {
        one.slug
        for track, program in touched
        for one in PROGRAMS[program].sessions
        if track in one.tracks
    }
