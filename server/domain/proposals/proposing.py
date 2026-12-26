from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta

from ninety_engine.codec import to_json
from sqlalchemy import ColumnElement, delete, exists, func, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.locking import AccountGone, lock_account
from server.domain.changes.models import Change
from server.domain.programs.models import Program, ProgramRoutine
from server.domain.programs.previewing import Refused
from server.domain.programs.reading import read_current_program
from server.domain.proposals.calculating import Asked, Missing, calculate
from server.domain.proposals.ending import follow_the_end
from server.domain.proposals.models import Proposal, ProposalOrigin, ProposalTrack

# After it the proposal is stale: nobody accepts numbers they have forgotten.
PROPOSAL_LIFETIME = timedelta(days=30)
# A page of the list, so that what an assistant tried is still there to look at.
MOST_STALE_OF_ASSISTANTS = 20


@dataclass(frozen=True)
class Conflict:
    """A track it touches waits for the user to decide on this other proposal first."""

    proposal_id: int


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
    if holding := [rival.id for rival in rivals if rival.origin != "assistant"]:
        return Conflict(min(holding))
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
        routines_before=written_plans(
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
    if asked_by == "assistant":
        _delete_older_stale_ones(session, account_id)
    return proposal


def _delete_older_stale_ones(session: Session, account_id: int) -> None:
    """Of the account's assistants, which can propose the same again and again. Only those: what the
    user or a workout proposed, and what somebody decided, is the history of the program."""
    older = (
        select(Proposal.id)
        .where(
            Proposal.account_id == account_id,
            Proposal.origin == "assistant",
            Proposal.status == "stale",
        )
        .order_by(Proposal.id.desc())
        .offset(MOST_STALE_OF_ASSISTANTS)
    )
    named = exists().where(Change.proposal_id == Proposal.id)
    session.execute(delete(Proposal).where(Proposal.id.in_(older), ~named))


def mark_stale(session: Session, account_id: int, now: datetime) -> None:
    """End what can no longer be accepted: what has expired, and what was calculated from a
    program that has moved. Everything that reads or decides a proposal calls it first. The
    workouts behind them and those that waited for their tracks are judged again.

    It locks the account first, so that two proposals made at once see each other."""
    lock_account(session, account_id)
    ended = session.scalars(
        update(Proposal)
        .where(
            Proposal.account_id == account_id,
            Proposal.status == "pending",
            _no_longer_holds(now),
        )
        .values(status="stale")
        .returning(Proposal.id)
    ).all()
    if ended:
        follow_the_end(session, account_id, ended, "stale", now)


def mark_all_stale(sessions: sessionmaker[Session], now: datetime) -> None:
    """`mark_stale` for every account that needs it, for the worker: nobody else calls it for a user
    who does not open the app. It commits by itself, account by account."""
    ended = select(Proposal.account_id).where(Proposal.status == "pending", _no_longer_holds(now))
    with sessions.begin() as session:
        accounts = session.scalars(ended.distinct()).all()
    for account_id in accounts:
        with suppress(AccountGone), sessions.begin() as session:
            mark_stale(session, account_id, now)


def _no_longer_holds(now: datetime) -> ColumnElement[bool]:
    version = (
        select(func.coalesce(func.max(Program.version), 0))
        .where(Program.account_id == Proposal.account_id)
        .correlate(Proposal)
        .scalar_subquery()
    )
    return or_(Proposal.expires_at <= now, Proposal.program_version != version)


def written_plans(session: Session, account_id: int, sessions: set[str]) -> dict[str, object]:
    routines = session.scalars(
        select(ProgramRoutine).where(
            ProgramRoutine.account_id == account_id,
            ProgramRoutine.session.in_(sessions),
            ProgramRoutine.written_plan.is_not(None),
        )
    )
    return {routine.session: routine.written_plan for routine in routines}
