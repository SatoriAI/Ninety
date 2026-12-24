"""Counting a held workout by hand (section 8.3 of the rules)."""

from datetime import datetime
from enum import Enum

from ninety_engine.program import TrackSlug
from ninety_engine.state import Outcome
from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.accounts.models import SessionKind
from server.domain.programs.previewing import Refused
from server.domain.proposals.calculating import CountAnyway, Missing
from server.domain.proposals.models import Proposal
from server.domain.proposals.proposing import Conflict, mark_stale, propose
from server.domain.workouts.models import Workout
from server.domain.workouts.viewing import counts_for, read_standing, tracks_of


class NotCounted(Enum):
    NOT_FOUND = "not_found"
    CLOSED = "closed"


def propose_count(
    session: Session,
    account_id: int,
    asked_by: SessionKind,
    workout_id: int | None,
    track: TrackSlug,
    outcome: Outcome,
    now: datetime,
) -> Proposal | Refused | Missing | Conflict | NotCounted:
    mark_stale(session, account_id, now)
    standing = read_standing(session, account_id)
    if standing.program is None:
        return Missing.PROGRAM
    # Held, because the clean-up deletes records without the lock of the account.
    workout = session.scalar(
        select(Workout)
        .where(Workout.account_id == account_id, Workout.id == workout_id)
        .with_for_update()
    )
    if workout is None:
        return NotCounted.NOT_FOUND
    if track not in tracks_of(workout, standing.program):
        return Refused({"track": ["is not a track this workout can be counted for"]})
    # Its own proposal can hold another track than the one asked for.
    if track in standing.held_tracks or workout.status == "proposed":
        return Conflict.PENDING
    if not counts_for(workout, track, standing.program):
        return NotCounted.CLOSED
    # For the type checker: one that counts has a start.
    assert workout.started_at is not None
    asked = CountAnyway(workout.id, track, outcome, workout.started_at)
    answer = propose(session, account_id, asked_by, asked, now)
    # An assistant's proposal holds nothing, so the workout stays countable by the user. Its reason
    # stays either way, for when this proposal decides nothing.
    if isinstance(answer, Proposal) and asked_by == "user":
        workout.status = "proposed"
    return answer
