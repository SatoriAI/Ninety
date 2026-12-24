from datetime import datetime, timedelta
from enum import Enum

from ninety_engine.codec import to_json
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from server.domain.accounts.locking import lock_account
from server.domain.programs.models import Program, ProgramRoutine
from server.domain.programs.previewing import Refused
from server.domain.programs.reading import read_current_program
from server.domain.proposals.calculating import Asked, Missing, calculate
from server.domain.proposals.models import Proposal, ProposalOrigin, ProposalTrack
from server.domain.workouts.following import let_go

# After it the proposal is stale: nobody accepts numbers they have forgotten.
PROPOSAL_LIFETIME = timedelta(days=30)


class Conflict(Enum):
    # A track it touches waits for the user to decide on another proposal.
    PENDING = "pending"


def propose(
    session: Session, account_id: int, asked_by: ProposalOrigin, asked: Asked, now: datetime
) -> Proposal | Refused | Missing | Conflict:
    """Calculate and store a change of the program. Nothing else moves."""
    mark_stale(session, account_id, now)
    current = read_current_program(session, account_id)
    calculated = calculate(current, asked, now)
    if isinstance(calculated, (Refused, Missing)):
        return calculated
    rivals = session.scalars(
        select(Proposal).where(
            Proposal.id.in_(
                select(ProposalTrack.proposal_id).where(
                    ProposalTrack.account_id == account_id,
                    ProposalTrack.status == "pending",
                    ProposalTrack.track.in_(calculated.tracks),
                )
            )
        )
    ).all()
    # An assistant's holds nothing and gives way, to the assistant's own next one as well.
    if any(rival.origin != "assistant" for rival in rivals):
        return Conflict.PENDING
    for rival in rivals:
        rival.status = "stale"
    proposal = Proposal(
        account_id=account_id,
        kind=calculated.kind,
        origin=asked_by,
        status="pending",
        created_at=now,
        expires_at=now + PROPOSAL_LIFETIME,
        workout_id=calculated.workout_id,
        program_version=current.version if current else 0,
        asked=calculated.asked,
        state_before=current and to_json(current.state),
        preferences_before=current and to_json(current.prefs),
        routines_before=_written_plans(
            session, account_id, {routine.session for routine in calculated.result.plans}
        ),
        result=to_json(calculated.result),
        preferences_after=to_json(calculated.prefs),
        demo_after=calculated.demo,
    )
    # The rivals leave their tracks before this one takes them.
    session.flush()
    session.add(proposal)
    session.flush()
    session.add_all(
        ProposalTrack(
            proposal_id=proposal.id, track=track, account_id=account_id, status=proposal.status
        )
        for track in calculated.tracks
    )
    session.flush()
    return proposal


def mark_stale(session: Session, account_id: int, now: datetime) -> None:
    """End what can no longer be accepted: what has expired, and what was calculated from a
    program that has moved. Everything that reads or decides a proposal calls it first. The
    workouts behind them are let go of.

    It locks the account first, so that two proposals made at once see each other."""
    lock_account(session, account_id)
    version = (
        select(func.coalesce(func.max(Program.version), 0))
        .where(Program.account_id == account_id)
        .scalar_subquery()
    )
    ended = session.scalars(
        update(Proposal)
        .where(
            Proposal.account_id == account_id,
            Proposal.status == "pending",
            or_(Proposal.expires_at <= now, Proposal.program_version != version),
        )
        .values(status="stale")
        .returning(Proposal.workout_id)
    )
    if workouts := [workout_id for workout_id in ended if workout_id is not None]:
        let_go(session, workouts, now)


def _written_plans(session: Session, account_id: int, sessions: set[str]) -> dict[str, object]:
    routines = session.scalars(
        select(ProgramRoutine).where(
            ProgramRoutine.account_id == account_id,
            ProgramRoutine.session.in_(sessions),
            ProgramRoutine.written_plan.is_not(None),
        )
    )
    return {routine.session: routine.written_plan for routine in routines}
