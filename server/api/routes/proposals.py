from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from server.api.deps import AccountRowsDep, CurrentSession, SessionDep
from server.api.errors import CodedError
from server.api.routes.programs import named_routine, named_tracks, refuse
from server.api.routes.settings import forbid_storing
from server.api.schemas import programs as program_schemas
from server.api.schemas import proposals as schemas
from server.domain.programs.catalogue import PROGRAMS
from server.domain.proposals.listing import newest_proposals
from server.domain.proposals.models import Proposal
from server.domain.proposals.proposing import mark_stale
from server.domain.proposals.rejecting import NotRejected, reject

# As many digits as always fit the column.
MOST_ID_DIGITS = 18

router = APIRouter(tags=["proposals"], dependencies=[Depends(forbid_storing)])


def read_id(text: str) -> int | None:
    """None for what is no ID of ours."""
    fits = text.isascii() and text.isdigit() and len(text) <= MOST_ID_DIGITS
    return int(text) if fits else None


def described_effect(proposal: Proposal) -> schemas.Effect:
    """From what the proposal holds, so that it reads the same after the program has moved."""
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


def described(proposal: Proposal) -> schemas.Proposal:
    return schemas.Proposal(
        id=str(proposal.id),
        status=schemas.ProposalStatus(proposal.status),
        kind=schemas.ProposalKind(proposal.kind),
        origin=schemas.ProposalOrigin(proposal.origin),
        created_at=proposal.created_at,
        decided_at=proposal.decided_at,
        workout_id=None if proposal.workout_id is None else str(proposal.workout_id),
        # Nothing can be applied yet.
        change_id=None,
        effect=described_effect(proposal),
    )


def current_proposal(
    proposal_id: str, current: CurrentSession, rows: AccountRowsDep, session: SessionDep
) -> Proposal:
    number = read_id(proposal_id)
    if number is None:
        raise HTTPException(404)
    mark_stale(session, current.account_id, datetime.now(UTC))
    return rows.one(Proposal, Proposal.id == number)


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
    return schemas.ProposalPage(
        items=[described(proposal) for proposal in page],
        next_cursor=str(page[-1].id) if len(found) > limit else None,
    )


@router.get("/api/v1/proposals/{proposal_id}")
def read_proposal(proposal: CurrentProposal) -> schemas.Proposal:
    """Read one proposal.

    Hevy: no call.
    Errors: 401 `unauthorized`, 404 `not_found`."""
    return described(proposal)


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
