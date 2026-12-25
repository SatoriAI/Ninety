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
        select(Proposal.workout_id, Proposal.origin, Proposal.kind).where(
            Proposal.id.in_(ended), Proposal.workout_id.is_not(None)
        )
    )
    for workout_id, origin, kind in named.all():
        assert workout_id is not None  # For the type checker: the query leaves those out.
        if how == "stale":
            let_go(session, workout_id, now, by_hand=kind == "count_anyway")
        # An assistant's proposal to count a workout leaves it as it is until it is applied.
        elif how == "applied" or origin != "assistant":
            follow_decision(session, workout_id, how)
    held = _tracks_of(session, ended)
    if not held:
        return
    if how == "applied":
        # First, because what is left of the held tracks was not opened anew.
        outdate_waiting(session, account_id, _sessions_of(held & _planned_anew(session, ended)))
    queue_waiting(session, account_id, _sessions_of(held), now)


# A track, and the program it is a track of.
type Held = tuple[str, str]


def _tracks_of(session: Session, ended: Collection[int]) -> set[Held]:
    """Of the program they were calculated from. None for a first program, which no workout can have
    waited for."""
    touched = session.execute(
        select(Proposal.state_before["program"].as_string(), ProposalTrack.track)
        .join(ProposalTrack, Proposal.id == ProposalTrack.proposal_id)
        .where(Proposal.id.in_(ended), Proposal.state_before.is_not(None))
    )
    return {(program, track) for program, track in touched}


def _planned_anew(session: Session, applied: Collection[int]) -> set[Held]:
    """The tracks an applied change opens anew: those whose routine it plans, and no other."""
    changes = session.execute(
        select(Proposal.state_before["program"].as_string(), Proposal.result["plans"]).where(
            Proposal.id.in_(applied)
        )
    )
    return {
        (program, exercise["track"])
        for program, plans in changes
        for routine in plans
        for exercise in routine["exercises"]
    }


def _sessions_of(held: Collection[Held]) -> set[str]:
    return {
        one.slug
        for program, track in held
        for one in PROGRAMS[program].sessions
        if track in one.tracks
    }
