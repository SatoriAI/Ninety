from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from server.domain.changes.models import Change
from server.domain.hevy_routines.copying import has_copy
from server.domain.proposals.models import Proposal
from server.domain.settings.switches import read_switches


def ninety_may_accept(session: Session, proposal: Proposal) -> bool:
    """Whether the server may accept it without asking. Read with the account locked, because the
    user can switch it off, or decide, at any moment before.

    The copy of what the user had in Hevy was taken: whatever writes there first takes it, and that
    has to be something the user accepted."""
    switches = read_switches(session, proposal.account_id)
    return (
        proposal.origin == "workout"
        and proposal.status == "pending"
        and switches.automatic
        and not switches.paused
        and has_copy(session, proposal.account_id)
        and not was_turned_down(session, proposal)
    )


def was_turned_down(session: Session, proposal: Proposal) -> bool:
    """Whether a proposal for this workout was rejected before, or what it changed was undone.
    However often it is judged again since, that is not taken back for the user.

    An assistant's proposal counts too: nothing says whether the user or the assistant rejected it,
    and where that is open the server does not accept."""
    rejected = select(Proposal.id).where(
        Proposal.account_id == proposal.account_id,
        Proposal.workout_id == proposal.workout_id,
        Proposal.status == "rejected",
    )
    undone = select(Change.id).where(
        Change.account_id == proposal.account_id,
        Change.workout_id == proposal.workout_id,
        Change.kind == "undo",
    )
    return session.scalar(select(or_(rejected.exists(), undone.exists()))) is True
