"""What a burst does to everybody else, measured on a server process of its own."""

import asyncio
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import URL, Engine, NullPool, create_engine, select, text
from sqlalchemy.orm import Session

from server.api import admission
from server.api.routes.session import CALLBACK_PATH
from server.domain.accounts.locking import lock_account
from server.domain.accounts.models import AccountSession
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
    assert connections_that(live_database, ours) <= admission.CONNECTIONS
    [token] = sign_in(live_database)
    answer = asyncio.run(live.ask("GET", SETTINGS, token))
    assert answer.status == 200
    assert answer.seconds < 1
    assert "Traceback" not in live.log.read_text()


def sign_in(database: Engine, sessions: int = 1) -> list[str]:
    """The tokens of a new account."""
    tokens = [new_secret() for _ in range(sessions)]
    expires_at = datetime.now(UTC) + timedelta(days=1)
    with Session(database) as session, session.begin():
        account_id = add_account(session, new_secret())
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
    assert slowest(answers) < admission.MAX_WAIT_SECONDS + SOON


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
            await asyncio.sleep(admission.MAX_WAIT_SECONDS)
        answers = await burst
        assert counted(answers) == {200: 5, 429: 40}
        assert_refused([answer for answer in answers if answer.status == 429])

    asyncio.run(scenario())


async def start_sign_in(live: LiveServer) -> str:
    """The address Hevy would send the browser back to."""
    asked = json.dumps({"challenge": "c" * 43, "return_to": "web"})
    started = await live.ask("POST", "/api/v1/sign-ins", body=asked)
    [state] = parse_qs(urlsplit(json.loads(started.body)["authorize_url"]).query)["state"]
    return f"{CALLBACK_PATH}?state={state}"


def test_with_every_place_taken_the_server_is_healthy_and_takes_webhooks(
    live: LiveServer, live_database: Engine
) -> None:
    accounts = [sign_in(live_database)[0] for _ in range(4)]

    async def scenario() -> None:
        callbacks = [await start_sign_in(live) for _ in range(12)]
        with (
            accounts_locked(live_database, *accounts),
            live_database.begin() as connection,
        ):
            connection.execute(text("SELECT 1 FROM sign_ins FOR UPDATE"))
            waiting = asyncio.gather(
                *(live.ask("PUT", SETTINGS, token, OFF) for token in accounts * 10),
                # The routes that wait for Hevy, from two clients.
                *(live.ask("GET", path, f"client-{n % 2}") for n, path in enumerate(callbacks)),
            )
            await exactly_blocked(live_database, admission.TRANSACTIONS + admission.HEVY_CALLS)
            unhindered = await asyncio.gather(
                *(live.ask("GET", "/health") for _ in range(20)),
                *(live.ask("POST", WEBHOOK, body="{}") for _ in range(20)),
            )
            assert counted(unhindered) == {200: 40}
            assert slowest(unhindered) < 1
            # The webhooks have a bound too, and still a thread is left.
            connection.execute(text("LOCK TABLE webhook_recordings"))
            deliveries = asyncio.gather(*(live.ask("POST", WEBHOOK, body="{}") for _ in range(20)))
            await exactly_blocked(live_database, admission.CONNECTIONS)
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
    assert [accounts.client(bytes([number])) for number in range(3)] == [b"\x00", 1, 2]
