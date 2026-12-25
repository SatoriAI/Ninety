from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session, sessionmaker

from server.api.admission import current_admission
from server.api.errors import CodedError
from server.config.settings import Settings
from server.domain.accounts.models import AccountSession, OwnedByAccount, SessionKind
from server.domain.accounts.sealing import TokenSealer
from server.domain.accounts.sessions import find_session
from server.domain.hevy_routines.opening import HevyDoor
from server.hevy.oauth import HevyOAuth


# `async`, so that they take no worker thread.
async def read_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


async def read_hevy(request: Request) -> HevyOAuth:
    hevy: HevyOAuth = request.app.state.hevy
    return hevy


async def read_sealer(request: Request) -> TokenSealer:
    sealer: TokenSealer = request.app.state.sealer
    return sealer


async def read_hevy_door(request: Request) -> HevyDoor:
    door: HevyDoor = request.app.state.hevy_door
    return door


def read_session_factory(request: Request) -> sessionmaker[Session]:
    sessions: sessionmaker[Session] = request.app.state.sessions
    return sessions


async def admit_transaction(request: Request) -> AsyncIterator[None]:
    admission = current_admission()
    # A delivery never queues behind people, nor they behind deliveries.
    webhook = request.url.path.startswith("/webhooks/")
    lane = admission.webhooks if webhook else admission.transactions
    async with admission.admit(lane, request):
        yield


async def admit_hevy_call(request: Request) -> AsyncIterator[None]:
    admission = current_admission()
    async with admission.admit(admission.hevy_calls, request):
        yield


async def lend_session_factory(
    request: Request, _: Annotated[None, Depends(admit_hevy_call, scope="function")]
) -> sessionmaker[Session]:
    return read_session_factory(request)


SettingsDep = Annotated[Settings, Depends(read_settings)]
HevyDep = Annotated[HevyOAuth, Depends(read_hevy)]
HevyDoorDep = Annotated[HevyDoor, Depends(read_hevy_door)]
SealerDep = Annotated[TokenSealer, Depends(read_sealer)]
# Only for a route that waits for Hevy, whose domain function opens short transactions around
# the call, one at a time. Every other route takes `SessionDep`, and none takes both: it learns who
# is asking from `CurrentCaller` or `UserCaller`.
SessionFactoryDep = Annotated[sessionmaker[Session], Depends(lend_session_factory)]


def open_session(
    # First: a request waits for its place before it takes a thread that can wait for a connection.
    # `function` gives the place back after the commit and before the response is sent, so a client
    # that reads slowly does not keep it.
    _: Annotated[None, Depends(admit_transaction, scope="function")],
    request: Request,
) -> Iterator[Session]:
    """One transaction for one request: committed when the route returns, undone when it raises."""
    with read_session_factory(request).begin() as session:
        yield session


# For a plain `def` route: these calls block, and an `async` one would hold up every other request.
# It is closed once the route returns, so a background task or a stream opens a session of its own.
# `function` commits before the response is sent. The default commits after it, so a failed
# commit would already have been answered as a success.
SessionDep = Annotated[Session, Depends(open_session, scope="function")]

session_token = HTTPBearer(
    scheme_name="SessionToken",
    description="A Ninety session token, sent as `Authorization: Bearer <token>`. A user's comes "
    "from `create_session`. An assistant's comes from Ninety's own authorization, once that is "
    "served, and works at the MCP endpoint only: sent here it answers 401. No client ever holds "
    "another credential: a Hevy token is never accepted here and never returned.",
    # Its own refusal would not say `WWW-Authenticate` for a token that is there and wrong.
    auto_error=False,
)


CredentialsDep = Annotated[HTTPAuthorizationCredentials | None, Depends(session_token)]


def require_session(
    request: Request, session: Session, credentials: HTTPAuthorizationCredentials | None
) -> AccountSession:
    found = credentials and find_session(session, credentials.credentials, datetime.now(UTC))
    # For the admission of the next requests with this token.
    request.state.account_id = found.account_id if found else None
    if not found:
        raise HTTPException(401, "Sign in to continue.", headers={"WWW-Authenticate": "Bearer"})
    return found


def require_user(kind: SessionKind) -> None:
    if kind != "user":
        raise CodedError(403, "An assistant cannot do this.", "assistant_not_allowed")


def read_current_session(
    request: Request, session: SessionDep, credentials: CredentialsDep
) -> AccountSession:
    """Who is asking: the user, or an assistant on their behalf. `kind` says which."""
    return require_session(request, session, credentials)


CurrentSession = Annotated[AccountSession, Depends(read_current_session)]


def refuse_assistants(current: CurrentSession) -> AccountSession:
    require_user(current.kind)
    return current


# For an operation that is never open to an assistant.
UserSession = Annotated[AccountSession, Depends(refuse_assistants)]


@dataclass(frozen=True)
class Caller:
    """`CurrentSession` for a route that waits for Hevy: values and no row, because the transaction
    they were read in has ended."""

    account_id: int
    session_id: int
    kind: SessionKind


def read_caller(
    request: Request, sessions: SessionFactoryDep, credentials: CredentialsDep
) -> Caller:
    with sessions.begin() as session:
        found = require_session(request, session, credentials)
        return Caller(found.account_id, found.id, found.kind)


CurrentCaller = Annotated[Caller, Depends(read_caller)]


def refuse_assistant_callers(caller: CurrentCaller) -> Caller:
    require_user(caller.kind)
    return caller


# `UserSession` for a route that waits for Hevy.
UserCaller = Annotated[Caller, Depends(refuse_assistant_callers)]


class AccountRows:
    """The way to a row that belongs to somebody. It only sees the rows of the account that is
    asking, so a route has no ownership check to write, or to forget."""

    def __init__(self, session: SessionDep, current: CurrentSession) -> None:
        self._session = session
        self._account_id = current.account_id

    def one[Row: OwnedByAccount](self, model: type[Row], *conditions: ColumnElement[bool]) -> Row:
        """Somebody else's row is a 404, like one that does not exist."""
        row = self._session.scalar(
            select(model).where(model.account_id == self._account_id, *conditions)
        )
        if row is None:
            raise HTTPException(404)
        return row


AccountRowsDep = Annotated[AccountRows, Depends()]
