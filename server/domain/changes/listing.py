from collections.abc import Collection
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.changes.models import Change, ChangeRoutine


@dataclass(frozen=True)
class LoggedChange:
    change: Change
    # In the order of the plans.
    routines: tuple[ChangeRoutine, ...]
    undone_by: int | None
    can_undo: bool


def newest_changes(
    session: Session, account_id: int, limit: int, before: int | None = None
) -> list[LoggedChange]:
    asked = select(Change).where(Change.account_id == account_id)
    if before is not None:
        asked = asked.where(Change.id < before)
    found = session.scalars(asked.order_by(Change.id.desc()).limit(limit)).all()
    return logged(session, account_id, found)


def logged(session: Session, account_id: int, changes: Collection[Change]) -> list[LoggedChange]:
    ids = [change.id for change in changes]
    routines: dict[int, dict[str, ChangeRoutine]] = {change_id: {} for change_id in ids}
    for entry in session.scalars(select(ChangeRoutine).where(ChangeRoutine.change_id.in_(ids))):
        routines[entry.change_id][entry.session] = entry
    undos = {
        undo.undoes: undo.id
        for undo in session.scalars(select(Change).where(Change.undoes.in_(ids)))
    }
    undoable = undoable_change(session, account_id)
    return [
        LoggedChange(
            change=change,
            routines=tuple(routines[change.id][plan["session"]] for plan in change.result["plans"]),
            undone_by=undos.get(change.id),
            can_undo=change.id == undoable,
        )
        for change in changes
    ]


def undoable_change(session: Session, account_id: int) -> int | None:
    """The newest change that is no undo and was not undone, unless it is the one that first created
    the routines, which Hevy has no way to delete."""
    undone = select(Change.undoes).where(
        Change.account_id == account_id, Change.undoes.is_not(None)
    )
    newest = session.scalar(
        select(Change)
        .where(Change.account_id == account_id, Change.kind != "undo", Change.id.not_in(undone))
        .order_by(Change.id.desc())
        .limit(1)
    )
    return None if newest is None or newest.state_before is None else newest.id


def changes_of(session: Session, proposal_ids: Collection[int]) -> dict[int, int]:
    """By proposal, the change it became."""
    found = session.scalars(select(Change).where(Change.proposal_id.in_(proposal_ids)))
    return {change.proposal_id: change.id for change in found if change.proposal_id is not None}
