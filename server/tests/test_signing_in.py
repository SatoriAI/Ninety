import logging
from base64 import b64encode, urlsafe_b64encode
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, delete, func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from server.config.settings import Settings
from server.domain.accounts.models import Account, AccountSession, HevyConnection, SignIn
from server.domain.accounts.removing import remove_account
from server.domain.accounts.sealing import SealedTokens, TokenSealer
from server.domain.accounts.sessions import (
    delete_expired_sessions,
    end_all_sessions,
    end_session,
    find_session,
)
from server.domain.accounts.signing_in import (
    SignInError,
    complete_authorization,
    finish_sign_in,
    start_sign_in,
)
from server.domain.database import session_factory
from server.domain.webhooks.models import WebhookRecording
from server.hevy.errors import HevyError, HevyUnavailable
from server.hevy.oauth import Grant, HevyTokens, read_grant
from server.hevy.oauth_stub import HevyOAuthStub
from server.worker import clean_up

NOW = datetime.now(UTC)
MINUTE = timedelta(minutes=1)
SECOND = timedelta(seconds=1)
VERIFIER = "v" * 43
KEY = b"a" * 32
SEALER = TokenSealer(KEY)


class ScriptedHevy(HevyOAuthStub):
    """The stub, with one answer of the test's choosing."""

    def __init__(self, answer: Callable[[], Grant]) -> None:
        super().__init__("http://localhost/consent")
        self._answer = answer

    def exchange(self, code: str) -> Grant:
        return self._answer()


def grant(name: str, hevy_user_id: str = "user-1") -> Grant:
    tokens = HevyTokens(SecretStr(f"marker-access-{name}"), SecretStr(f"marker-refresh-{name}"))
    return Grant(hevy_user_id, tokens, timedelta(hours=1))


def failing(error: Exception) -> ScriptedHevy:
    def fail() -> Grant:
        raise error

    return ScriptedHevy(fail)


def challenge_of(verifier: str) -> str:
    return urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")


@pytest.fixture
def sessions(database: Engine) -> Iterator[sessionmaker[Session]]:
    factory = session_factory(Settings())
    yield factory
    factory.kw["bind"].dispose()
    with Session(database) as session, session.begin():
        session.execute(delete(SignIn))
        session.execute(delete(Account))


@pytest.fixture
def hevy() -> HevyOAuthStub:
    return HevyOAuthStub("http://localhost/consent")


def start(sessions: sessionmaker[Session], hevy: HevyOAuthStub, now: datetime = NOW) -> str:
    """Return the `state` Hevy will send back."""
    with sessions.begin() as session:
        started = start_sign_in(session, hevy, challenge_of(VERIFIER), now)
    return parse_qs(urlsplit(started.consent_url).query)["state"][0]


def complete(
    sessions: sessionmaker[Session],
    hevy: HevyOAuthStub,
    state: str | None,
    code: str | None = "hevy-code",
    error: str | None = None,
    now: datetime = NOW,
) -> SecretStr | SignInError:
    return complete_authorization(sessions, hevy, SEALER, now, state=state, code=code, error=error)


def returned_code(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub, user: str = "user-1"
) -> str:
    outcome = complete(sessions, hevy, start(sessions, hevy), hevy.approve(user))
    assert isinstance(outcome, SecretStr)
    return outcome.get_secret_value()


def finish(
    sessions: sessionmaker[Session], code: str, verifier: str = VERIFIER, now: datetime = NOW
) -> str | None:
    with sessions.begin() as session:
        issued = finish_sign_in(session, code, verifier, now)
        return issued.token.get_secret_value() if issued else None


def sign_in(sessions: sessionmaker[Session], hevy: HevyOAuthStub, user: str = "user-1") -> str:
    token = finish(sessions, returned_code(sessions, hevy, user))
    assert token is not None
    return token


def count(sessions: sessionmaker[Session], model: type) -> int:
    with sessions() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


def everything_stored(sessions: sessionmaker[Session]) -> str:
    with sessions() as session:
        rows = [
            str(row)
            for table in ("accounts", "hevy_connections", "sign_ins", "sessions")
            for row in session.execute(text(f"SELECT * FROM {table}"))
        ]
    return "\n".join(rows)


def test_a_finished_sign_in_leaves_an_account_with_tokens_and_a_session_for_30_days(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub
) -> None:
    token = sign_in(sessions, hevy)
    with sessions() as session:
        found = find_session(session, token, NOW)
        assert found is not None
        assert (found.kind, found.expires_at) == ("user", NOW + timedelta(days=30))
        account = session.get_one(Account, found.account_id)
        connection = session.get_one(HevyConnection, account.id)
        assert connection.sealed_tokens is not None and connection.key_id is not None
        opened = SEALER.open(
            SealedTokens(connection.key_id, connection.sealed_tokens), account.hevy_user_id
        )
        assert opened.refresh.get_secret_value().startswith("stub-refresh-")
        assert connection.access_expires_at == NOW + timedelta(hours=1)
    assert count(sessions, SignIn) == 0


def test_a_second_sign_in_finds_the_same_account_and_replaces_its_tokens(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub
) -> None:
    first = sign_in(sessions, hevy)
    with sessions.begin() as session:
        before = session.scalars(select(HevyConnection.sealed_tokens)).one()
        # As it is after Hevy stopped accepting the tokens.
        session.execute(
            update(HevyConnection).values(
                sealed_tokens=None, key_id=None, access_expires_at=None, lost_at=NOW
            )
        )
    second = sign_in(sessions, hevy)
    with sessions() as session:
        account = session.scalars(select(Account)).one()
        for token in (first, second):
            found = find_session(session, token, NOW)
            assert found is not None and found.account_id == account.id
        connection = session.scalars(select(HevyConnection)).one()
        assert connection.lost_at is None
        assert connection.sealed_tokens not in (None, before)


def test_two_hevy_users_have_two_accounts(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub
) -> None:
    sign_in(sessions, hevy, "user-1")
    sign_in(sessions, hevy, "user-2")
    assert count(sessions, Account) == 2


@pytest.mark.parametrize(
    ("answer", "code", "error", "expected"),
    [
        (None, None, "access_denied", SignInError.ACCESS_DENIED),
        (None, None, "server_error", SignInError.SIGN_IN_FAILED),
        (None, None, None, SignInError.SIGN_IN_FAILED),
        (HevyError("refused"), "hevy-code", None, SignInError.SIGN_IN_FAILED),
        (HevyUnavailable("silent"), "hevy-code", None, SignInError.HEVY_UNAVAILABLE),
    ],
)
def test_a_failed_authorization_says_why_and_deletes_that_sign_in_only(
    sessions: sessionmaker[Session],
    answer: Exception | None,
    code: str | None,
    error: str | None,
    expected: SignInError,
) -> None:
    hevy = failing(answer or AssertionError("Hevy must not be asked"))
    other = start(sessions, hevy)
    assert complete(sessions, hevy, start(sessions, hevy), code, error) is expected
    with sessions() as session:
        left = session.scalars(select(SignIn.state_digest)).all()
    assert left == [sha256(other.encode()).digest()]


def test_an_unknown_state_never_reaches_hevy(sessions: sessionmaker[Session]) -> None:
    hevy = failing(AssertionError("Hevy must not be asked"))
    assert complete(sessions, hevy, "made-up-state") is SignInError.SIGN_IN_EXPIRED


@pytest.mark.parametrize(
    ("error", "expected"),
    [("access_denied", SignInError.ACCESS_DENIED), (None, SignInError.SIGN_IN_EXPIRED)],
)
def test_a_return_without_a_state_never_reaches_hevy(
    sessions: sessionmaker[Session], error: str | None, expected: SignInError
) -> None:
    hevy = failing(AssertionError("Hevy must not be asked"))
    assert complete(sessions, hevy, None, error=error) is expected


def test_a_state_works_once(sessions: sessionmaker[Session], hevy: HevyOAuthStub) -> None:
    state = start(sessions, hevy)
    assert isinstance(complete(sessions, hevy, state, hevy.approve("user-1")), SecretStr)
    again = complete(sessions, hevy, state, hevy.approve("user-2"))
    assert again is SignInError.SIGN_IN_EXPIRED


def test_a_state_is_spent_and_no_connection_is_held_while_hevy_answers(
    sessions: sessionmaker[Session],
) -> None:
    inner: list[SecretStr | SignInError] = []

    def call_back_again() -> Grant:
        assert sessions.kw["bind"].pool.checkedout() == 0
        inner.append(complete(sessions, hevy, state))
        return grant("one")

    hevy = ScriptedHevy(call_back_again)
    state = start(sessions, hevy)
    assert isinstance(complete(sessions, hevy, state), SecretStr)
    assert inner == [SignInError.SIGN_IN_EXPIRED]


def test_tokens_for_a_sign_in_deleted_in_the_meantime_are_not_kept(
    sessions: sessionmaker[Session],
) -> None:
    def outlive_the_sign_in() -> Grant:
        with sessions.begin() as session:
            session.execute(delete(SignIn))
        return grant("late")

    hevy = ScriptedHevy(outlive_the_sign_in)
    assert complete(sessions, hevy, start(sessions, hevy)) is SignInError.SIGN_IN_EXPIRED
    assert count(sessions, SignIn) == 0


@pytest.mark.parametrize(("age", "works"), [(15 * MINUTE - SECOND, True), (15 * MINUTE, False)])
def test_a_state_expires_15_minutes_after_the_start(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub, age: timedelta, works: bool
) -> None:
    state = start(sessions, hevy)
    outcome = complete(sessions, hevy, state, hevy.approve("user-1"), now=NOW + age)
    assert (outcome is not SignInError.SIGN_IN_EXPIRED) == works


@pytest.mark.parametrize(
    ("returned", "spent", "works"),
    [
        (0 * MINUTE, 2 * MINUTE - SECOND, True),
        (0 * MINUTE, 2 * MINUTE, False),
        # Never after the time `start_sign_in` promised.
        (14 * MINUTE, 15 * MINUTE - SECOND, True),
        (14 * MINUTE, 15 * MINUTE, False),
    ],
)
def test_a_code_expires_after_2_minutes_and_never_after_its_sign_in(
    sessions: sessionmaker[Session],
    hevy: HevyOAuthStub,
    returned: timedelta,
    spent: timedelta,
    works: bool,
) -> None:
    code = complete(
        sessions, hevy, start(sessions, hevy), hevy.approve("user-1"), now=NOW + returned
    )
    assert isinstance(code, SecretStr)
    token = finish(sessions, code.get_secret_value(), now=NOW + spent)
    assert (token is not None) == works
    assert count(sessions, SignIn) == 0


def test_a_code_works_once(sessions: sessionmaker[Session], hevy: HevyOAuthStub) -> None:
    code = returned_code(sessions, hevy)
    assert finish(sessions, code) is not None
    assert finish(sessions, code) is None
    assert count(sessions, AccountSession) == 1


def test_a_wrong_verifier_spends_the_code_and_deletes_the_tokens(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub
) -> None:
    code = returned_code(sessions, hevy)
    assert finish(sessions, code, verifier="w" * 43) is None
    assert count(sessions, SignIn) == 0
    assert finish(sessions, code) is None
    assert count(sessions, Account) == 0


def test_a_challenge_or_verifier_outside_ascii_is_refused_and_spends_the_code(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub
) -> None:
    code = returned_code(sessions, hevy)
    assert finish(sessions, code, verifier="é" * 43) is None
    assert count(sessions, SignIn) == 0
    code = returned_code(sessions, hevy)
    assert finish(sessions, code, verifier="\ud800") is None
    assert count(sessions, SignIn) == 0
    assert finish(sessions, "\ud800") is None
    assert complete(sessions, hevy, "\ud800") is SignInError.SIGN_IN_EXPIRED
    code = returned_code(sessions, hevy)
    with sessions.begin() as session:
        session.execute(update(SignIn).values(challenge="é" * 43))
    assert finish(sessions, code) is None
    assert count(sessions, SignIn) == 0


def test_a_made_up_code_leaves_the_sign_ins_of_others_alone(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub
) -> None:
    code = returned_code(sessions, hevy)
    start(sessions, hevy)
    assert finish(sessions, "made-up-code") is None
    assert finish(sessions, code) is not None


def test_no_token_code_or_state_can_be_read_in_the_database(
    sessions: sessionmaker[Session],
) -> None:
    hevy = ScriptedHevy(lambda: grant("one"))
    state = start(sessions, hevy)
    stored = everything_stored(sessions)
    code = complete(sessions, hevy, state)
    stored += everything_stored(sessions)
    assert isinstance(code, SecretStr)
    token = finish(sessions, code.get_secret_value())
    assert token is not None
    stored += everything_stored(sessions)
    assert "user-1" in stored
    key = (KEY.decode(), KEY.hex(), b64encode(KEY).decode())
    for value in ("marker", state, code.get_secret_value(), token, *key):
        assert value not in stored


@pytest.mark.parametrize("error", [HevyError("status 400"), HevyUnavailable("status 503")])
def test_a_failed_exchange_is_logged_without_the_code_or_the_state(
    sessions: sessionmaker[Session], caplog: pytest.LogCaptureFixture, error: Exception
) -> None:
    caplog.set_level(logging.DEBUG)
    hevy = failing(error)
    state = start(sessions, hevy)
    complete(sessions, hevy, state, code="marker-hevy-code")
    assert str(error) in caplog.text
    assert "marker" not in caplog.text
    assert state not in caplog.text


@pytest.mark.parametrize("status", [200, 400, 503])
def test_a_refusal_is_logged_without_what_hevy_wrote(
    sessions: sessionmaker[Session], caplog: pytest.LogCaptureFixture, status: int
) -> None:
    caplog.set_level(logging.DEBUG)
    hevy = ScriptedHevy(lambda: read_grant(status, b'{"error": "marker-of-hevy"}'))
    complete(sessions, hevy, start(sessions, hevy))
    assert str(status) in caplog.text
    assert "marker" not in caplog.text


@pytest.mark.parametrize(("left", "works"), [(SECOND, True), (0 * SECOND, False)])
def test_a_session_ends_at_its_expiry(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub, left: timedelta, works: bool
) -> None:
    token = sign_in(sessions, hevy)
    at = NOW + timedelta(days=30) - left
    with sessions() as session:
        assert (find_session(session, token, at) is not None) == works


def test_ending_a_session_leaves_the_others(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub
) -> None:
    first, second = sign_in(sessions, hevy), sign_in(sessions, hevy)
    with sessions.begin() as session:
        found = find_session(session, first, NOW)
        assert found is not None
        end_session(session, found.id)
    with sessions() as session:
        assert find_session(session, first, NOW) is None
        assert find_session(session, second, NOW) is not None


def test_ending_all_sessions_ends_those_of_assistants_and_of_nobody_else(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub
) -> None:
    mine, theirs = sign_in(sessions, hevy, "user-1"), sign_in(sessions, hevy, "user-2")
    with sessions.begin() as session:
        found = find_session(session, mine, NOW)
        assert found is not None
        session.add(
            AccountSession(
                account_id=found.account_id,
                token_digest=b"assistant",
                kind="assistant",
                expires_at=NOW + MINUTE,
            )
        )
        session.flush()
        end_all_sessions(session, found.account_id)
    assert count(sessions, AccountSession) == 1
    with sessions() as session:
        assert find_session(session, theirs, NOW) is not None


def test_a_session_is_cleaned_up_from_the_moment_it_ends(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub
) -> None:
    sign_in(sessions, hevy)
    end = NOW + timedelta(days=30)
    for now, left in ((end - SECOND, 1), (end, 0)):
        with sessions.begin() as session:
            delete_expired_sessions(session, now)
        assert count(sessions, AccountSession) == left


def test_removing_an_account_leaves_nothing_about_the_user_and_everything_about_others(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub
) -> None:
    for user in ("user-1", "user-2"):
        sign_in(sessions, hevy, user)
        returned_code(sessions, hevy, user)
        with sessions.begin() as session:
            session.add(WebhookRecording(body=b"", headers=[], hevy_user_id=user))
    with sessions.begin() as session:
        remove_account(session, "user-1")
    tables = (Account, HevyConnection, AccountSession, SignIn, WebhookRecording)
    with sessions.begin() as session:
        remaining = everything_stored(sessions)
        recorded = session.scalars(select(WebhookRecording.hevy_user_id)).all()
        assert [count(sessions, table) for table in tables] == [1] * 5
        session.execute(delete(WebhookRecording))
    assert "user-1" not in remaining
    assert recorded == ["user-2"]


def test_starting_a_sign_in_deletes_the_expired_ones(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub
) -> None:
    start(sessions, hevy)
    start(sessions, hevy, now=NOW + MINUTE)
    start(sessions, hevy, now=NOW + 15 * MINUTE)
    assert count(sessions, SignIn) == 2


def test_the_clean_up_deletes_what_has_expired_and_nothing_else(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub
) -> None:
    sign_in(sessions, hevy)
    start(sessions, hevy)
    clean_up.main()
    assert (count(sessions, AccountSession), count(sessions, SignIn)) == (1, 1)
    with sessions.begin() as session:
        session.execute(update(AccountSession).values(expires_at=NOW))
        session.execute(update(SignIn).values(expires_at=NOW))
    clean_up.main()
    assert (count(sessions, AccountSession), count(sessions, SignIn)) == (0, 0)
    assert count(sessions, Account) == 1


NEW_SIGN_IN = "INSERT INTO sign_ins (challenge, expires_at,"


@pytest.mark.parametrize(
    ("constraint", "statement"),
    [
        ("accounts_hevy_user_id_key", "INSERT INTO accounts (hevy_user_id) VALUES ('user-1')"),
        ("hevy_connections_pkey", "INSERT INTO hevy_connections SELECT * FROM hevy_connections"),
        ("tokens_until_lost", "UPDATE hevy_connections SET lost_at = now()"),
        ("tokens_until_lost", "UPDATE hevy_connections SET sealed_tokens = NULL"),
        ("tokens_with_code", f"{NEW_SIGN_IN} sealed_tokens) VALUES ('', now(), 'x')"),
        (
            "state_before_code",
            f"{NEW_SIGN_IN} state_digest, code_digest, hevy_user_id, sealed_tokens, key_id,"
            " access_expires_at) VALUES ('', now(), 'x', 'x', 'x', 'x', 'x', now())",
        ),
        (
            "sign_ins_state_digest_key",
            f"{NEW_SIGN_IN} state_digest) VALUES ('', now(), 'x'), ('', now(), 'x')",
        ),
        (
            "sign_ins_code_digest_key",
            f"{NEW_SIGN_IN} code_digest, hevy_user_id, sealed_tokens, key_id, access_expires_at)"
            " SELECT '', now(), 'x', 'x', 'x', 'x', now() FROM generate_series(1, 2)",
        ),
        (
            "sessions_token_digest_key",
            "INSERT INTO sessions (account_id, token_digest, kind, expires_at)"
            " SELECT account_id, token_digest, kind, expires_at FROM sessions",
        ),
        ("hevy_user_id_not_empty", "UPDATE accounts SET hevy_user_id = ''"),
        (
            "hevy_user_id_not_empty",
            f"{NEW_SIGN_IN} code_digest, hevy_user_id, sealed_tokens, key_id, access_expires_at)"
            " VALUES ('', now(), 'x', '', 'x', 'x', now())",
        ),
        ("tokens_not_empty", "UPDATE hevy_connections SET sealed_tokens = ''"),
        (
            "tokens_not_empty",
            f"{NEW_SIGN_IN} code_digest, hevy_user_id, sealed_tokens, key_id, access_expires_at)"
            " VALUES ('', now(), 'x', 'x', '', 'x', now())",
        ),
        ("known_kind", "UPDATE sessions SET kind = 'admin'"),
    ],
)
def test_the_database_refuses_what_no_code_path_should_write(
    sessions: sessionmaker[Session], hevy: HevyOAuthStub, constraint: str, statement: str
) -> None:
    sign_in(sessions, hevy)
    with sessions() as session, pytest.raises(IntegrityError, match=f"constraint {constraint};"):
        session.execute(text(statement))
