"""Connecting an assistant: from a stored authorization request to a token for one resource."""

import logging
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from server.contract_check import NOT_IMPLEMENTED_YET, read_list
from server.domain.accounts.assistant_grants import (
    Issued,
    Refused,
    delete_expired_grants,
    delete_expired_requests,
    end_grant,
    find_access,
    newest_grants,
    redeem_code,
)
from server.domain.accounts.assistant_requests import (
    Asked,
    Decided,
    NotShowable,
    decide_request,
    is_loopback,
    look_up_request,
    redirect_address,
    store_request,
)
from server.domain.accounts.models import (
    Account,
    AccountSession,
    AssistantGrant,
    AssistantRequest,
)
from server.domain.accounts.secret_values import digest
from server.domain.accounts.sessions import end_all_sessions, find_session
from server.domain.accounts.signing_in import challenge_of
from server.tests.accounts import NOW, add_account, add_token, wait_for_a_blocked_query
from server.tests.test_contract_check import OPERATIONS
from server.worker import clean_up

RESOURCE = "https://ninety.test/mcp"
VERIFIER = "v" * 43
SECOND = timedelta(seconds=1)
ASKED = Asked(
    client_id="https://assistant.test/oauth/client.json",
    client_name="An assistant",
    redirect_uri="https://assistant.test/callback",
    state="marker-state",
    code_challenge=challenge_of(VERIFIER),
    scopes=("ninety:read", "ninety:propose"),
    resource=RESOURCE,
)
TABLES = ("assistant_requests", "assistant_grants", "sessions")


@pytest.fixture(autouse=True)
def nothing_left(database: Engine) -> Iterator[None]:
    yield
    with Session(database) as session, session.begin():
        # A request that nobody approved belongs to no account and does not go with one.
        session.execute(delete(AssistantRequest))
        session.execute(delete(Account))


@pytest.fixture
def account(sessions: sessionmaker[Session]) -> int:
    with sessions.begin() as session:
        return add_account(session)


def stored(sessions: sessionmaker[Session], asked: Asked = ASKED, now: datetime = NOW) -> str:
    with sessions.begin() as session:
        return store_request(session, asked, now).get_secret_value()


def decide(
    sessions: sessionmaker[Session],
    account_id: int,
    handle: str,
    approve: bool = True,
    now: datetime = NOW,
) -> Decided | None:
    with sessions.begin() as session:
        return decide_request(session, account_id, handle, approve, now)


def approved(
    sessions: sessionmaker[Session], account_id: int, asked: Asked = ASKED, now: datetime = NOW
) -> str:
    decided = decide(sessions, account_id, stored(sessions, asked, now), now=now)
    assert decided is not None and decided.code is not None
    return decided.code.get_secret_value()


def redeem(
    sessions: sessionmaker[Session], code: str, now: datetime = NOW, /, **changed: str | None
) -> Issued | Refused:
    sent: dict[str, Any] = {
        "verifier": VERIFIER,
        "client_id": ASKED.client_id,
        "redirect_uri": ASKED.redirect_uri,
        "resource": RESOURCE,
    } | changed
    with sessions.begin() as session:
        return redeem_code(session, now, code=code, **sent)


def connected(
    sessions: sessionmaker[Session], account_id: int, asked: Asked = ASKED, now: datetime = NOW
) -> str:
    """Return the token of an assistant the account connected."""
    issued = redeem(sessions, approved(sessions, account_id, asked, now), now)
    assert isinstance(issued, Issued)
    return issued.token.get_secret_value()


def count(sessions: sessionmaker[Session], model: type[Any]) -> int:
    with sessions() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


def bearer(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}


def user_token(sessions: sessionmaker[Session], account_id: int, kind: str = "user") -> str:
    with sessions.begin() as session:
        return add_token(session, account_id, kind)  # type: ignore[arg-type]


# From approval to token


def test_an_approved_request_becomes_a_token_for_its_resource(
    sessions: sessionmaker[Session], account: int
) -> None:
    issued = redeem(sessions, approved(sessions, account))
    assert isinstance(issued, Issued)
    assert issued.access.expires_at == NOW + timedelta(days=30)
    with sessions() as session:
        found = find_access(session, issued.token.get_secret_value(), RESOURCE, NOW)
        assert found == issued.access
        assert (found.account_id, found.scopes) == (account, ASKED.scopes)
        [grant] = session.scalars(select(AssistantGrant)).all()
        assert (grant.created_at, grant.expires_at) == (NOW, NOW + timedelta(days=30))
    assert count(sessions, AssistantRequest) == 0


def test_a_token_request_without_a_resource_means_the_one_that_was_asked_for(
    sessions: sessionmaker[Session], account: int
) -> None:
    assert isinstance(redeem(sessions, approved(sessions, account), resource=None), Issued)


def test_a_code_works_once(sessions: sessionmaker[Session], account: int) -> None:
    code = approved(sessions, account)
    assert isinstance(redeem(sessions, code), Issued)
    assert redeem(sessions, code) is Refused.INVALID_GRANT
    assert count(sessions, AssistantGrant) == 1


@pytest.mark.parametrize(
    ("changed", "refusal"),
    [
        ({"verifier": "w" * 43}, Refused.INVALID_GRANT),
        ({"verifier": "\ud800" * 43}, Refused.INVALID_GRANT),
        ({"client_id": "https://assistant.test/another.json"}, Refused.INVALID_GRANT),
        ({"redirect_uri": "https://assistant.test/elsewhere"}, Refused.INVALID_GRANT),
        ({"resource": "https://ninety.test/api/v1"}, Refused.INVALID_TARGET),
    ],
)
def test_a_wrong_attempt_is_refused_and_spends_the_code(
    sessions: sessionmaker[Session], account: int, changed: dict[str, str], refusal: Refused
) -> None:
    code = approved(sessions, account)
    assert redeem(sessions, code, **changed) is refusal
    assert redeem(sessions, code) is Refused.INVALID_GRANT
    assert count(sessions, AssistantGrant) == count(sessions, AccountSession) == 0


def test_a_code_lasts_60_seconds(sessions: sessionmaker[Session], account: int) -> None:
    late = redeem(sessions, approved(sessions, account), NOW + 60 * SECOND)
    assert late is Refused.INVALID_GRANT
    assert isinstance(redeem(sessions, approved(sessions, account), NOW + 59 * SECOND), Issued)


# The decision


def test_a_handle_lasts_10_minutes(sessions: sessionmaker[Session], account: int) -> None:
    handle, late = stored(sessions), NOW + timedelta(minutes=10)
    with sessions() as session:
        assert look_up_request(session, handle, late - SECOND) is not None
        assert look_up_request(session, handle, late) is None
    assert decide(sessions, account, handle, now=late) is None
    assert decide(sessions, account, handle, now=late - SECOND) is not None


@pytest.mark.parametrize("second", [True, False])
def test_of_two_decisions_at_once_one_wins_and_the_other_finds_nothing(
    sessions: sessionmaker[Session], account: int, database: Engine, second: bool
) -> None:
    handle = stored(sessions)
    with ThreadPoolExecutor(1) as threads, sessions.begin() as session:
        won = decide_request(session, account, handle, True, NOW)
        late = threads.submit(decide, sessions, account, handle, second)
        wait_for_a_blocked_query(database)
        session.commit()
        assert late.result(5) is None
    assert won is not None and won.code is not None
    assert isinstance(redeem(sessions, won.code.get_secret_value()), Issued)


def test_an_approval_grants_exactly_what_the_lookup_showed(
    sessions: sessionmaker[Session], account: int
) -> None:
    handle = stored(sessions)
    with sessions() as session:
        shown = look_up_request(session, handle, NOW)
        assert shown is not None
        before = (shown.client_id, shown.client_name, shown.scopes, shown.resource)
    decided = decide(sessions, account, handle)
    assert decided is not None and decided.code is not None
    assert decided.redirect_uri == ASKED.redirect_uri
    assert isinstance(redeem(sessions, decided.code.get_secret_value()), Issued)
    with sessions() as session:
        [grant] = session.scalars(select(AssistantGrant)).all()
        assert (grant.client_id, grant.client_name, grant.scopes, grant.resource) == before


@pytest.mark.parametrize("first", [True, False])
def test_a_request_is_decided_once(
    sessions: sessionmaker[Session], account: int, first: bool
) -> None:
    handle = stored(sessions)
    assert decide(sessions, account, handle, first) is not None
    assert decide(sessions, account, handle, True) is None
    assert decide(sessions, account, handle, False) is None
    with sessions() as session:
        assert look_up_request(session, handle, NOW) is None
    assert count(sessions, AssistantRequest) == (1 if first else 0)


def test_a_refusal_leaves_no_code_and_no_row(sessions: sessionmaker[Session], account: int) -> None:
    refused = decide(sessions, account, stored(sessions), approve=False)
    assert refused == Decided(ASKED.redirect_uri, ASKED.state, None)
    assert count(sessions, AssistantRequest) == 0


def test_no_code_exists_before_an_approval(sessions: sessionmaker[Session]) -> None:
    stored(sessions)
    with sessions() as session:
        [request] = session.scalars(select(AssistantRequest)).all()
    assert (request.code_digest, request.account_id) == (None, None)


def test_what_one_account_approved_is_out_of_reach_of_another(
    sessions: sessionmaker[Session], account: int
) -> None:
    with sessions.begin() as session:
        other = add_account(session, "user-2")
    handle = stored(sessions)
    decided = decide(sessions, account, handle)
    assert decided is not None and decided.code is not None
    assert decide(sessions, other, handle) is None
    assert decide(sessions, other, handle, approve=False) is None
    with sessions.begin() as session:
        assert look_up_request(session, handle, NOW) is None
        end_all_sessions(session, other)
    issued = redeem(sessions, decided.code.get_secret_value())
    assert isinstance(issued, Issued) and issued.access.account_id == account
    with sessions() as session:
        assert newest_grants(session, other, 10, None, NOW) == []


def test_the_answer_goes_to_the_stored_address_with_the_issuer() -> None:
    there = "https://assistant.test/callback?tenant=1"
    approved = redirect_address(Decided(there, "s t", None), "https://ninety.test")
    assert approved == (
        "https://assistant.test/callback?tenant=1&error=access_denied&state=s+t"
        "&iss=https%3A%2F%2Fninety.test"
    )
    assert "state" not in redirect_address(Decided(there, None, None), "https://ninety.test")


@pytest.mark.parametrize(
    ("host", "loopback"),
    [
        *[(host, True) for host in ("127.0.0.1", "127.8.8.8", "::1", "localhost")],
        *[(host, False) for host in ("assistant.test", "10.0.0.1", "localhost.assistant.test")],
    ],
)
def test_an_address_on_the_users_own_device_is_told_apart(host: str, loopback: bool) -> None:
    assert is_loopback(host) is loopback


# Where a token works


def test_a_token_for_mcp_is_nobodys_session_at_the_rest_api(
    sessions: sessionmaker[Session], account: int
) -> None:
    token = connected(sessions, account)
    with sessions() as session:
        assert find_access(session, token, RESOURCE, NOW) is not None
        assert find_session(session, token, NOW) is None


@pytest.mark.parametrize("kind", ["user", "assistant"])
def test_a_session_without_a_grant_is_nobody_at_mcp(
    sessions: sessionmaker[Session], account: int, kind: str
) -> None:
    token = user_token(sessions, account, kind)
    with sessions() as session:
        assert find_session(session, token, datetime.now(NOW.tzinfo)) is not None
        assert find_access(session, token, RESOURCE, datetime.now(NOW.tzinfo)) is None


def test_a_token_is_nobodys_at_another_resource(
    sessions: sessionmaker[Session], account: int
) -> None:
    token = connected(sessions, account)
    with sessions() as session:
        assert find_access(session, token, "https://ninety.test/other", NOW) is None
        assert find_access(session, "made-up", RESOURCE, NOW) is None


def test_access_ends_30_days_after_the_approval(
    sessions: sessionmaker[Session], account: int
) -> None:
    token, late = connected(sessions, account), NOW + timedelta(days=30)
    with sessions() as session:
        assert find_access(session, token, RESOURCE, late - SECOND) is not None
        assert find_access(session, token, RESOURCE, late) is None
        assert len(newest_grants(session, account, 10, None, late - SECOND)) == 1
        assert newest_grants(session, account, 10, None, late) == []


def test_only_an_assistants_session_can_be_bound_to_a_grant(
    sessions: sessionmaker[Session], account: int
) -> None:
    connected(sessions, account)
    with pytest.raises(IntegrityError, match="grant_of_an_assistant"), sessions.begin() as session:
        session.execute(text("UPDATE sessions SET kind = 'user'"))


def test_no_request_is_stored_for_the_scope_that_is_not_granted_yet(
    sessions: sessionmaker[Session],
) -> None:
    for scopes in (("ninety:read", "ninety:write"), ("made-up",), ()):
        with pytest.raises(IntegrityError, match="granted_scopes"):
            stored(sessions, replace(ASKED, scopes=scopes))


def test_a_broader_scope_is_stored_with_the_narrower_it_includes(
    sessions: sessionmaker[Session], account: int
) -> None:
    for asked, kept in (
        (("ninety:propose",), ["ninety:read", "ninety:propose"]),
        (("ninety:propose", "ninety:read"), ["ninety:propose", "ninety:read"]),
        (("ninety:read",), ["ninety:read"]),
    ):
        handle = stored(sessions, replace(ASKED, scopes=asked))
        with sessions() as session:
            shown = look_up_request(session, handle, NOW)
            assert shown is not None and shown.scopes == kept


def test_no_grant_carries_the_scope_that_is_not_granted_yet(
    sessions: sessionmaker[Session], account: int
) -> None:
    connected(sessions, account)
    for scopes in ("ARRAY['ninety:write']", "ARRAY[]::varchar[]"):
        with pytest.raises(IntegrityError, match="granted_scopes"), sessions.begin() as session:
            session.execute(text(f"UPDATE assistant_grants SET scopes = {scopes}"))


@pytest.mark.parametrize(
    ("change", "constraint"),
    [
        ("handle_digest = NULL", "handle_or_code"),
        ("handle_digest = NULL, code_digest = 'c'", "code_with_account"),
        ("account_id = (SELECT id FROM accounts)", "code_with_account"),
    ],
)
def test_a_request_has_a_handle_or_a_code_and_a_code_only_with_its_account(
    sessions: sessionmaker[Session], account: int, change: str, constraint: str
) -> None:
    stored(sessions)
    with pytest.raises(IntegrityError, match=constraint), sessions.begin() as session:
        session.execute(text(f"UPDATE assistant_requests SET {change}"))


@pytest.mark.parametrize(
    "name",
    [
        name
        for name, (*_, one) in OPERATIONS.items()
        # An operation that is not served yet has no session to refuse.
        if one.get("security") and name not in read_list(NOT_IMPLEMENTED_YET)
    ],
)
def test_a_token_for_mcp_is_signed_out_at_every_operation_of_the_rest_api(
    client: TestClient, sessions: sessionmaker[Session], account: int, name: str
) -> None:
    method, path, _ = OPERATIONS[name]
    today = datetime.now(NOW.tzinfo)
    token = connected(sessions, account, now=today)
    with sessions() as session:
        assert find_access(session, token, RESOURCE, today) is not None
    address = path.replace("{", "").replace("}", "")
    refused = client.request(method, address, json={}, headers=bearer(token))
    assert (refused.status_code, refused.json()["codes"]) == (401, ["unauthorized"])


# What a consent screen can be given


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("client_name", ""),
        ("client_name", "n" * 61),
        ("client_name", "Two\nlines"),
        ("client_name", "Bell\x07"),
        ("client_name", "Turned \u202eround"),
        ("client_name", "Hidden\u200bbreak"),
        ("client_name", "Line\u2028separator"),
        ("redirect_uri", "https://assistant.test/" + "c" * 490),
        ("redirect_uri", "https://Assistant.test/callback"),
        ("redirect_uri", "https://assistant.test\u0131/callback"),
        ("redirect_uri", "/callback"),
        ("client_id", "https://ASSISTANT.test/oauth/client.json"),
        ("client_id", "https://ässistant.test/oauth/client.json"),
        ("client_id", "https://" + "a" * 254 + "/client.json"),
    ],
)
def test_what_a_consent_screen_cannot_show_as_it_is_is_refused_and_never_cut(
    sessions: sessionmaker[Session], field: str, value: str
) -> None:
    changed: dict[str, Any] = {field: value}
    with pytest.raises(NotShowable, match=field):
        stored(sessions, replace(ASKED, **changed))
    assert count(sessions, AssistantRequest) == 0


def test_what_fits_the_contract_is_stored_as_it_came(sessions: sessionmaker[Session]) -> None:
    asked = replace(
        ASKED,
        client_name="Ässistent 助手 " + "n" * 47,
        client_id="https://xn--ssistant-0za.test/" + "c" * 600,
        redirect_uri="http://127.0.0.1:49152/" + "c" * 489,
    )
    assert (len(asked.client_name), len(asked.redirect_uri)) == (60, 512)
    handle = stored(sessions, asked)
    with sessions() as session:
        found = look_up_request(session, handle, NOW)
        assert found is not None
        kept = (found.client_name, found.client_id, found.redirect_uri)
    assert kept == (asked.client_name, asked.client_id, asked.redirect_uri)


# Ending it


def test_ending_one_assistant_ends_its_token_and_no_other(
    sessions: sessionmaker[Session], account: int
) -> None:
    first, second = connected(sessions, account), connected(sessions, account)
    user = user_token(sessions, account)
    with sessions.begin() as session:
        [newer, older] = newest_grants(session, account, 10, None, NOW)
        kept = newer.id
        assert kept > older.id
        end_grant(session, older)
    with sessions() as session:
        assert find_access(session, first, RESOURCE, NOW) is None
        assert find_access(session, second, RESOURCE, NOW) is not None
        assert find_session(session, user, datetime.now(NOW.tzinfo)) is not None
        assert [one.id for one in newest_grants(session, account, 10, None, NOW)] == [kept]
        assert newest_grants(session, account, 10, kept, NOW) == []


def test_signing_out_everywhere_ends_every_grant_and_every_approval(
    sessions: sessionmaker[Session], account: int
) -> None:
    with sessions.begin() as session:
        other = add_account(session, "user-2")
    token, code = connected(sessions, account), approved(sessions, account)
    theirs, their_code, waiting = (
        connected(sessions, other),
        approved(sessions, other),
        stored(sessions),
    )
    with sessions.begin() as session:
        end_all_sessions(session, account)
    assert redeem(sessions, code) is Refused.INVALID_GRANT
    with sessions() as session:
        assert find_access(session, token, RESOURCE, NOW) is None
        assert find_access(session, theirs, RESOURCE, NOW) is not None
        assert look_up_request(session, waiting, NOW) is not None
        assert session.scalars(select(AssistantGrant.account_id)).all() == [other]
    assert isinstance(redeem(sessions, their_code), Issued)


def test_a_code_exchanged_while_the_user_signs_out_everywhere_gives_no_access(
    sessions: sessionmaker[Session], account: int, database: Engine
) -> None:
    code = approved(sessions, account)

    def sign_out() -> None:
        with sessions.begin() as session:
            end_all_sessions(session, account)

    with ThreadPoolExecutor(1) as threads, sessions.begin() as session:
        issued = redeem_code(
            session,
            NOW,
            code=code,
            verifier=VERIFIER,
            client_id=ASKED.client_id,
            redirect_uri=ASKED.redirect_uri,
            resource=None,
        )
        assert isinstance(issued, Issued)
        signing_out = threads.submit(sign_out)
        wait_for_a_blocked_query(database)
        session.commit()
        signing_out.result(5)
    assert count(sessions, AssistantGrant) == count(sessions, AccountSession) == 0


def test_the_clean_up_deletes_what_has_expired(
    sessions: sessionmaker[Session], account: int
) -> None:
    connected(sessions, account)
    approved(sessions, account)
    stored(sessions)
    assert {delete_expired_requests, delete_expired_grants} <= set(clean_up.STEPS)
    for now, left in ((NOW + 59 * SECOND, (2, 1)), (NOW + 60 * SECOND, (1, 1))):
        with sessions.begin() as session:
            delete_expired_requests(session, now)
            delete_expired_grants(session, now)
        assert (count(sessions, AssistantRequest), count(sessions, AssistantGrant)) == left
    with sessions.begin() as session:
        delete_expired_requests(session, NOW + timedelta(minutes=10))
        delete_expired_grants(session, NOW + timedelta(days=30) - SECOND)
    assert (count(sessions, AssistantRequest), count(sessions, AssistantGrant)) == (0, 1)
    with sessions.begin() as session:
        delete_expired_grants(session, NOW + timedelta(days=30))
    assert count(sessions, AssistantGrant) == count(sessions, AccountSession) == 0


# What is kept and what is said


def test_the_database_holds_digests_and_the_log_holds_no_secret(
    sessions: sessionmaker[Session], account: int, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    waiting, handle = stored(sessions), stored(sessions)
    decided = decide(sessions, account, handle)
    assert decided is not None and decided.code is not None
    unspent, code = approved(sessions, account), decided.code.get_secret_value()
    assert decide(sessions, account, stored(sessions), approve=False) is not None
    assert redeem(sessions, approved(sessions, account), verifier="marker-wrong-verifier")
    issued = redeem(sessions, code)
    assert isinstance(issued, Issued)
    token = issued.token.get_secret_value()
    with sessions() as session:
        kept = " ".join(
            row
            for table in TABLES
            for row in session.scalars(text(f"SELECT t::text FROM {table} t"))
        )
        grant_id = session.scalars(select(AssistantGrant.id)).one()
    secrets = (waiting, handle, unspent, code, token, VERIFIER, "marker-wrong-verifier")
    for secret in secrets:
        assert secret not in kept
        assert digest(secret).hex() not in caplog.text
    for value in (*secrets, ASKED.state, ASKED.redirect_uri, ASKED.client_id):
        assert value is not None and value not in caplog.text
    assert digest(waiting).hex() in kept and digest(unspent).hex() in kept
    assert digest(token).hex() in kept
    assert f"Account {account} approved an assistant of assistant.test" in caplog.text
    assert f"Account {account} refused an assistant of assistant.test" in caplog.text
    connected_line = f"Grant {grant_id} of account {account}: an assistant of assistant.test"
    assert connected_line in caplog.text
