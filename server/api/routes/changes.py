from typing import Annotated

from fastapi import APIRouter, Depends, Query

from server.api.deps import AccountRowsDep, CurrentSession, SessionDep
from server.api.routes.programs import refuse
from server.api.routes.proposals import described_effect, read_id
from server.api.routes.settings import forbid_storing
from server.api.schemas import changes as schemas
from server.api.schemas.program import HevyWrite, RoutineFailure
from server.domain.changes.listing import LoggedChange, logged, newest_changes
from server.domain.changes.models import Change, ChangeRoutine

router = APIRouter(tags=["changes"], dependencies=[Depends(forbid_storing)])


def described_write(entry: ChangeRoutine) -> schemas.RoutineWrite:
    written = entry.hevy == "written"
    return schemas.RoutineWrite(
        session=entry.session,
        hevy=HevyWrite(entry.hevy),
        failure=None if entry.failure is None else RoutineFailure(entry.failure),
        written_at=entry.written_at,
        created=entry.created,
        # Known from the moment Hevy was read, and said once it is written.
        differed=entry.differed if written else None,
    )


def described(entry: LoggedChange) -> schemas.Change:
    change = entry.change
    return schemas.Change(
        id=str(change.id),
        kind=schemas.ChangeKind(change.kind),
        applied_by=schemas.Actor(change.applied_by),
        created_at=change.created_at,
        proposal_id=as_id(change.proposal_id),
        workout_id=as_id(change.workout_id),
        effect=described_effect(change),
        routines=[described_write(routine) for routine in entry.routines],
        undoes=as_id(change.undoes),
        undone_by=as_id(entry.undone_by),
        can_undo=entry.can_undo,
    )


def as_id(number: int | None) -> str | None:
    return None if number is None else str(number)


@router.get("/api/v1/changes")
def list_changes(
    current: CurrentSession,
    session: SessionDep,
    cursor: Annotated[
        str | None,
        Query(description="`next_cursor` of the page before; absent for the first page."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100, description="The most items to return.")] = 20,
) -> schemas.ChangePage:
    """List the change log, newest first: every change with the program and the routines
    before and after, and the calculation.

    Hevy: no call.
    Errors: 401 `unauthorized`, 422 `invalid_request`."""
    before = None if cursor is None else read_id(cursor)
    if cursor is not None and before is None:
        refuse("query", {"cursor": ["is not the `next_cursor` of a page"]})
    found = newest_changes(session, current.account_id, limit + 1, before)
    page = found[:limit]
    return schemas.ChangePage(
        items=[described(entry) for entry in page],
        next_cursor=str(page[-1].change.id) if len(found) > limit else None,
    )


@router.get("/api/v1/changes/{change_id}")
def read_change(
    change_id: str, current: CurrentSession, rows: AccountRowsDep, session: SessionDep
) -> schemas.Change:
    """Read one change.

    Hevy: no call.
    Errors: 401 `unauthorized`, 404 `not_found`."""
    change = rows.one(Change, Change.id == read_id(change_id))
    [entry] = logged(session, current.account_id, [change])
    return described(entry)
