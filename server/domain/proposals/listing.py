from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.proposals.models import Proposal, ProposalStatus, ProposalTrack


def newest_proposals(
    session: Session,
    account_id: int,
    limit: int,
    status: ProposalStatus | None = None,
    before: int | None = None,
) -> list[Proposal]:
    asked = select(Proposal).where(Proposal.account_id == account_id)
    if status is not None:
        asked = asked.where(Proposal.status == status)
    if before is not None:
        asked = asked.where(Proposal.id < before)
    return list(session.scalars(asked.order_by(Proposal.id.desc()).limit(limit)))


def holders(session: Session, account_id: int) -> dict[str, int]:
    """By track, the proposal that holds it. An assistant's holds nothing."""
    held = session.execute(
        select(ProposalTrack.track, ProposalTrack.proposal_id)
        .join(Proposal, Proposal.id == ProposalTrack.proposal_id)
        .where(
            ProposalTrack.account_id == account_id,
            ProposalTrack.status == "pending",
            Proposal.origin != "assistant",
        )
    )
    return {row.track: row.proposal_id for row in held}
