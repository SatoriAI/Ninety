from datetime import datetime
from enum import Enum
from typing import Literal

from sqlalchemy import update
from sqlalchemy.orm import Session

from server.domain.accounts.models import SessionKind
from server.domain.proposals.ending import follow_the_end
from server.domain.proposals.models import Proposal
from server.domain.proposals.proposing import mark_stale


class NotRejected(Enum):
    NOT_THE_ASSISTANTS = "not_the_assistants"
    APPLIED = "applied"


def decide(
    session: Session, proposal: Proposal, decision: Literal["applied", "rejected"], now: datetime
) -> bool:
    """The one way a proposal is applied or rejected. False when it is not pending any more, and
    then `proposal` says what became of it.

    The account stays locked until the transaction ends, and what is still pending under that lock
    was calculated from the program as it stands. Whoever applies a proposal therefore writes the
    program in this same transaction. The workouts behind it and those that waited for its tracks
    have followed when this returns."""
    mark_stale(session, proposal.account_id, now)
    decided = session.scalar(
        update(Proposal)
        .where(Proposal.id == proposal.id, Proposal.status == "pending")
        .values(status=decision, decided_at=now)
        .returning(Proposal.id)
    )
    # It was read before the lock, so another decision can have been made since.
    session.refresh(proposal)
    if decided is not None:
        follow_the_end(session, proposal.account_id, [decided], decision, now)
    return decided is not None


def reject(
    session: Session, proposal: Proposal, asked_by: SessionKind, now: datetime
) -> NotRejected | None:
    """`None` when the proposal is out of the way, also when it already was."""
    if asked_by == "assistant" and proposal.origin != "assistant":
        return NotRejected.NOT_THE_ASSISTANTS
    if not decide(session, proposal, "rejected", now) and proposal.status == "applied":
        return NotRejected.APPLIED
    return None
