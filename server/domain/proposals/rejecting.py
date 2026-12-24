from datetime import datetime
from enum import Enum

from sqlalchemy.orm import Session

from server.domain.accounts.models import SessionKind
from server.domain.proposals.models import Proposal
from server.domain.proposals.proposing import mark_stale


class NotRejected(Enum):
    NOT_THE_ASSISTANTS = "not_the_assistants"
    APPLIED = "applied"


def reject(
    session: Session, proposal: Proposal, asked_by: SessionKind, now: datetime
) -> NotRejected | None:
    """`None` when the proposal is out of the way, also when it already was."""
    mark_stale(session, proposal.account_id, now)
    session.refresh(proposal)
    if asked_by == "assistant" and proposal.origin != "assistant":
        return NotRejected.NOT_THE_ASSISTANTS
    if proposal.status == "applied":
        return NotRejected.APPLIED
    if proposal.status == "pending":
        proposal.status = "rejected"
        proposal.decided_at = now
        session.flush()
    return None
