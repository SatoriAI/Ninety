"""What the MCP endpoint costs: a place like any signed-in request, out of the same places as the
app's, on a server process of its own."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from server.config.settings import Settings
from server.domain.accounts.models import AccountSession, AssistantGrant
from server.domain.accounts.secret_values import digest, new_secret
from server.tests.live_server import Answer, LiveServer, counted, slowest
from server.tests.test_requests_at_once import (
    LONGEST_WAIT,
    OFF,
    SETTINGS,
    SHARE,
    TRANSACTIONS,
    account_of,
    accounts_locked,
    assert_refused,
    exactly_blocked,
    live,
    live_database,
    nothing_is_left_behind,
    sign_in,
)

__all__ = ["live", "live_database", "nothing_is_left_behind"]

GET_PROGRAM = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_program"}}


def connect_assistant(database: Engine, user: str) -> str:
    """A token as the token endpoint makes one, for the account that has the token `user`."""
    token, now = new_secret(), datetime.now(UTC)
    with Session(database) as session, session.begin():
        account_id = account_of(session, user)
        grant = AssistantGrant(
            account_id=account_id,
            client_id="https://assistant.test/oauth/client.json",
            client_name="An assistant",
            scopes=["ninety:read"],
            resource=Settings().mcp_resource,
            created_at=now,
            expires_at=now + timedelta(days=1),
        )
        session.add(grant)
        session.flush()
        session.add(
            AccountSession(
                account_id=account_id,
                token_digest=digest(token),
                kind="assistant",
                expires_at=grant.expires_at,
                grant_id=grant.id,
            )
        )
    return token


async def call(live: LiveServer, token: str | None, body: object = GET_PROGRAM) -> Answer:
    """A tool that waits for the account's lock, as a write of the app does."""
    accepted = {"Accept": "application/json, text/event-stream"}
    return await live.ask("POST", "/mcp", token, json.dumps(body), headers=accepted)


def test_an_assistant_and_the_app_share_the_five_places_of_their_account(
    live: LiveServer, live_database: Engine
) -> None:
    [user], [other] = sign_in(live_database), sign_in(live_database)
    assistant = connect_assistant(live_database, user)

    async def scenario() -> None:
        # Known from here on. Until then they would count as their one address.
        assert (await call(live, assistant)).status == 200
        assert (await live.ask("GET", SETTINGS, user)).status == 200
        with accounts_locked(live_database, user):
            burst = asyncio.gather(
                *(call(live, assistant) for _ in range(10)),
                *(live.ask("PUT", SETTINGS, user, OFF) for _ in range(10)),
            )
            await exactly_blocked(live_database, SHARE)
            others = [await live.ask("GET", SETTINGS, other) for _ in range(10)]
            assert counted(others) == {200: 10}
            assert slowest(others) < 1
            await asyncio.sleep(LONGEST_WAIT + 0.5)
        answers = await burst
        assert counted(answers) == {200: SHARE, 429: 20 - SHARE}
        assert_refused([answer for answer in answers if answer.status == 429])

    asyncio.run(scenario())


def test_with_every_place_taken_a_call_waits_and_a_request_without_a_token_takes_none(
    live: LiveServer, live_database: Engine
) -> None:
    users = [sign_in(live_database)[0] for _ in range(4)]
    assistants = [connect_assistant(live_database, user) for user in users]

    async def scenario() -> None:
        for token in assistants:
            assert (await call(live, token)).status == 200
        with accounts_locked(live_database, *users[:3]):
            inside = asyncio.gather(*(call(live, token) for token in assistants[:3] * SHARE))
            await exactly_blocked(live_database, TRANSACTIONS)
            late = asyncio.create_task(call(live, assistants[3]))
            strangers = await asyncio.gather(
                *(call(live, None) for _ in range(20)),
                *(live.ask("GET", "/.well-known/oauth-protected-resource/mcp") for _ in range(10)),
            )
            assert counted(strangers) == {401: 20, 200: 10}
            assert slowest(strangers) < 1
            refused = await late
            assert_refused([refused])
            assert "\r\ncache-control: no-store" in refused.head
        assert counted(await inside) == {200: TRANSACTIONS}

    asyncio.run(scenario())
