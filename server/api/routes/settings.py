from dataclasses import asdict

from fastapi import APIRouter, Depends, Response

from server.api.deps import CurrentSession, SessionDep, UserSession
from server.api.routes.programs import BoundedRoute
from server.api.schemas.settings import Settings
from server.domain.settings.switches import Switches, read_switches, replace_switches


def forbid_storing(response: Response) -> None:
    """What belongs to an account stays out of every cache."""
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(
    tags=["settings"], route_class=BoundedRoute, dependencies=[Depends(forbid_storing)]
)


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
