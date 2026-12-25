from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from server.domain.changes.models import Change
from server.domain.hevy_routines.copying import has_copy
from server.domain.proposals.models import Proposal
from server.domain.settings.switches import read_switches


def the_user_wrote_first(session: Session, account_id: int) -> bool:
    """Whether a change that the user accepted has reached Hevy. The copy of what the user had is
    taken right before Ninety's first write, so while there is none, whatever writes next would be
    that first write, and nothing takes it back.

    The one place that says so, for everybody who is not the user: automatic mode, and what an
    assistant accepts or undoes. Not the same as `Proposal.first_change`: a first change can end
    before it has reached Hevy."""
    return has_copy(session, account_id)


def ninety_may_accept(session: Session, proposal: Proposal) -> bool:
    """Whether the server may accept it without asking. Read with the account locked, because the
    user can switch it off, or decide, at any moment before."""
    switches = read_switches(session, proposal.account_id)
    return (
        proposal.origin == "workout"
        and proposal.status == "pending"
        and switches.automatic
        and not switches.paused
        and the_user_wrote_first(session, proposal.account_id)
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
