from dataclasses import asdict

from fastapi import APIRouter, Response
from starlette.datastructures import MutableHeaders
from starlette.types import Message, Receive, Scope, Send

from server.api.deps import CurrentSession, SessionDep, UserSession
from server.api.routes.programs import BoundedRoute
from server.api.schemas.settings import Settings
from server.domain.settings.switches import Switches, read_switches, replace_switches


def forbid_storing(response: Response) -> None:
    """What belongs to an account stays out of every cache."""
    response.headers["Cache-Control"] = "no-store"


class UnstoredRoute(BoundedRoute):
    """`forbid_storing` for the errors too: an exception replaces the response that a dependency
    has written to. An error of ours is answered outside every route and is not reached."""

    async def handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_unstored(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        await super().handle(scope, receive, send_unstored)


router = APIRouter(tags=["settings"], route_class=UnstoredRoute)


@router.get("/api/v1/settings")
def read_settings(current: CurrentSession, session: SessionDep) -> Settings:
    """Read the switches of the account.

    Hevy: no call.
    Errors: 401 `unauthorized`, 429 `rate_limited`."""
    return Settings(**asdict(read_switches(session, current.account_id)))


@router.put("/api/v1/settings")
def update_settings(current: UserSession, asked: Settings, session: SessionDep) -> Settings:
    """Replace the switches of the account. They take effect from the next workout and the
    next request; a proposal that is pending stays pending.

    Hevy: no call.
    Errors: 401 `unauthorized`, 403 `assistant_not_allowed` (an assistant never changes what
    an assistant may do), 413 `content_too_large`, 422 `invalid_request`, 429
    `rate_limited`."""
    replace_switches(session, current.account_id, Switches(**asked.model_dump()))
    return asked
