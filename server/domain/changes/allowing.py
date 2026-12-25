from sqlalchemy.orm import Session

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
    )
