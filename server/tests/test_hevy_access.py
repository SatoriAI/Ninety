import logging
import time
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, delete, event, func, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from server.config.settings import Settings
from server.domain.accounts import hevy_access
from server.domain.accounts.hevy_access import NotConnected, usable_access_token
from server.domain.accounts.models import Account, AccountSession, HevyConnection, SignIn
from server.domain.accounts.removing import remove_account
from server.domain.accounts.sealing import (
    DamagedTokens,
    SealedTokens,
    SealedWithAnotherKey,
    TokenSealer,
)
from server.domain.accounts.signing_in import attach_tokens
from server.domain.database import session_factory
from server.hevy.errors import HevyAccessRefused, HevyError, HevyUnavailable
from server.hevy.oauth import HevyTokens, RefreshedTokens
from server.hevy.oauth_stub import HevyOAuthStub

NOW = datetime.now(UTC)
MINUTE = timedelta(minutes=1)
HOUR = timedelta(hours=1)
SEALER = TokenSealer(b"a" * 32)
REFUSED = HevyAccessRefused("status 400")
UNAVAILABLE = HevyUnavailable("status 503")


def tokens(name: str) -> HevyTokens:
    return HevyTokens(SecretStr(f"marker-access-{name}"), SecretStr(f"marker-refresh-{name}"))


class ScriptedHevy(HevyOAuthStub):
    """Records each refresh token it is sent. `meanwhile` happens while the caller waits."""

    def __init__(
        self, failure: Exception | None = None, meanwhile: Callable[[], object] = lambda: None
    ) -> None:
        super().__init__("http://localhost/consent")
        self.sent: list[str] = []
        self._failure = failure
        self._meanwhile = meanwhile

    def refresh(self, refresh_token: SecretStr) -> RefreshedTokens:
        self.sent.append(refresh_token.get_secret_value())
        self._meanwhile()
        if self._failure is not None:
            raise self._failure
        return RefreshedTokens(tokens(f"refreshed-{len(self.sent)}"), HOUR)


@pytest.fixture
def sessions(database: Engine) -> Iterator[sessionmaker[Session]]:
    factory = session_factory(Settings())
    yield factory
    factory.kw["bind"].dispose()
    with Session(database) as session, session.begin():
        session.execute(delete(Account))


def attach(session: Session, name: str, expires_at: datetime, user: str = "user-1") -> int:
    """What the end of a sign-in does to an account."""
    sealed = SEALER.seal(tokens(name), user)
    return attach_tokens(
        session,
        SignIn(
            hevy_user_id=user,
            sealed_tokens=sealed.ciphertext,
            key_id=sealed.key_id,
            access_expires_at=expires_at,
        ),
    )


def sign_in(sessions: sessionmaker[Session], name: str, expires_at: datetime) -> int:
    with sessions.begin() as session:
        return attach(session, name, expires_at)


@pytest.fixture
def account_id(sessions: sessionmaker[Session]) -> int:
    """An account whose access token has expired."""
    return sign_in(sessions, "old", NOW)


def access(
    sessions: sessionmaker[Session],
    hevy: HevyOAuthStub,
    account_id: int,
    now: datetime = NOW,
    sealer: TokenSealer = SEALER,
) -> str:
    return usable_access_token(sessions, hevy, sealer, account_id, now).get_secret_value()


def row(sessions: sessionmaker[Session]) -> tuple[object, ...]:
    with sessions() as session:
        return tuple(session.execute(text("SELECT * FROM hevy_connections")).one())


def stored_refresh_token(sessions: sessionmaker[Session]) -> str:
    with sessions() as session:
        connection = session.scalars(select(HevyConnection)).one()
    assert connection.key_id is not None and connection.sealed_tokens is not None
    sealed = SealedTokens(connection.key_id, connection.sealed_tokens)
    return SEALER.open(sealed, "user-1").refresh.get_secret_value()


def wait_until(sessions: sessionmaker[Session], query: str, expected: int) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        with sessions() as session:
            if session.scalar(text(query)) == expected:
                return
        time.sleep(0.01)
    raise AssertionError(f"Never {expected}: {query}")


def waiting(kind: str) -> str:
    """How many connections to the tests' database wait for a lock of this kind."""
    return (
        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
        f" AND wait_event_type = 'Lock' AND wait_event = '{kind}'"
    )


HELD_LOCKS = (
    "SELECT count(*) FROM pg_locks JOIN pg_database ON pg_database.oid = pg_locks.database"
    " WHERE locktype = 'advisory' AND granted AND datname = current_database()"
)


@pytest.mark.parametrize(
    ("left", "refreshes"), [(5 * MINUTE + timedelta(seconds=1), 0), (5 * MINUTE, 1)]
)
def test_a_token_is_refreshed_from_5_minutes_before_it_expires(
    sessions: sessionmaker[Session], left: timedelta, refreshes: int
) -> None:
    hevy = ScriptedHevy()
    account_id = sign_in(sessions, "old", NOW + left)
    given = access(sessions, hevy, account_id)
    assert given == ("marker-access-refreshed-1" if refreshes else "marker-access-old")
    assert len(hevy.sent) == refreshes


def test_refreshed_tokens_are_stored_for_the_time_hevy_gave_them(
    sessions: sessionmaker[Session], account_id: int
) -> None:
    hevy = ScriptedHevy()
    access(sessions, hevy, account_id)
    assert stored_refresh_token(sessions) == "marker-refresh-refreshed-1"
    # Used while it lasts, and the next refresh sends the token this one gave.
    assert access(sessions, hevy, account_id, NOW + 54 * MINUTE) == "marker-access-refreshed-1"
    assert access(sessions, hevy, account_id, NOW + HOUR) == "marker-access-refreshed-2"
    assert hevy.sent == ["marker-refresh-old", "marker-refresh-refreshed-1"]


def test_neither_a_pooled_connection_nor_the_row_is_held_while_hevy_answers(
    sessions: sessionmaker[Session], account_id: int
) -> None:
    def look() -> None:
        assert sessions.kw["bind"].pool.checkedout() == 0
        with sessions.begin() as session:
            session.scalars(select(HevyConnection).with_for_update(nowait=True)).one()

    hevy = ScriptedHevy(meanwhile=look)
    assert access(sessions, hevy, account_id) == "marker-access-refreshed-1"


@pytest.fixture
def workers() -> Iterator[Callable[..., Future[str]]]:
    """Each call runs in a thread with a connection pool of its own, like another process."""
    factories = []

    def ask(hevy: HevyOAuthStub, account_id: int) -> str:
        factory = session_factory(Settings())
        factories.append(factory)
        return access(factory, hevy, account_id)

    with ThreadPoolExecutor(8) as threads:
        yield lambda hevy, account_id: threads.submit(ask, hevy, account_id)
    for factory in factories:
        factory.kw["bind"].dispose()


def test_of_many_refreshes_at_once_one_is_sent_and_all_get_its_token(
    sessions: sessionmaker[Session], account_id: int, workers: Callable[..., Future[str]]
) -> None:
    others: list[Future[str]] = []

    def let_the_others_come() -> None:
        others.extend(workers(hevy, account_id) for _ in range(4))
        wait_until(sessions, waiting("advisory"), 4)

    hevy = ScriptedHevy(meanwhile=let_the_others_come)
    given = [access(sessions, hevy, account_id), *(other.result(10) for other in others)]
    assert given == ["marker-access-refreshed-1"] * 5
    assert hevy.sent == ["marker-refresh-old"]


def test_a_token_hevy_did_not_answer_for_is_not_sent_again_by_those_who_waited(
    sessions: sessionmaker[Session], account_id: int, workers: Callable[..., Future[str]]
) -> None:
    others: list[Future[str]] = []

    def let_the_others_come() -> None:
        others.extend(workers(hevy, account_id) for _ in range(2))
        wait_until(sessions, waiting("advisory"), 2)

    hevy = ScriptedHevy(UNAVAILABLE, let_the_others_come)
    with pytest.raises(HevyUnavailable):
        access(sessions, hevy, account_id)
    for other in others:
        with pytest.raises(HevyUnavailable, match="waited for"):
            other.result(10)
    assert hevy.sent == ["marker-refresh-old"]


def test_a_caller_that_comes_after_a_failed_refresh_is_not_taken_for_one_that_waited(
    sessions: sessionmaker[Session], account_id: int
) -> None:
    hevy = ScriptedHevy(UNAVAILABLE)
    left_at_closing: list[object] = []

    def count_locks(_: object) -> None:
        with sessions() as session:
            left_at_closing.append(session.scalar(text(HELD_LOCKS)))

    # Postgres releases the locks of a closed connection too, but only after the caller has gone on.
    event.listen(sessions.kw["bind"], "close_detached", count_locks)
    for _ in range(2):
        with pytest.raises(HevyUnavailable, match="status 503"):
            access(sessions, hevy, account_id)
    assert left_at_closing == [0, 0]
    assert len(hevy.sent) == 2


def test_a_refresh_does_not_hold_up_another_account(
    sessions: sessionmaker[Session], account_id: int
) -> None:
    with sessions.begin() as session:
        other_id = attach(session, "other", NOW, "user-2")
    inner = ScriptedHevy()
    outer = ScriptedHevy(meanwhile=lambda: access(sessions, inner, other_id))
    access(sessions, outer, account_id)
    assert (outer.sent, inner.sent) == (["marker-refresh-old"], ["marker-refresh-other"])


def test_a_refresh_that_never_ends_is_not_waited_for_for_ever(
    sessions: sessionmaker[Session], account_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hevy_access, "PATIENCE", timedelta(milliseconds=50))
    inner = ScriptedHevy()

    def ask_too() -> None:
        with pytest.raises(HevyUnavailable, match="Another refresh"):
            access(sessions, inner, account_id)

    access(sessions, ScriptedHevy(meanwhile=ask_too), account_id)
    assert inner.sent == []


def test_an_abandoned_refresh_lets_the_next_one_in_and_overwrites_nothing(
    sessions: sessionmaker[Session], account_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hevy_access, "ABANDONED_AFTER", timedelta(milliseconds=50))
    second = ScriptedHevy()

    def outlast_the_lock() -> None:
        wait_until(sessions, HELD_LOCKS, 0)
        access(sessions, second, account_id)

    given = access(sessions, ScriptedHevy(REFUSED, outlast_the_lock), account_id)
    assert given == "marker-access-refreshed-1"
    assert second.sent == ["marker-refresh-old"]


@pytest.mark.parametrize("failure", [None, REFUSED])
def test_the_tokens_of_a_sign_in_during_a_refresh_stay_whatever_hevy_answers(
    sessions: sessionmaker[Session], account_id: int, failure: Exception | None
) -> None:
    after_sign_in: list[tuple[object, ...]] = []

    def sign_in_again() -> None:
        sign_in(sessions, "new", NOW + HOUR)
        after_sign_in.append(row(sessions))

    given = access(sessions, ScriptedHevy(failure, sign_in_again), account_id)
    assert given == "marker-access-new"
    assert [row(sessions)] == after_sign_in


def test_a_sign_in_that_is_about_to_commit_is_waited_for_and_makes_the_refresh_needless(
    sessions: sessionmaker[Session], account_id: int, workers: Callable[..., Future[str]]
) -> None:
    hevy = ScriptedHevy()
    with sessions.begin() as session:
        attach(session, "new", NOW + HOUR)
        given = workers(hevy, account_id)
        wait_until(sessions, waiting("transactionid"), 1)
    assert given.result(10) == "marker-access-new"
    assert hevy.sent == []


@pytest.mark.parametrize("failure", [None, REFUSED])
def test_nothing_is_stored_for_an_account_removed_during_a_refresh(
    sessions: sessionmaker[Session], account_id: int, failure: Exception | None
) -> None:
    def remove() -> None:
        with sessions.begin() as session:
            remove_account(session, "user-1")

    with pytest.raises(NotConnected):
        access(sessions, ScriptedHevy(failure, remove), account_id)
    with sessions() as session:
        for model in (Account, HevyConnection):
            assert session.scalar(select(func.count()).select_from(model)) == 0


@pytest.mark.parametrize("failure", [UNAVAILABLE, HevyError("status 404")])
def test_a_failure_that_is_not_about_the_token_leaves_the_connection_as_it_is(
    sessions: sessionmaker[Session], account_id: int, failure: Exception
) -> None:
    before = row(sessions)
    with pytest.raises(type(failure), match="status"):
        access(sessions, ScriptedHevy(failure), account_id)
    assert row(sessions) == before
    assert access(sessions, ScriptedHevy(), account_id) == "marker-access-refreshed-1"


def test_a_refused_refresh_token_marks_the_connection_lost_and_removes_no_row(
    sessions: sessionmaker[Session], account_id: int
) -> None:
    with sessions.begin() as session:
        session.add(
            AccountSession(account_id=account_id, token_digest=b"x", kind="user", expires_at=NOW)
        )
    hevy = ScriptedHevy(REFUSED)
    for _ in range(2):
        with pytest.raises(NotConnected):
            access(sessions, hevy, account_id)
    # The second time Hevy was not asked.
    assert hevy.sent == ["marker-refresh-old"]
    with sessions() as session:
        assert session.get_one(HevyConnection, account_id).lost_at == NOW
        assert session.scalar(select(func.count()).select_from(AccountSession)) == 1


@pytest.mark.parametrize("expires_at", [NOW, NOW + HOUR])
@pytest.mark.parametrize("problem", [SealedWithAnotherKey, DamagedTokens])
def test_tokens_that_do_not_open_are_reported_and_change_nothing(
    sessions: sessionmaker[Session], problem: type[Exception], expires_at: datetime
) -> None:
    account_id = sign_in(sessions, "old", expires_at)
    sealer = SEALER
    if problem is SealedWithAnotherKey:
        sealer = TokenSealer(b"b" * 32)
    else:
        with sessions.begin() as session:
            session.execute(update(HevyConnection).values(sealed_tokens=b"damaged"))
    before = row(sessions)
    hevy = ScriptedHevy()
    with pytest.raises(problem):
        access(sessions, hevy, account_id, sealer=sealer)
    assert row(sessions) == before
    assert hevy.sent == []


@pytest.mark.parametrize("failure", [None, REFUSED, UNAVAILABLE, HevyError("status 404")])
def test_no_token_reaches_a_log_or_an_exception(
    sessions: sessionmaker[Session],
    account_id: int,
    caplog: pytest.LogCaptureFixture,
    failure: Exception | None,
) -> None:
    caplog.set_level(logging.DEBUG)
    sealed = str(row(sessions)[1])
    raised: BaseException | None = None
    try:
        access(sessions, ScriptedHevy(failure), account_id)
    except (NotConnected, HevyError, HevyUnavailable) as error:
        raised = error
    printed = caplog.text
    while raised is not None:
        printed += f"{raised!r} {raised.args}"
        raised = raised.__context__
    assert ("Hevy access was lost: status 400" in caplog.text) == (failure is REFUSED)
    assert "marker" not in printed
    assert sealed not in printed


def test_the_stub_accepts_a_refresh_token_once(sessions: sessionmaker[Session]) -> None:
    stub = HevyOAuthStub("http://localhost/consent")
    first = stub.exchange(stub.approve("user-1")).tokens
    second = stub.refresh(first.refresh).tokens
    for unusable in (first.refresh, second.access):
        with pytest.raises(HevyAccessRefused):
            stub.refresh(unusable)
    stub.refresh(second.refresh)
