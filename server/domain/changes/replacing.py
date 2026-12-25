"""Which routines of Hevy a proposal or a change writes over."""

from collections.abc import Collection, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.changes.models import Change, ChangeRoutine
from server.domain.hevy_routines.models import HevyRoutine
from server.domain.proposals.models import Proposal


def in_hevy(session: Session, account_id: int) -> set[str]:
    """The sessions whose routine Ninety owns in Hevy, as far as it knows."""
    owned = select(HevyRoutine.session).where(
        HevyRoutine.account_id == account_id, HevyRoutine.hevy_id.is_not(None)
    )
    return set(session.scalars(owned))


def replaced_by(change: Change, routines: Iterable[ChangeRoutine]) -> set[str]:
    """What the change found, once it has read Hevy for the routine. Before that, what Ninety had
    written until then."""
    return {
        entry.session
        for entry in routines
        if (
            entry.session in change.routines_before
            if entry.read_at is None
            else entry.held_before is not None
        )
    }


def replaced_by_accepting(
    session: Session, account_id: int, proposals: Collection[Proposal]
) -> dict[int, set[str]]:
    """By proposal. One that waits writes over what is there now, and one that was applied over what
    its change did. The others will write nothing, and keep what was known of them."""
    there = in_hevy(session, account_id)
    applied: dict[int, tuple[Change, list[ChangeRoutine]]] = {}
    rows = session.execute(
        select(Change, ChangeRoutine)
        .join(ChangeRoutine, ChangeRoutine.change_id == Change.id)
        .where(Change.proposal_id.in_([proposal.id for proposal in proposals]))
    )
    for change, entry in rows:
        assert change.proposal_id is not None  # For the type checker: the query leaves those out.
        applied.setdefault(change.proposal_id, (change, []))[1].append(entry)
    return {
        proposal.id: there
        if proposal.status == "pending"
        else replaced_by(*applied[proposal.id])
        if proposal.id in applied
        else set(proposal.routines_before)
        for proposal in proposals
    }
