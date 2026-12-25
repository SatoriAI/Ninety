"""The four operations of connecting an assistant, as a client meets them."""

import re
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from server.api.deps import admit_transaction
from server.api.errors import CodedError
from server.api.routes.programs import MAX_BODY_BYTES
from server.domain.accounts import assistant_requests
from server.domain.accounts.assistant_grants import Issued, find_access
from server.domain.accounts.assistant_requests import Decided, look_up_request
from server.domain.accounts.locking import AccountGone
from server.domain.accounts.models import AssistantGrant, AssistantRequest
from server.domain.accounts.sessions import SESSION_LIFETIME, end_all_sessions
from server.tests.accounts import NOW, add_account
from server.tests.test_assistants import (
    ASKED,
    RESOURCE,
    account,
    bearer,
    connected,
    count,
    nothing_left,
    redeem,
    stored,
    user_token,
)

__all__ = ["account", "nothing_left"]

LOOKUP = "/api/v1/assistant-requests/lookup"
DECISION = "/api/v1/assistant-requests/decision"
ASSISTANTS = "/api/v1/assistants"
SETTINGS = "/api/v1/settings"


@pytest.fixture
def signed_in(sessions: sessionmaker[Session], account: int) -> dict[str, str]:
    return bearer(user_token(sessions, account))


def test_the_consent_screen_is_told_what_is_asked_and_by_whom(
    client: TestClient, sessions: sessionmaker[Session], signed_in: dict[str, str]
) -> None:
    handle = stored(sessions, now=datetime.now(NOW.tzinfo))
    for _ in range(2):
        found = client.post(LOOKUP, json={"request": handle}, headers=signed_in)
        assert found.status_code == 200
        assert found.headers["cache-control"] == "no-store"
        shown = found.json()
        assert datetime.fromisoformat(shown.pop("expires_at")) > datetime.now(NOW.tzinfo)
        assert shown == {
            "client_name": "An assistant",
            "client_host": "assistant.test",
            "redirect_host": "assistant.test",
            "redirect_uri": "https://assistant.test/callback",
            "loopback": False,
            "scopes": ["ninety:read", "ninety:propose"],
        }
    assert "marker-state" not in found.text and ASKED.code_challenge not in found.text


def test_a_program_on_the_users_device_is_announced(
    client: TestClient, sessions: sessionmaker[Session], signed_in: dict[str, str]
) -> None:
    local = replace(ASKED, redirect_uri="http://127.0.0.1:49152/callback")
    handle = stored(sessions, local, datetime.now(NOW.tzinfo))
    shown = client.post(LOOKUP, json={"request": handle}, headers=signed_in).json()
    assert (shown["redirect_host"], shown["loopback"]) == ("127.0.0.1", True)
    # Who asks is told apart from where the answer goes.
    assert shown["client_host"] == "assistant.test"


@pytest.mark.parametrize("approve", ["true", "yes", "on", 1, 1.0, "false", 0, None, [True]])
def test_only_a_json_boolean_decides(
    client: TestClient, sessions: sessionmaker[Session], signed_in: dict[str, str], approve: object
) -> None:
    today = datetime.now(NOW.tzinfo)
    handle = stored(sessions, now=today)
    refused = client.post(DECISION, json={"request": handle, "approve": approve}, headers=signed_in)
    assert (refused.status_code, sorted(refused.json()["fields"])) == (422, ["approve"])
    with sessions() as session:
        assert look_up_request(session, handle, today) is not None


def test_the_list_has_no_access_that_has_ended_and_says_since_when_the_rest_is_there(
    client: TestClient, sessions: sessionmaker[Session], account: int, signed_in: dict[str, str]
) -> None:
    today = datetime.now(NOW.tzinfo)
    connected(sessions, account, replace(ASKED, client_name="Ended"), today - SESSION_LIFETIME)
    connected(sessions, account, replace(ASKED, client_name="Current"), today)
    [listed] = client.get(ASSISTANTS, headers=signed_in).json()["items"]
    assert listed["client_name"] == "Current"
    assert datetime.fromisoformat(listed["created_at"]) == today
    assert datetime.fromisoformat(listed["expires_at"]) == today + SESSION_LIFETIME


def test_an_approval_sends_the_browser_back_with_a_code_that_becomes_the_assistant(
    app: FastAPI, client: TestClient, sessions: sessionmaker[Session], signed_in: dict[str, str]
) -> None:
    now = datetime.now(NOW.tzinfo)
    handle = stored(sessions, now=now)
    sent = {"request": handle, "approve": True}
    approved = client.post(DECISION, json=sent, headers=signed_in)
    assert approved.status_code == 200
    there = urlsplit(approved.json()["redirect_to"])
    assert there._replace(query="").geturl() == ASKED.redirect_uri
    answer = parse_qs(there.query)
    assert answer.keys() == {"code", "state", "iss"}
    assert (answer["state"], answer["iss"]) == (["marker-state"], [app.state.settings.public_url])
    assert client.get(ASSISTANTS, headers=signed_in).json()["items"] == []
    for again in (DECISION, LOOKUP):
        assert client.post(again, json=sent, headers=signed_in).status_code == 404
    assert isinstance(redeem(sessions, answer["code"][0], now), Issued)
    [listed] = client.get(ASSISTANTS, headers=signed_in).json()["items"]
    assert (listed["client_name"], listed["client_host"]) == ("An assistant", "assistant.test")
    assert listed["scopes"] == ["ninety:read", "ninety:propose"]


def test_a_refusal_sends_the_browser_back_with_access_denied(
    app: FastAPI, client: TestClient, sessions: sessionmaker[Session], signed_in: dict[str, str]
) -> None:
    sent = {"request": stored(sessions, now=datetime.now(NOW.tzinfo)), "approve": False}
    refused = client.post(DECISION, json=sent, headers=signed_in)
    assert parse_qs(urlsplit(refused.json()["redirect_to"]).query) == {
        "error": ["access_denied"],
        "state": ["marker-state"],
        "iss": [app.state.settings.public_url],
    }
    assert client.post(DECISION, json=sent, headers=signed_in).status_code == 404
    assert count(sessions, AssistantRequest) == 0


@pytest.mark.parametrize("path", [LOOKUP, DECISION])
def test_a_handle_that_is_unknown_expired_or_decided_is_answered_alike(
    client: TestClient, sessions: sessionmaker[Session], signed_in: dict[str, str], path: str
) -> None:
    today = datetime.now(NOW.tzinfo)
    decided = stored(sessions, now=today)
    assert client.post(DECISION, json={"request": decided, "approve": True}, headers=signed_in)
    handles = ("h" * 43, stored(sessions, now=today - timedelta(minutes=10)), decided)
    answers = [
        client.post(path, json={"request": handle, "approve": True}, headers=signed_in)
        for handle in handles
    ]
    assert {answer.status_code for answer in answers} == {404}
    assert len({answer.content for answer in answers}) == 1
    assert answers[0].json()["codes"] == ["not_found"]


def test_a_decision_whose_session_ended_meanwhile_is_the_same_404(
    client: TestClient,
    sessions: sessionmaker[Session],
    account: int,
    signed_in: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    decide = assistant_requests.decide_request

    def signed_out_first(session: Session, *asked: Any) -> Decided | None:
        with sessions.begin() as elsewhere:
            end_all_sessions(elsewhere, account)
        return decide(session, *asked)

    today = datetime.now(NOW.tzinfo)
    unknown = client.post(DECISION, json={"request": "h" * 43, "approve": True}, headers=signed_in)
    monkeypatch.setattr(assistant_requests, "decide_request", signed_out_first)
    sent = {"request": stored(sessions, now=today), "approve": True}
    refused = client.post(DECISION, json=sent, headers=signed_in)
    assert (refused.status_code, refused.content) == (404, unknown.content)
    assert count(sessions, AssistantRequest) == 1 and count(sessions, AssistantGrant) == 0


def test_a_decision_for_an_account_removed_meanwhile_is_answered_as_signed_out(
    client: TestClient,
    sessions: sessionmaker[Session],
    signed_in: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def gone(*_: object) -> None:
        raise AccountGone

    monkeypatch.setattr(assistant_requests, "decide_request", gone)
    sent = {"request": stored(sessions, now=datetime.now(NOW.tzinfo)), "approve": True}
    refused = client.post(DECISION, json=sent, headers=signed_in)
    assert (refused.status_code, refused.json()["codes"]) == (401, ["unauthorized"])


@pytest.mark.parametrize("path", [LOOKUP, DECISION])
def test_a_handle_that_is_unknown_or_malformed_is_refused(
    client: TestClient, signed_in: dict[str, str], path: str
) -> None:
    unknown = client.post(path, json={"request": "h" * 43, "approve": True}, headers=signed_in)
    assert (unknown.status_code, unknown.json()["codes"]) == (404, ["not_found"])
    malformed = client.post(path, json={"request": "h" * 44, "approve": True}, headers=signed_in)
    assert (malformed.status_code, malformed.json()["codes"]) == (422, ["invalid_request"])


@pytest.mark.parametrize(
    ("method", "path"),
    [("POST", LOOKUP), ("POST", DECISION), ("GET", ASSISTANTS), ("DELETE", f"{ASSISTANTS}/1")],
)
def test_an_assistant_can_call_none_of_the_four(
    client: TestClient, sessions: sessionmaker[Session], account: int, method: str, path: str
) -> None:
    handle = stored(sessions, now=datetime.now(NOW.tzinfo))
    headers = bearer(user_token(sessions, account, "assistant"))
    refused = client.request(
        method, path, json={"request": handle, "approve": True}, headers=headers
    )
    assert (refused.status_code, refused.json()["codes"]) == (403, ["assistant_not_allowed"])
    assert refused.request.method == method
    with sessions() as session:
        assert look_up_request(session, handle, datetime.now(NOW.tzinfo)) is not None


def test_the_list_is_the_users_own_newest_first_in_pages(
    client: TestClient, sessions: sessionmaker[Session], account: int, signed_in: dict[str, str]
) -> None:
    with sessions.begin() as session:
        other = add_account(session, "user-2")
    connected(sessions, other)
    for name in ("First", "Second", "Third"):
        connected(sessions, account, replace(ASKED, client_name=name))
    with sessions.begin() as session:
        session.execute(text("UPDATE assistant_grants SET expires_at = now() + interval '1 day'"))
    first = client.get(ASSISTANTS, params={"limit": 2}, headers=signed_in).json()
    assert [item["client_name"] for item in first["items"]] == ["Third", "Second"]
    rest = client.get(ASSISTANTS, params={"cursor": first["next_cursor"]}, headers=signed_in)
    assert [item["client_name"] for item in rest.json()["items"]] == ["First"]
    assert rest.json()["next_cursor"] is None
    wrong = client.get(ASSISTANTS, params={"cursor": "x"}, headers=signed_in)
    assert (wrong.status_code, sorted(wrong.json()["fields"])) == (422, ["cursor"])


def test_a_user_ends_an_assistant_of_their_own_and_nobody_elses(
    client: TestClient, sessions: sessionmaker[Session], account: int, signed_in: dict[str, str]
) -> None:
    with sessions.begin() as session:
        other = add_account(session, "user-2")
    theirs, mine = connected(sessions, other), connected(sessions, account)
    with sessions() as session:
        ids = dict(session.execute(select(AssistantGrant.account_id, AssistantGrant.id)).all())
    for missing in (ids[other], "0", "x"):
        refused = client.delete(f"{ASSISTANTS}/{missing}", headers=signed_in)
        assert (refused.status_code, refused.json()["codes"]) == (404, ["not_found"])
    assert client.delete(f"{ASSISTANTS}/{ids[account]}", headers=signed_in).status_code == 204
    assert client.delete(f"{ASSISTANTS}/{ids[account]}", headers=signed_in).status_code == 404
    with sessions() as session:
        assert find_access(session, mine, RESOURCE, NOW) is None
        assert find_access(session, theirs, RESOURCE, NOW) is not None


def test_no_answer_of_the_four_is_kept_by_a_cache(
    client: TestClient, sessions: sessionmaker[Session], account: int, signed_in: dict[str, str]
) -> None:
    today = datetime.now(NOW.tzinfo)
    connected(sessions, account, now=today)
    with sessions() as session:
        grant = session.scalars(select(AssistantGrant.id)).one()
    sent = {"request": stored(sessions, now=today), "approve": True}
    answers = [
        client.post(LOOKUP, json=sent, headers=signed_in),
        client.post(DECISION, json=sent, headers=signed_in),
        client.get(ASSISTANTS, headers=signed_in),
        client.delete(f"{ASSISTANTS}/{grant}", headers=signed_in),
    ]
    assert [answer.status_code for answer in answers] == [200, 200, 200, 204]
    assert [answer.headers["cache-control"] for answer in answers] == ["no-store"] * 4


FOUR = [("POST", LOOKUP), ("POST", DECISION), ("GET", ASSISTANTS), ("DELETE", f"{ASSISTANTS}/1")]


@pytest.mark.parametrize(("method", "path"), [*FOUR, ("GET", SETTINGS), ("PUT", SETTINGS)])
def test_no_error_of_the_four_or_of_the_settings_is_kept_by_a_cache(
    app: FastAPI,
    client: TestClient,
    sessions: sessionmaker[Session],
    account: int,
    signed_in: dict[str, str],
    method: str,
    path: str,
) -> None:
    def refuse_all() -> None:
        raise CodedError(429, "Too many requests at once.", "rate_limited", {"Retry-After": "1"})

    def ask(headers: dict[str, str], address: str = path, **sent: Any) -> int:
        answer = client.request(method, address, headers=headers, **sent)
        assert answer.headers.get_list("cache-control") == ["no-store"]
        return answer.status_code

    good: dict[str, Any] = {"request": "h" * 43, "approve": True}
    if path == SETTINGS:
        good = {"automatic": False, "mcp_writes": False, "paused": False}
    assistant = bearer(user_token(sessions, account, "assistant"))
    statuses = {ask({}, json=good)}
    if (method, path) != ("GET", SETTINGS):
        statuses.add(ask(assistant, json=good))
    if path in (LOOKUP, DECISION) or method == "DELETE":
        statuses.add(ask(signed_in, json=good))
    if method in ("POST", "PUT"):
        statuses.add(ask(signed_in, json={}))
        statuses.add(ask(signed_in, json={"more": "x" * MAX_BODY_BYTES}))
    if path == ASSISTANTS:
        statuses.add(ask(signed_in, f"{path}?cursor=x"))
    app.dependency_overrides[admit_transaction] = refuse_all
    statuses.add(ask(signed_in, json=good))
    # Each one the contract names.
    route = "/api/v1/assistants/{assistant_id}" if method == "DELETE" else path
    said = app.openapi()["paths"][route][method.lower()]["description"]
    assert statuses == {int(status) for status in re.findall(r"\b(4\d\d)\s+`", said)}
