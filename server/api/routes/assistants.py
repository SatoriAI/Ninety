from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from server.api.deps import AccountRowsDep, SessionDep, SettingsDep, UserSession
from server.api.routes.programs import BoundedRoute, refuse
from server.api.routes.proposals import read_id
from server.api.routes.settings import forbid_storing
from server.api.schemas import assistants as schemas
from server.domain.accounts import assistant_requests as requests
from server.domain.accounts.assistant_addresses import host_of, is_loopback
from server.domain.accounts.assistant_grants import end_grant, newest_grants
from server.domain.accounts.models import AssistantGrant

router = APIRouter(
    tags=["assistants"], route_class=BoundedRoute, dependencies=[Depends(forbid_storing)]
)


def scopes_of(stored: list[str]) -> list[schemas.AssistantScope]:
    return [schemas.AssistantScope(scope) for scope in stored]


@router.post("/api/v1/assistant-requests/lookup")
def look_up_assistant_request(
    _: UserSession, asked: schemas.AssistantRequestHandle, session: SessionDep
) -> schemas.AssistantRequest:
    """Read what an assistant asks for, for the consent screen. The browser arrives at the
    app's `/connect` with the handle of a stored authorization request in the fragment; the
    handle travels in bodies and never in a path. Reading it changes nothing and can be
    repeated until the request is decided or expires.

    A request has no owner until it is approved: the handle is the secret, and any signed-in
    user who holds it can read and decide the request. Once it is decided or expired it is
    gone for everybody.

    Open to a user's session only: a session of kind `assistant` is refused with 403, and a
    token bound to the MCP endpoint is not accepted at the REST API at all and answers 401.

    Hevy: no call.
    Errors: 401 `unauthorized`, 403 `assistant_not_allowed`, 404 `not_found` (the request is
    unknown, expired or already decided), 413 `content_too_large`, 422 `invalid_request`,
    429 `rate_limited`."""
    found = requests.look_up_request(session, asked.request, datetime.now(UTC))
    if found is None:
        raise HTTPException(404)
    redirect_host = host_of(found.redirect_uri)
    return schemas.AssistantRequest(
        client_name=found.client_name,
        client_host=host_of(found.client_id),
        redirect_host=redirect_host,
        redirect_uri=found.redirect_uri,
        loopback=is_loopback(redirect_host),
        scopes=scopes_of(found.scopes),
        expires_at=found.expires_at,
    )


@router.post("/api/v1/assistant-requests/decision")
def decide_assistant_request(
    current: UserSession,
    asked: schemas.AssistantDecision,
    session: SessionDep,
    settings: SettingsDep,
) -> schemas.AssistantRedirect:
    """Approve or deny what an assistant asks for. It works once: the handle is spent either
    way, and sending it again answers 404. No code exists before an approval. Approving
    makes a code that works for one attempt within 60 seconds and only with the assistant's
    own verifier; the assistant is connected, and listed by `list_assistants`, once it has
    exchanged that code. Denying deletes the request.

    The answer is the address to send the browser to. The server builds it from the
    redirect address the request was stored with; the client adds nothing to it.

    Open to a user's session only, so that an assistant never widens its own access: a
    session of kind `assistant` is refused with 403, and a token bound to the MCP endpoint
    is not accepted at the REST API at all and answers 401.

    Hevy: no call.
    Errors: 401 `unauthorized`, 403 `assistant_not_allowed`, 404 `not_found` (the request is
    unknown, expired or already decided), 413 `content_too_large`, 422 `invalid_request`,
    429 `rate_limited`."""
    decided = requests.decide_request(
        session, current, asked.request, asked.approve, datetime.now(UTC)
    )
    if decided is None:
        raise HTTPException(404)
    # The issuer is from configuration and not from the request, whose `Host` anybody can choose.
    return schemas.AssistantRedirect(
        redirect_to=requests.redirect_address(decided, settings.public_url)
    )


@router.get("/api/v1/assistants")
def list_assistants(
    current: UserSession,
    session: SessionDep,
    cursor: Annotated[
        str | None,
        Query(description="`next_cursor` of the page before; absent for the first page."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100, description="The most items to return.")] = 20,
) -> schemas.AssistantPage:
    """List the assistants the user connected and whose access has not ended.

    Open to a user's session only, so that an assistant does not see the others: a session
    of kind `assistant` is refused with 403, and a token bound to the MCP endpoint is not
    accepted at the REST API at all and answers 401.

    Hevy: no call.
    Errors: 401 `unauthorized`, 403 `assistant_not_allowed`, 422 `invalid_request`, 429
    `rate_limited`."""
    before = None if cursor is None else read_id(cursor)
    if cursor is not None and before is None:
        refuse("query", {"cursor": ["is not the `next_cursor` of a page"]})
    found = newest_grants(session, current.account_id, limit + 1, before, datetime.now(UTC))
    page = found[:limit]
    return schemas.AssistantPage(
        items=[
            schemas.Assistant(
                id=str(grant.id),
                client_name=grant.client_name,
                client_host=host_of(grant.client_id),
                scopes=scopes_of(grant.scopes),
                created_at=grant.created_at,
                expires_at=grant.expires_at,
            )
            for grant in page
        ],
        next_cursor=str(page[-1].id) if len(found) > limit else None,
    )


@router.delete("/api/v1/assistants/{assistant_id}", status_code=204)
def delete_assistant(
    assistant_id: str, _: UserSession, rows: AccountRowsDep, session: SessionDep
) -> None:
    """End one assistant's access: its token stops working at once. Other assistants, the
    user's own sessions and the program stay. `delete_all_sessions` ends every assistant
    at once.

    Open to a user's session only: a session of kind `assistant` is refused with 403, and a
    token bound to the MCP endpoint is not accepted at the REST API at all and answers 401.

    Hevy: no call.
    Errors: 401 `unauthorized`, 403 `assistant_not_allowed`, 404 `not_found`, 429
    `rate_limited`."""
    end_grant(session, rows.one(AssistantGrant, AssistantGrant.id == read_id(assistant_id)))
