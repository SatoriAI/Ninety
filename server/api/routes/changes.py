from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from server.api.deps import (
    AccountRowsDep,
    CurrentCaller,
    CurrentSession,
    HevyDoorDep,
    SessionDep,
    SessionFactoryDep,
)
from server.api.errors import CodedError
from server.api.routes.programs import refuse
from server.api.routes.proposals import described_effect, not_written, read_id
from server.api.routes.settings import forbid_storing
from server.api.schemas import changes as schemas
from server.api.schemas.program import HevyWrite, RoutineFailure
from server.domain.accounts.locking import lock_account
from server.domain.changes.listing import LoggedChange, logged, newest_changes
from server.domain.changes.models import Change, ChangeRoutine
from server.domain.changes.replacing import replaced_by
from server.domain.changes.undoing import NotUndone, undo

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
        effect=described_effect(change, replaced_by(change, entry.routines)),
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
    """List the change log, newest first by Ninety's own ID, which is the order they were made
    in: every change with the program and the routines before and after, and the
    calculation.

    Hevy: no call.
    Errors: 401 `unauthorized`, 422 `invalid_request`, 429 `rate_limited`."""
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
    Errors: 401 `unauthorized`, 404 `not_found`, 429 `rate_limited`."""
    change = rows.one(Change, Change.id == read_id(change_id))
    [entry] = logged(session, current.account_id, [change])
    return described(entry)


@router.post("/api/v1/changes/{change_id}/undo", status_code=201)
def undo_last_change(
    change_id: str, caller: CurrentCaller, sessions: SessionFactoryDep, hevy: HevyDoorDep
) -> schemas.Change:
    """Undo the last change: put the routines and the program back as its record holds them,
    and return the undo, which is a change itself. The caller names the change it believes
    is the last, so that an undo never lands on a change the user has not seen. The workout
    behind an undone change is not judged again unless the user asks.

    Undoing makes `stale` every pending proposal that touches the same tracks. Pending
    proposals for other tracks are recalculated in the same transaction and stay pending:
    the same ID, the same origin, a new effect.

    When the undo stands, what a refused write does and what sending this again does are
    the one rule written at `RoutineWrite`. Sending this again for a change that is already
    undone answers with the undo that was made and tries the routines that undo still owes,
    whatever has been accepted since for other routines.

    An assistant may undo the last change when `mcp_writes` is on, and not when it is off, nor
    before the user's own first write to Hevy: the undo would be that write.

    A 503 has changed neither the program nor a routine. It can have judged workouts that
    waited, and they keep their verdicts.

    Hevy: writes routines, only ones Ninety created.
    Errors: 401 `unauthorized`, 403 `mcp_writes_off`, 403 `assistant_not_allowed` (an
    assistant, before the user's first write to Hevy), 403 `hevy_not_connected`, 404 `not_found`,
    409 `change_not_undoable` (the change was never undone and `can_undo` is false), 429
    `rate_limited`, 503 `hevy_unavailable` (also when Hevy refuses or answers in a form Ninety
    cannot read, and while a workout that waits is not judged)."""
    number = read_id(change_id)
    if number is None:
        raise HTTPException(404)
    gate = hevy.gate(sessions, caller.account_id)
    match undo(gate, number, caller.kind, lambda: datetime.now(UTC)):
        case NotUndone.NOT_FOUND:
            raise HTTPException(404)
        case NotUndone.NOT_UNDOABLE:
            raise CodedError(
                409,
                "Only the newest change can be undone, and never the first one.",
                "change_not_undoable",
            )
        case NotUndone() as refused:
            raise not_written(refused.value)
        case undo_id:
            with sessions.begin() as session:
                lock_account(session, caller.account_id)  # It can have been removed by now.
                made = session.get_one(Change, undo_id)
                [entry] = logged(session, caller.account_id, [made])
                return described(entry)
