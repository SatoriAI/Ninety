"""What a client is told about a workout, and what it may ask for next."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ninety_engine.program import TrackSlug
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from server.domain.programs.reading import CurrentProgram, read_current_program
from server.domain.proposals.listing import holders
from server.domain.proposals.models import Proposal
from server.domain.settings.switches import read_switches
from server.domain.workouts.judging import NEVER_UNDONE, UndoneChanges, undone_changes
from server.domain.workouts.models import Workout, WorkoutSource, WorkoutStatus

# Where the engine moved nothing and the user may know better (section 8.3 of the rules).
COUNTABLE = ("partial", "off_plan", "not_ninety")


@dataclass(frozen=True)
class Standing:
    """What the answers depend on besides the workout itself."""

    program: CurrentProgram | None
    # By track, the proposal that holds it.
    held_tracks: Mapping[str, int]
    paused: bool


@dataclass(frozen=True)
class WorkoutView:
    id: int
    source: WorkoutSource
    started_at: datetime | None
    status: WorkoutStatus
    held: str | None
    verdicts: Any
    proposal_id: int | None
    can_count: bool
    can_recalculate: bool


def read_standing(session: Session, account_id: int) -> Standing:
    """Call `mark_stale` first: what has ended holds nothing."""
    return Standing(
        program=read_current_program(session, account_id),
        held_tracks=holders(session, account_id),
        paused=read_switches(session, account_id).paused,
    )


def view(session: Session, account_id: int, rows: Sequence[Workout]) -> list[WorkoutView]:
    standing = read_standing(session, account_id)
    proposed = proposals_of(session, [row.id for row in rows])
    undone = undone_changes(session, account_id, [row.id for row in rows])
    return [
        WorkoutView(
            id=row.id,
            source=row.source,
            started_at=row.started_at,
            status=row.status,
            held=row.held,
            verdicts=row.verdicts,
            proposal_id=proposed.get(row.id),
            can_count=any(
                track not in standing.held_tracks
                and counts_for(row, track, standing.program, undone.get(row.id, NEVER_UNDONE))
                for track in tracks_of(row, standing.program)
            ),
            can_recalculate=can_recalculate(row, standing),
        )
        for row in rows
    ]


def newest_workouts(
    session: Session,
    account_id: int,
    limit: int,
    status: WorkoutStatus | None = None,
    before: int | None = None,
) -> list[Workout]:
    """By when Ninety was told of them, because not every one has a start."""
    asked = select(Workout).where(Workout.account_id == account_id)
    if status is not None:
        asked = asked.where(Workout.status == status)
    if before is not None:
        asked = asked.where(Workout.id < before)
    return list(session.scalars(asked.order_by(Workout.id.desc()).limit(limit)))


def tracks_of(workout: Workout, program: CurrentProgram | None) -> list[TrackSlug]:
    """The tracks it can be counted for: those of the routine it was started from, and any track
    when it was started from none of Ninety's."""
    if program is None:
        return []
    return [
        track
        for one in program.definition.sessions
        if workout.session in (None, one.slug)
        for track in one.tracks
    ]


def counts_for(
    workout: Workout, track: TrackSlug, program: CurrentProgram | None, undone: UndoneChanges
) -> bool:
    """Whether it can be counted by hand for one of `tracks_of`, once nothing holds the track. One
    that was, and is `undone`, has shown that it can be. The last condition is the engine's (section
    8.7 of the rules)."""
    held = workout.status == "held" and workout.held in COUNTABLE
    return (
        program is not None
        and (held or (workout.status == "undone" and undone.by_hand))
        and workout.started_at is not None
        and workout.started_at > undone.opened_at(program.state.track(track))
    )


def can_recalculate(workout: Workout, standing: Standing) -> bool:
    """Not while something else decides about it: the queue, or the proposal it led to or waits for.
    Nor when judging it is impossible: a simulated one is nowhere to be read again, and without a
    program, or while the account is paused, no workout is judged."""
    return (
        standing.program is not None
        and not standing.paused
        and workout.source == "hevy"
        and workout.status in ("held", "rejected", "undone", "failed")
        and workout.held != "awaiting_decision"
    )


def proposals_of(session: Session, workout_ids: Sequence[int]) -> Mapping[int, int]:
    """By workout, the pending or applied proposal for it. An assistant's is not named. The newest
    when there are two, as after an undo."""
    found = session.execute(
        select(Proposal.workout_id, func.max(Proposal.id))
        .where(
            Proposal.workout_id.in_(workout_ids),
            Proposal.origin != "assistant",
            Proposal.status.in_(("pending", "applied")),
        )
        .group_by(Proposal.workout_id)
    )
    return {workout: proposal for workout, proposal in found if workout is not None}
