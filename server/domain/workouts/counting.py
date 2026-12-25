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
from server.domain.workouts.judging import NEVER_UNDONE, undone_changes
from server.domain.workouts.models import Workout
from server.domain.workouts.viewing import counts_for, proposals_of, read_standing, tracks_of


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
    if holder := standing.held_tracks.get(track):
        return Conflict(holder)
    if workout.status == "proposed":
        # Its own proposal can hold another track than the one asked for.
        return Conflict(proposals_of(session, [workout.id])[workout.id])
    undone = undone_changes(session, account_id, [workout.id]).get(workout.id, NEVER_UNDONE)
    if not counts_for(workout, track, standing.program, undone):
        return NotCounted.CLOSED
    # For the type checker: one that counts has a start.
    assert workout.started_at is not None
    state = undone.opened_in(standing.program.state, {track})
    asked = CountAnyway(workout.id, track, outcome, workout.started_at, state)
    answer = propose(session, account_id, asked_by, asked, now)
    # An assistant's proposal holds nothing, so the workout stays countable by the user. Its reason
    # stays either way, for when this proposal decides nothing.
    if isinstance(answer, Proposal) and asked_by == "user":
        workout.status = "proposed"
    return answer
