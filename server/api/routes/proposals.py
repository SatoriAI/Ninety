from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select

from server.api.deps import (
    AccountRowsDep,
    CurrentCaller,
    CurrentSession,
    HevyDoorDep,
    SessionDep,
    SessionFactoryDep,
)
from server.api.errors import CodedError
from server.api.routes.programs import named_routine, named_tracks, refuse
from server.api.routes.settings import forbid_storing
from server.api.schemas import programs as program_schemas
from server.api.schemas import proposals as schemas
from server.domain.accounts.locking import lock_account
from server.domain.changes.accepting import NotAccepted, accept
from server.domain.changes.listing import changes_of
from server.domain.changes.models import Change
from server.domain.programs.catalogue import PROGRAMS
from server.domain.proposals.deciding import NotRejected, reject
from server.domain.proposals.listing import newest_proposals
from server.domain.proposals.models import Proposal
from server.domain.proposals.proposing import mark_stale

# As many digits as always fit the column.
MOST_ID_DIGITS = 18

router = APIRouter(tags=["proposals"], dependencies=[Depends(forbid_storing)])


def read_id(text: str) -> int | None:
    """None for what is no ID of ours."""
    fits = text.isascii() and text.isdigit() and len(text) <= MOST_ID_DIGITS
    return int(text) if fits else None


def described_effect(proposal: Proposal | Change) -> schemas.Effect:
    """From what it holds, so that it reads the same after the program has moved."""
    state: Any = proposal.result["state"]
    program = PROGRAMS[state["program"]]
    before: dict[str, program_schemas.TrackPosition] = {}
    if proposal.state_before is not None:
        program_before = PROGRAMS[proposal.state_before["program"]]
        before = {one.track: one for one in named_tracks(program_before, proposal.state_before)}
    preferences = None
    if proposal.preferences_before not in (None, proposal.preferences_after):
        preferences = schemas.PreferencesChange.model_validate(
            {"before": proposal.preferences_before, "after": proposal.preferences_after}
        )
    routines = []
    for planned in proposal.result["plans"]:
        written = proposal.routines_before.get(planned["session"])
        after = named_routine(program, planned)
        routines.append(
            schemas.RoutineChange(
                session=after.session,
                name=after.name,
                before=written and named_routine(program, written),
                after=after,
            )
        )
    return schemas.Effect(
        verdicts=[schemas.Verdict.model_validate(each) for each in proposal.result["verdicts"]],
        tracks=[
            schemas.TrackChange(track=after.track, before=before.get(after.track), after=after)
            for after in named_tracks(program, state)
            if after != before.get(after.track)
        ],
        preferences=preferences,
        routines=routines,
    )


def not_written(code: str) -> CodedError:
    """Why an operation that writes to Hevy did nothing, for the reasons that both of them have."""
    status, sentence = {
        "mcp_writes_off": (403, "Writes by an assistant are switched off in the settings."),
        "hevy_not_connected": (403, "Hevy no longer lets Ninety in. Sign in again."),
        "hevy_unavailable": (503, "Hevy cannot be reached. Nothing was changed. Try again later."),
    }[code]
    return CodedError(status, sentence, code)


def described(proposal: Proposal, change_id: int | None = None) -> schemas.Proposal:
    return schemas.Proposal(
        id=str(proposal.id),
        status=schemas.ProposalStatus(proposal.status),
        kind=schemas.ProposalKind(proposal.kind),
        origin=schemas.ProposalOrigin(proposal.origin),
        created_at=proposal.created_at,
        decided_at=proposal.decided_at,
        workout_id=None if proposal.workout_id is None else str(proposal.workout_id),
        change_id=None if change_id is None else str(change_id),
        effect=described_effect(proposal),
    )


def current_proposal(
    proposal_id: str, current: CurrentSession, rows: AccountRowsDep, session: SessionDep
) -> Proposal:
    mark_stale(session, current.account_id, datetime.now(UTC))
    # What is no ID of ours is `None` here and equals no row.
    return rows.one(Proposal, Proposal.id == read_id(proposal_id))


CurrentProposal = Annotated[Proposal, Depends(current_proposal)]


@router.get("/api/v1/proposals")
def list_proposals(
    current: CurrentSession,
    session: SessionDep,
    status: Annotated[
        schemas.ProposalStatus | None, Query(description="Only proposals in this status.")
    ] = None,
    cursor: Annotated[
        str | None,
        Query(description="`next_cursor` of the page before; absent for the first page."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100, description="The most items to return.")] = 20,
) -> schemas.ProposalPage:
    """List proposals, newest first.

    Hevy: no call.
    Errors: 401 `unauthorized`, 422 `invalid_request`."""
    before = None if cursor is None else read_id(cursor)
    if cursor is not None and before is None:
        refuse("query", {"cursor": ["is not the `next_cursor` of a page"]})
    mark_stale(session, current.account_id, datetime.now(UTC))
    found = newest_proposals(
        session, current.account_id, limit + 1, None if status is None else status.value, before
    )
    page = found[:limit]
    became = changes_of(session, [proposal.id for proposal in page])
    return schemas.ProposalPage(
        items=[described(proposal, became.get(proposal.id)) for proposal in page],
        next_cursor=str(page[-1].id) if len(found) > limit else None,
    )


@router.get("/api/v1/proposals/{proposal_id}")
def read_proposal(proposal: CurrentProposal, session: SessionDep) -> schemas.Proposal:
    """Read one proposal.

    Hevy: no call.
    Errors: 401 `unauthorized`, 404 `not_found`."""
    return described(proposal, changes_of(session, [proposal.id]).get(proposal.id))


@router.post("/api/v1/proposals/{proposal_id}/accept")
def accept_proposal(
    proposal_id: str, caller: CurrentCaller, sessions: SessionFactoryDep, hevy: HevyDoorDep
) -> schemas.Proposal:
    """Accept a pending proposal: write its routines to Hevy, move the program and record
    the change. This and `undo_last_change` are the only operations that write to Hevy, and
    this one can only name a proposal that already exists.

    The answer is the proposal, `applied`, with the ID of its change; the change holds the
    state of each routine. When the change stands, what a refused write does and what
    sending this again does are the one rule written at `RoutineWrite`. For a new program
    at the limit of a free account that rule gives: the proposal is `applied`, the program
    exists, `read_program` shows the routines that were created as `written` and the others
    as `failed` with `hevy_routine_limit`, also when the very first one was refused, and
    accepting again after a routine is removed in Hevy creates only the missing ones. An
    applied proposal cannot be rejected.

    Accepting makes `stale` every other pending proposal that touches the same tracks.
    Pending proposals for other tracks are recalculated in the same transaction and stay
    pending: the same ID, the same origin, a new effect.

    An assistant may accept any proposal that exists, whatever its origin, when `mcp_writes`
    is on, and none when it is off.

    Hevy: writes routines, only ones Ninety created. Creates the folder and the routines
    when the program is new, and again when one it owns is gone.
    Errors: 401 `unauthorized`, 403 `mcp_writes_off`, 403 `hevy_not_connected`,
    404 `not_found`, 409 `proposal_stale`, 409 `proposal_rejected`, 503 `hevy_unavailable`."""
    number = read_id(proposal_id)
    if number is None:
        raise HTTPException(404)
    gate = hevy.gate(sessions, caller.account_id)
    match accept(gate, number, caller.kind, lambda: datetime.now(UTC)):
        case NotAccepted.NOT_FOUND:
            raise HTTPException(404)
        case NotAccepted.REJECTED:
            raise CodedError(409, "This proposal was rejected.", "proposal_rejected")
        case NotAccepted.STALE:
            raise CodedError(
                409,
                "The program has moved since this was calculated. Ask for it again.",
                "proposal_stale",
            )
        case NotAccepted() as refused:
            raise not_written(refused.value)
    with sessions.begin() as session:
        lock_account(session, caller.account_id)  # It can have been removed by now.
        accepted = session.scalars(
            select(Proposal).where(Proposal.id == number, Proposal.account_id == caller.account_id)
        ).one()
        return described(accepted, changes_of(session, [number])[number])


@router.post("/api/v1/proposals/{proposal_id}/reject")
def reject_proposal(
    proposal: CurrentProposal, current: CurrentSession, session: SessionDep
) -> schemas.Proposal:
    """Reject a pending proposal. The program stays where it is, and the workout behind it
    is not judged again unless the user asks. Rejecting a proposal that is already rejected
    or stale changes nothing and answers with it.

    An assistant may reject a proposal of origin `assistant` and no other, whether
    `mcp_writes` is on or off. A workout's proposal and the user's are rejected by the user.

    Hevy: no call.
    Errors: 401 `unauthorized`, 403 `assistant_not_allowed`, 404 `not_found`,
    409 `proposal_applied`."""
    match reject(session, proposal, current.kind, datetime.now(UTC)):
        case NotRejected.NOT_THE_ASSISTANTS:
            raise CodedError(
                403, "Only the user can reject this proposal.", "assistant_not_allowed"
            )
        case NotRejected.APPLIED:
            raise CodedError(
                409, "This proposal was already applied. Undo its change.", "proposal_applied"
            )
    return described(proposal)
