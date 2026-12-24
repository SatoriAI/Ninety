"""What a burst does to everybody else, measured on a server process of its own."""

import asyncio
import json
import time
from collections.abc import Coroutine, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi import Request
from sqlalchemy import URL, Engine, NullPool, create_engine, delete, select, text
from sqlalchemy.orm import Session
from starlette.types import Message

from server.api import admission
from server.api.routes.session import CALLBACK_PATH
from server.domain.accounts.locking import lock_account
from server.domain.accounts.models import AccountSession, SignIn
from server.domain.accounts.secret_values import digest, new_secret
from server.domain.settings.switches import read_switches
from server.tests.accounts import add_account
from server.tests.conftest import ALEMBIC_INI, empty_database
from server.tests.live_server import (
    Answer,
    LiveServer,
    counted,
    repeat_during,
    running_server,
    slowest,
)

SETTINGS = "/api/v1/settings"
WEBHOOK = "/webhooks/hevy"
OFF = '{"automatic":false,"mcp_writes":false,"paused":false}'
PAUSED = '{"automatic":false,"mcp_writes":false,"paused":true}'
# Generous for a busy machine: about one second here, and 30 or no answer without admission.
SOON = 3
# The bounds the documentation states, written out so that changing one is noticed here.
TRANSACTIONS, HEVY_CALLS, WEBHOOKS, SHARE = 15, 10, 5, 5
LONGEST_WAIT = 4
CONNECTIONS_THAT = "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND "


@pytest.fixture(scope="module")
def live_database(database: Engine, development_url: URL) -> Iterator[Engine]:
    name = f"{database.url.database}_live"
    with empty_database(development_url, name) as url, pytest.MonkeyPatch.context() as patch:
        patch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        command.upgrade(Config(ALEMBIC_INI), "head")
        # So that every connection left is the server's.
        engine = create_engine(url, poolclass=NullPool)
        yield engine
        engine.dispose()


@pytest.fixture(scope="module")
def live(live_database: Engine, tmp_path_factory: pytest.TempPathFactory) -> Iterator[LiveServer]:
    with running_server(live_database.url, tmp_path_factory.mktemp("live")) as server:
        yield server


@pytest.fixture(autouse=True)
def nothing_is_left_behind(live_database: Engine, live: LiveServer) -> Iterator[None]:
    """After each test no transaction is open, the pool has its size, and the next request is
    answered at once."""
    yield
    wait_for(live_database, "state <> 'idle' AND pid <> pg_backend_pid()", 0)
    ours = "backend_type = 'client backend' AND pid <> pg_backend_pid()"
    assert connections_that(live_database, ours) <= TRANSACTIONS + HEVY_CALLS + WEBHOOKS
    [token] = sign_in(live_database)
    answer = asyncio.run(live.ask("GET", SETTINGS, token))
    assert answer.status == 200
    assert answer.seconds < 1
    assert "Traceback" not in live.log.read_text()


def sign_in(database: Engine, sessions: int = 1, again: str | None = None) -> list[str]:
    """The tokens of a new account, or of the one that has the token `again`."""
    tokens = [new_secret() for _ in range(sessions)]
    expires_at = datetime.now(UTC) + timedelta(days=1)
    with Session(database) as session, session.begin():
        account_id = account_of(session, again) if again else add_account(session, new_secret())
        session.add_all(
            AccountSession(
                account_id=account_id,
                token_digest=digest(token),
                kind="user",
                expires_at=expires_at,
            )
            for token in tokens
        )
    return tokens


def connections_that(database: Engine, condition: str) -> int:
    with database.connect() as connection:
        return connection.scalar(text(CONNECTIONS_THAT + condition)) or 0


def wait_for(database: Engine, condition: str, count: int) -> None:
    deadline = time.monotonic() + 10
    while (found := connections_that(database, condition)) != count:
        assert time.monotonic() < deadline, f"{found} connections and not {count}: {condition}"
        time.sleep(0.02)


async def exactly_blocked(database: Engine, count: int) -> None:
    """So many requests are inside and wait for a lock, and no more follow."""
    blocked = "wait_event_type = 'Lock'"
    await asyncio.to_thread(wait_for, database, blocked, count)
    await asyncio.sleep(0.3)
    assert connections_that(database, blocked) == count


def is_paused(database: Engine, token: str) -> bool:
    with Session(database) as session:
        return read_switches(session, account_of(session, token)).paused


def account_of(session: Session, token: str) -> int:
    found = select(AccountSession.account_id).where(AccountSession.token_digest == digest(token))
    return session.scalars(found).one()


@contextmanager
def accounts_locked(database: Engine, *tokens: str) -> Iterator[None]:
    """What a slow transaction of these accounts does to their next ones."""
    with Session(database) as session:
        for token in tokens:
            lock_account(session, account_of(session, token))
        yield


def assert_refused(answers: list[Answer]) -> None:
    for answer in answers:
        assert answer.status == 429
        assert "\r\nretry-after: 1" in answer.head
        assert json.loads(answer.body) == {
            "detail": "Too many requests at once. Try again in a moment.",
            "codes": ["rate_limited"],
            "fields": {},
        }
        assert LONGEST_WAIT - 0.5 < answer.seconds < LONGEST_WAIT + SOON


@pytest.mark.parametrize("size", [45, 200, 1000])
def test_a_burst_from_one_account_leaves_the_others_served(
    live: LiveServer, live_database: Engine, size: int
) -> None:
    [bursting], [other] = sign_in(live_database), sign_in(live_database)
    # Reads and writes in turn. Every write waits for the one before it.
    burst = [
        live.ask("PUT" if number % 2 else "GET", SETTINGS, bursting, OFF) for number in range(size)
    ]
    answers, others = asyncio.run(repeat_during(burst, live, SETTINGS, other))
    assert counted(others) == {200: len(others)}
    assert slowest(others) < SOON
    # Refused only when the wait is over, and never a 500 or no answer.
    assert_refused([answer for answer in answers if answer.status != 200])
    assert counted(answers)[200] >= min(size, 45)


def test_an_account_whose_requests_all_wait_holds_five_places_with_all_its_sessions(
    live: LiveServer, live_database: Engine
) -> None:
    sessions = sign_in(live_database, 3)
    [other] = sign_in(live_database)

    async def scenario() -> None:
        for token in sessions:
            assert (await live.ask("GET", SETTINGS, token)).status == 200
        with accounts_locked(live_database, sessions[0]):
            burst = asyncio.gather(
                *(live.ask("PUT", SETTINGS, token, OFF) for token in sessions * 15)
            )
            await exactly_blocked(live_database, 5)
            others = [await live.ask("GET", SETTINGS, other) for _ in range(20)]
            assert counted(others) == {200: 20}
            assert slowest(others) < 1
            await asyncio.sleep(LONGEST_WAIT + 0.5)
        answers = await burst
        assert counted(answers) == {200: 5, 429: 40}
        assert_refused([answer for answer in answers if answer.status == 429])

    asyncio.run(scenario())


def start_sign_ins(database: Engine, count: int) -> list[str]:
    """The addresses Hevy would send the browsers back to."""
    states = [new_secret() for _ in range(count)]
    expires_at = datetime.now(UTC) + timedelta(minutes=5)
    with Session(database) as session, session.begin():
        session.add_all(
            SignIn(state_digest=digest(state), challenge="c" * 43, expires_at=expires_at)
            for state in states
        )
    return [f"{CALLBACK_PATH}?state={state}" for state in states]


@pytest.mark.parametrize("token", [None, "made-up"])
def test_one_client_holds_half_of_the_places_for_hevy_and_no_token_is_one_client(
    live: LiveServer, live_database: Engine, token: str | None
) -> None:
    async def scenario() -> None:
        callbacks = start_sign_ins(live_database, 12)
        with live_database.begin() as connection:
            connection.execute(text("SELECT 1 FROM sign_ins FOR UPDATE"))
            waiting = asyncio.gather(*(live.ask("GET", path, token) for path in callbacks))
            await exactly_blocked(live_database, SHARE)
        assert counted(await waiting) == {303: 12}

    asyncio.run(scenario())


def test_made_up_tokens_of_one_address_are_one_client(
    live: LiveServer, live_database: Engine
) -> None:
    async def scenario() -> None:
        with live_database.begin() as connection:
            connection.execute(text("LOCK TABLE sessions"))
            waiting = []
            for number, address in enumerate(["192.0.2.1", "192.0.2.2"], start=1):
                waiting += [
                    asyncio.create_task(live.ask("GET", SETTINGS, new_secret(), address=address))
                    for _ in range(20)
                ]
                await exactly_blocked(live_database, number * SHARE)
        assert counted(await asyncio.gather(*waiting)) == {401: 40}

    asyncio.run(scenario())


def assert_served_during(
    live: LiveServer, token: str, flood: list[Coroutine[Any, Any, Answer]]
) -> None:
    async def scenario() -> None:
        assert (await live.ask("GET", SETTINGS, token)).status == 200
        answers, others = await repeat_during(flood, live, SETTINGS, token)
        assert counted(answers).keys() <= {401, 429}
        assert counted(others) == {200: len(others)}
        assert slowest(others) < SOON

    asyncio.run(scenario())


def test_a_flood_of_made_up_tokens_leaves_signed_in_users_served(
    live: LiveServer, live_database: Engine
) -> None:
    [token] = sign_in(live_database)
    assert_served_during(
        live, token, [live.ask("GET", SETTINGS, new_secret()) for _ in range(1000)]
    )


def test_a_flood_with_an_ended_token_leaves_its_account_served(
    live: LiveServer, live_database: Engine
) -> None:
    [leaked] = sign_in(live_database)
    # The server now knows whose it is.
    assert asyncio.run(live.ask("GET", SETTINGS, leaked)).status == 200
    [new] = sign_in(live_database, again=leaked)
    with Session(live_database) as session, session.begin():
        ended = AccountSession.token_digest == digest(leaked)
        session.execute(delete(AccountSession).where(ended))
    # All at once, so they stand in the account's line before the first of them is refused.
    assert_served_during(live, new, [live.ask("GET", SETTINGS, leaked) for _ in range(1000)])


def test_with_every_place_taken_the_server_is_healthy_and_takes_webhooks(
    live: LiveServer, live_database: Engine
) -> None:
    accounts = [sign_in(live_database)[0] for _ in range(4)]

    async def scenario() -> None:
        # Known from here on. Until then they would all count as their one address.
        for token in accounts:
            assert (await live.ask("GET", SETTINGS, token)).status == 200
        callbacks = start_sign_ins(live_database, 12)
        with (
            accounts_locked(live_database, *accounts),
            live_database.begin() as connection,
        ):
            connection.execute(text("SELECT 1 FROM sign_ins FOR UPDATE"))
            waiting = asyncio.gather(
                *(live.ask("PUT", SETTINGS, token, OFF) for token in accounts * 10),
                # The routes that wait for Hevy, from two clients.
                *(live.ask("GET", path) for path in callbacks[:6]),
                *(live.ask("GET", path, "made-up") for path in callbacks[6:]),
            )
            await exactly_blocked(live_database, TRANSACTIONS + HEVY_CALLS)
            unhindered = await asyncio.gather(
                *(live.ask("GET", "/health") for _ in range(20)),
                *(live.ask("POST", WEBHOOK, body="{}") for _ in range(20)),
            )
            assert counted(unhindered) == {200: 40}
            assert slowest(unhindered) < 1
            # The webhooks have a bound too, and still a thread is left.
            connection.execute(text("LOCK TABLE webhook_recordings"))
            deliveries = asyncio.gather(*(live.ask("POST", WEBHOOK, body="{}") for _ in range(20)))
            await exactly_blocked(live_database, TRANSACTIONS + HEVY_CALLS + WEBHOOKS)
            health = await live.ask("GET", "/health")
            assert health.status == 200
            assert health.seconds < 1
        for answers in (await waiting, await deliveries):
            assert counted(answers).keys() <= {200, 303, 429}

    asyncio.run(scenario())


def test_a_request_whose_client_left_while_it_waited_is_never_carried_out(
    live: LiveServer, live_database: Engine
) -> None:
    [token] = sign_in(live_database)

    async def scenario() -> None:
        with accounts_locked(live_database, token):
            inside = asyncio.gather(*(live.ask("PUT", SETTINGS, token, OFF) for _ in range(5)))
            await exactly_blocked(live_database, 5)
            leaving = [await live.send("PUT", SETTINGS, token, PAUSED) for _ in range(20)]
            await exactly_blocked(live_database, 5)
            for _, writer in leaving:
                writer.close()
            behind_them = asyncio.create_task(live.ask("GET", SETTINGS, token))
            await asyncio.sleep(0.3)
        assert counted(await inside) == {200: 5}
        answer = await behind_them
        assert (answer.status, json.loads(answer.body)["paused"]) == (200, False)

    asyncio.run(scenario())
    assert not is_paused(live_database, token)


def test_a_token_refused_once_no_longer_counts_as_its_account(
    live: LiveServer, live_database: Engine
) -> None:
    ended, valid = sign_in(live_database, 2)

    async def scenario() -> None:
        for token in (ended, valid):
            assert (await live.ask("GET", SETTINGS, token)).status == 200
        with Session(live_database) as session, session.begin():
            this_one = AccountSession.token_digest == digest(ended)
            session.execute(delete(AccountSession).where(this_one))
        assert (await live.ask("GET", SETTINGS, ended)).status == 401
        with live_database.begin() as connection:
            connection.execute(text("LOCK TABLE sessions"))
            tokens = [ended] * 10 + [valid] * 10
            waiting = asyncio.gather(*(live.ask("GET", SETTINGS, token) for token in tokens))
            await exactly_blocked(live_database, 2 * SHARE)
        assert counted(await waiting) == {200: 10, 401: 10}

    asyncio.run(scenario())


def test_a_request_moves_to_the_line_of_its_account_while_it_waits() -> None:
    async def never() -> Message:
        nothing: asyncio.Future[Message] = asyncio.get_running_loop().create_future()
        return await nothing

    async def scenario() -> None:
        request = Request({"type": "http"}, never)
        lane = admission.Lane(places=10, most_of_one=1)
        line = "the address"
        moved, leave = asyncio.Event(), asyncio.Event()

        async def move() -> None:
            async with lane.place(request, lambda: line):
                moved.set()
                await leave.wait()

        async with lane.place(request, lambda: "the address"):
            moving = asyncio.create_task(move())
            await asyncio.sleep(0)
            line = "the account"
        await moved.wait()
        # It is inside and holds the account's one place, so the address has its own to give.
        async with asyncio.timeout(1), lane.place(request, lambda: "the address"):
            leave.set()
        await moving

    asyncio.run(scenario())


def test_every_event_loop_has_places_of_its_own() -> None:
    async def current() -> admission.Admission:
        assert admission.current_admission() is admission.current_admission()
        return admission.current_admission()

    assert asyncio.run(current()) is not asyncio.run(current())


def test_only_the_newest_tokens_are_remembered(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(admission, "MAX_REMEMBERED", 2)
    accounts = admission.KnownAccounts()
    for number in range(3):
        accounts.remember(bytes([number]), number)
    assert [accounts.get(bytes([number])) for number in range(3)] == [None, 1, 2]
