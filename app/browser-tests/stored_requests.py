"""Requests of assistants, stored without the authorization endpoint, which would fetch a document
from the assistant's host. Everything after that is the real API."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter
from pydantic import BaseModel
from server.api.deps import CurrentSession, SessionDep, SettingsDep
from server.domain.accounts.assistant_grants import Issued, redeem_code
from server.domain.accounts.assistant_requests import (
    Asked,
    decide_request,
    store_request,
)
from server.domain.accounts.signing_in import challenge_of

VERIFIER = "v" * 43


class AskedFor(BaseModel):
    client_name: str
    client_id: str
    redirect_uri: str
    state: str | None = None
    scopes: list[str]
    minutes_ago: int = 0

    def store(self, session: SessionDep, settings: SettingsDep) -> str:
        asked = Asked(
            client_id=self.client_id,
            client_name=self.client_name,
            redirect_uri=self.redirect_uri,
            state=self.state,
            code_challenge=challenge_of(VERIFIER),
            scopes=tuple(self.scopes),
            resource=settings.mcp_resource,
        )
        now = datetime.now(UTC) - timedelta(minutes=self.minutes_ago)
        stored = store_request(session, asked, now, resource=settings.mcp_resource)
        return stored.get_secret_value()


router = APIRouter(include_in_schema=False)


@router.post("/stub/assistants/requests")
def store(asked: AskedFor, session: SessionDep, settings: SettingsDep) -> dict[str, str]:
    """Return the handle that the authorization endpoint would send the browser away with."""
    return {"request": asked.store(session, settings)}


@router.post("/stub/assistants", status_code=204)
def connect(
    asked: AskedFor, current: CurrentSession, session: SessionDep, settings: SettingsDep
) -> None:
    """Connect an assistant to the account that asks, as if both sides had done their part."""
    now = datetime.now(UTC)
    decided = decide_request(session, current, asked.store(session, settings), True, now)
    assert decided is not None and decided.code is not None
    issued = redeem_code(
        session,
        now,
        code=decided.code.get_secret_value(),
        verifier=VERIFIER,
        client_id=asked.client_id,
        redirect_uri=asked.redirect_uri,
        resource=None,
    )
    assert isinstance(issued, Issued)
