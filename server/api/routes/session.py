from datetime import UTC, datetime
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Query, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select

from server.api.deps import (
    AccountRowsDep,
    CurrentSession,
    HevyDep,
    SealerDep,
    SessionDep,
    SessionFactoryDep,
    SettingsDep,
    UserSession,
)
from server.api.errors import error_response
from server.api.rate_limit import RateLimit
from server.api.routes.programs import BoundedRoute
from server.api.schemas import session as schemas
from server.domain.accounts import signing_in
from server.domain.accounts.connections import deletion_time
from server.domain.accounts.models import AccountSession, HevyConnection
from server.domain.accounts.sessions import end_all_sessions, end_session
from server.domain.programs.models import Program

CALLBACK_PATH = "/api/v1/auth/hevy/callback"
RETURN_PATH = "/sign-in/return"

router = APIRouter(tags=["session"], route_class=BoundedRoute)


def described(
    session: SessionDep, current: AccountSession, connection: HevyConnection
) -> schemas.Session:
    deletion_at = deletion_time(connection)
    return schemas.Session(
        expires_at=current.expires_at,
        hevy=(
            schemas.HevyConnection.CONNECTED
            if deletion_at is None
            else schemas.HevyConnection.RECONNECT_REQUIRED
        ),
        deletion_at=deletion_at,
        program=session.scalar(
            select(Program.program).where(Program.account_id == current.account_id)
        ),
    )


@router.post("/api/v1/sign-ins", status_code=201)
def start_sign_in(
    _: RateLimit, asked: schemas.SignInRequest, session: SessionDep, hevy: HevyDep
) -> schemas.SignIn:
    """Start signing in with Hevy and return the address of Hevy's consent page.

    Hevy is the only way in. The `state` in the address is random, names this sign-in and
    works once. The challenge ties the sign-in to the client that started it: the code the
    browser returns with is of no use without the verifier.

    Hevy: no call.
    Errors: 413 `content_too_large`, 422 `invalid_request`, 429 `rate_limited`."""
    started = signing_in.start_sign_in(session, hevy, asked.challenge, datetime.now(UTC))
    return schemas.SignIn(authorize_url=started.consent_url, expires_at=started.expires_at)


@router.get(CALLBACK_PATH, status_code=303, response_class=RedirectResponse)
def complete_hevy_authorization(
    settings: SettingsDep,
    sessions: SessionFactoryDep,
    hevy: HevyDep,
    sealer: SealerDep,
    code: Annotated[str | None, Query(description="Hevy's authorization code.")] = None,
    state: Annotated[str | None, Query(description="Names the sign-in it belongs to.")] = None,
    error: Annotated[str | None, Query(description="`access_denied` when declined.")] = None,
) -> RedirectResponse:
    """Where Hevy sends the browser back. No client calls it; it is in the contract because
    the app depends on what it redirects to.

    The server exchanges Hevy's code and redirects to the `return_to` address of the sign-in
    with `#code=` in the fragment: a single-use code for `create_session`, bound to this
    sign-in, that expires within minutes. When signing in did not work it redirects with
    `#error=` and one `SignInError` slug instead. Every case it handles is a redirect; the
    error body of the `default` response is met only by a request that is not Hevy's, and
    with 429 `rate_limited` when too many arrive at once. A session token is never put in an
    address.

    Hevy's tokens are encrypted from the moment they are stored, here, with the unfinished
    sign-in, and belong to no account yet. `create_session` attaches them to the account.
    An unfinished sign-in and its tokens are deleted when it expires or when its code is
    spent on a failed attempt.

    Hevy: exchanges the authorization code; reads and writes nothing else."""
    outcome = signing_in.complete_authorization(
        sessions, hevy, sealer, datetime.now(UTC), state=state, code=code, error=error
    )
    result = (
        {"error": outcome.value}
        if isinstance(outcome, signing_in.SignInError)
        else {"code": outcome.get_secret_value()}
    )
    # From configuration and not from the request, whose `Host` anybody can choose.
    return RedirectResponse(
        f"{settings.public_url}{RETURN_PATH}#{urlencode(result)}",
        status_code=303,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


@router.post("/api/v1/session", status_code=201, response_model=schemas.NewSession)
def create_session(
    _: RateLimit, asked: schemas.SessionRequest, session: SessionDep, response: Response
) -> schemas.NewSession | JSONResponse:
    """Finish signing in: exchange the code the browser came back with for a session.

    The verifier must match the challenge of the sign-in the code belongs to. This is the
    moment the account is created, or found by its Hevy user ID, and the moment the Hevy
    tokens of the sign-in, encrypted since the callback stored them, are attached to it. A
    failed attempt deletes the sign-in and its tokens. Sessions that already exist stay.

    Hevy: no call.
    Errors: 409 `sign_in_expired` (the code is unknown, spent or expired, or the verifier
    does not match), 413 `content_too_large`, 422 `invalid_request`, 429 `rate_limited`."""
    issued = signing_in.finish_sign_in(session, asked.code, asked.verifier, datetime.now(UTC))
    if issued is None:
        # Returned and not raised: raising would undo the deletion that spends the code.
        return error_response(
            409, "This sign-in can no longer be finished. Start again.", "sign_in_expired"
        )
    response.headers["Cache-Control"] = "no-store"
    return schemas.NewSession(
        token=issued.token.get_secret_value(),
        session=described(
            session, issued.session, session.get_one(HevyConnection, issued.session.account_id)
        ),
    )


@router.get("/api/v1/session")
def read_session(
    current: CurrentSession, rows: AccountRowsDep, session: SessionDep
) -> schemas.Session:
    """Read the current session.

    Hevy: no call.
    Errors: 401 `unauthorized`, 429 `rate_limited`."""
    return described(session, current, rows.one(HevyConnection))


@router.delete("/api/v1/session", status_code=204)
def delete_session(current: CurrentSession, session: SessionDep) -> None:
    """Sign out: end this session. Other sessions, the program and the Hevy connection stay.

    Hevy: no call.
    Errors: 401 `unauthorized`, 429 `rate_limited`."""
    # Open to an assistant too: it gives up only its own token.
    end_session(session, current.id)


@router.delete("/api/v1/sessions", status_code=204)
def delete_all_sessions(current: UserSession, session: SessionDep) -> None:
    """Sign out everywhere: end every session of the account, this one and every token an
    assistant holds included. It is what a user does about a token that may have leaked. The
    program and the Hevy connection stay.

    Hevy: no call.
    Errors: 401 `unauthorized`, 403 `assistant_not_allowed`, 429 `rate_limited`."""
    end_all_sessions(session, current.account_id)
