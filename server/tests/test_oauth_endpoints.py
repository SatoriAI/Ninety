"""The OAuth endpoints an assistant connects through: metadata, authorization and token."""

import asyncio
import json
import logging
import ssl
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit
from uuid import uuid4

import httpx2
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from server.api import client_documents
from server.api.app import create_app
from server.api.deps import open_session
from server.api.rate_limit import REQUESTS_PER_WINDOW
from server.api.routes.oauth import (
    AUTHORIZE_PATH,
    METADATA_PATH,
    NO_DOCUMENT,
    NOT_A_CLIENT,
    NOT_ITS_ADDRESS,
    TOKEN_PATH,
    read_authorization_request,
    read_token_request,
)
from server.api.routes.programs import MAX_BODY_BYTES
from server.config.settings import Settings
from server.domain.accounts.assistant_grants import find_access
from server.domain.accounts.assistant_requests import look_up_request
from server.domain.accounts.models import Account, AssistantRequest
from server.domain.accounts.signing_in import challenge_of
from server.tests.accounts import add_account, add_token
from server.tests.assistant_host import CLIENT_ID, HOST, REDIRECT, Assistant
from server.tests.assistant_host import assistant as assistant

LOOKUP = "/api/v1/assistant-requests/lookup"
DECISION = "/api/v1/assistant-requests/decision"
VERIFIER = "marker-verifier-" + "v" * 27
STATE = "marker-state"
FORM = "application/x-www-form-urlencoded"


@pytest.fixture(autouse=True)
def nothing_left(database: Engine) -> Iterator[None]:
    yield
    with Session(database) as session, session.begin():
        # A request that nobody approved belongs to no account and does not go with one.
        session.execute(delete(AssistantRequest))
        session.execute(delete(Account))


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("MCP_CLIENT_HOSTS", f"elsewhere-listed.test,{HOST}")
    return TestClient(create_app(), raise_server_exceptions=False, follow_redirects=False)


def settings_of(client: TestClient) -> Settings:
    settings: Settings = client.app.state.settings  # type: ignore[attr-defined]
    return settings


def authorize(client: TestClient, *more: tuple[str, str], **changed: str | None) -> httpx2.Response:
    asked = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT,
        "code_challenge": challenge_of(VERIFIER),
        "code_challenge_method": "S256",
        "state": STATE,
        "scope": "ninety:read ninety:propose",
    } | changed
    sent = [(name, value) for name, value in asked.items() if value is not None]
    return client.get(f"{AUTHORIZE_PATH}?{urlencode([*sent, *more])}")


def handle_of(client: TestClient, response: httpx2.Response) -> str:
    """The handle, from the one place it is in: the fragment of the address of the consent."""
    there = urlsplit(response.headers["location"])
    origin = f"{there.scheme}://{there.netloc}"
    assert (response.status_code, origin, there.path) == (
        303,
        settings_of(client).public_url,
        "/connect",
    )
    assert there.query == "" and response.text == ""
    assert (response.headers["cache-control"], response.headers["referrer-policy"]) == (
        "no-store",
        "no-referrer",
    )
    (name, handle), *more = parse_qsl(there.fragment)
    assert (name, more) == ("request", [])
    return handle


def signed_in(sessions: sessionmaker[Session]) -> dict[str, str]:
    with sessions.begin() as session:
        return {"authorization": f"Bearer {add_token(session, add_account(session, uuid4().hex))}"}


def decided(
    client: TestClient, sessions: sessionmaker[Session], handle: str, approve: bool = True
) -> dict[str, str]:
    """The user's decision, through the REST operation, and the answer in the address it gives to
    send the browser to."""
    user = signed_in(sessions)
    decision = client.post(DECISION, json={"request": handle, "approve": approve}, headers=user)
    assert decision.status_code == 200
    there = decision.json()["redirect_to"]
    assert there.startswith(f"{REDIRECT}?")
    return dict(parse_qsl(urlsplit(there).query))


def exchange(client: TestClient, code: str, **changed: str | None) -> httpx2.Response:
    asked = {
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": VERIFIER,
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT,
    } | changed
    sent = {name: value for name, value in asked.items() if value is not None}
    return client.post(TOKEN_PATH, data=sent)


def approved_code(client: TestClient, sessions: sessionmaker[Session]) -> str:
    return decided(client, sessions, handle_of(client, authorize(client)))["code"]


def stored(database: Engine) -> int:
    with Session(database) as session:
        return session.scalar(select(func.count()).select_from(AssistantRequest)) or 0


def is_page(response: httpx2.Response, sentence: str, database: Engine) -> bool:
    """A refusal shown to the person, which sends the browser nowhere and stores nothing."""
    plain = response.headers["content-type"].startswith("text/plain")
    nowhere = "location" not in response.headers and stored(database) == 0
    assert response.headers["referrer-policy"] == "no-referrer"
    return (response.status_code, response.text, plain, nowhere) == (400, sentence, True, True)


def redirected(client: TestClient, response: httpx2.Response, database: Engine) -> dict[str, str]:
    """A refusal sent to the assistant, at the address it asked for, with whose answer it is."""
    there = response.headers["location"]
    assert (response.status_code, stored(database)) == (303, 0)
    assert there.startswith(f"{REDIRECT}?")
    assert (response.headers["cache-control"], response.headers["referrer-policy"]) == (
        "no-store",
        "no-referrer",
    )
    answer = dict(parse_qsl(urlsplit(there).query, keep_blank_values=True))
    assert answer.pop("iss") == settings_of(client).issuer
    assert answer.pop("error_description").isascii()
    return answer


def test_the_metadata_names_the_issuer_the_endpoints_and_what_they_support(
    client: TestClient,
) -> None:
    origin = settings_of(client).public_url
    response = client.get(METADATA_PATH)
    assert response.status_code == 200
    assert response.json() == {
        "issuer": origin,
        "authorization_endpoint": f"{origin}/oauth/authorize",
        "token_endpoint": f"{origin}/oauth/token",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": ["ninety:read", "ninety:propose"],
        "client_id_metadata_document_supported": True,
        "authorization_response_iss_parameter_supported": True,
    }


@pytest.mark.usefixtures("deployment")
def test_the_issuer_of_a_deployment_is_its_public_url_without_a_slash() -> None:
    settings = Settings()
    assert (settings.issuer, settings.mcp_resource) == (
        "https://ninety.test",
        "https://ninety.test/mcp",
    )


def test_the_endpoints_are_not_part_of_the_rest_contract(client: TestClient) -> None:
    paths = client.app.openapi()["paths"]  # type: ignore[attr-defined]
    assert not {METADATA_PATH, AUTHORIZE_PATH, TOKEN_PATH} & paths.keys()


def test_what_a_request_sends_is_read_before_it_has_a_place_or_a_connection(
    client: TestClient,
) -> None:
    routes = {
        route.path: route.dependant
        for route in iter_route_contexts(client.app.routes)  # type: ignore[attr-defined]
        if route.path in (AUTHORIZE_PATH, TOKEN_PATH)
    }
    for path, reads in (
        (AUTHORIZE_PATH, read_authorization_request),
        (TOKEN_PATH, read_token_request),
    ):
        order = [dependency.call for dependency in routes[path].dependencies]
        assert order.index(reads) < order.index(open_session)


def test_an_assistant_connects_and_its_token_works_at_the_mcp_resource_only(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    settings = settings_of(client)
    handle = handle_of(client, authorize(client, resource=settings.mcp_resource))
    shown = client.post(LOOKUP, json={"request": handle}, headers=signed_in(sessions)).json()
    assert datetime.fromisoformat(shown.pop("expires_at")) > datetime.now(UTC)
    assert shown == {
        "client_name": "An assistant",
        "client_host": HOST,
        "redirect_host": HOST,
        "redirect_uri": REDIRECT,
        "loopback": False,
        "scopes": ["ninety:read", "ninety:propose"],
    }
    answer = decided(client, sessions, handle)
    assert answer.keys() == {"code", "state", "iss"}
    assert (answer["state"], answer["iss"]) == (STATE, settings.issuer)
    response = exchange(client, answer["code"], resource=settings.mcp_resource)
    assert (response.status_code, response.headers["cache-control"]) == (200, "no-store")
    assert response.headers["pragma"] == "no-cache"
    issued = response.json()
    assert issued.keys() == {"access_token", "token_type", "expires_in", "scope"}
    assert (issued["token_type"], issued["scope"]) == ("Bearer", "ninety:read ninety:propose")
    month = 30 * 24 * 60 * 60
    assert month - 60 < issued["expires_in"] <= month
    with sessions.begin() as session:
        access = find_access(
            session, issued["access_token"], settings.mcp_resource, datetime.now(UTC)
        )
        assert access is not None and access.scopes == ("ninety:read", "ninety:propose")
    bearer = {"authorization": f"Bearer {issued['access_token']}"}
    assert client.get("/api/v1/session", headers=bearer).status_code == 401
    sent = {
        "host": HOST,
        "accept": "application/json",
        "user-agent": "Ninety",
        "connection": "close",
    }
    assert assistant.asked == [("/oauth/client.json", sent)]
    assert assistant.connected == [HOST]


def test_a_refusal_by_the_user_reaches_the_assistant_with_its_state_and_the_issuer(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    answer = decided(client, sessions, handle_of(client, authorize(client)), approve=False)
    assert answer == {
        "error": "access_denied",
        "state": STATE,
        "iss": settings_of(client).issuer,
    }


@pytest.mark.parametrize(
    ("scope", "granted"),
    [
        (None, ["ninety:read"]),
        ("ninety:read", ["ninety:read"]),
        ("ninety:propose", ["ninety:read", "ninety:propose"]),
        ("ninety:propose ninety:write made:up", ["ninety:read", "ninety:propose"]),
        ("ninety:write ninety:read", ["ninety:read"]),
    ],
)
def test_a_request_is_stored_with_the_scopes_that_exist_and_the_narrowest_without_any(
    client: TestClient,
    sessions: sessionmaker[Session],
    assistant: Assistant,
    scope: str | None,
    granted: list[str],
) -> None:
    handle = handle_of(client, authorize(client, scope=scope))
    with sessions.begin() as session:
        shown = look_up_request(session, handle, datetime.now(UTC))
        assert shown is not None
        assert (shown.scopes, shown.resource) == (granted, settings_of(client).mcp_resource)


@pytest.mark.parametrize(
    ("changed", "error"),
    [
        ({"response_type": "token"}, "unsupported_response_type"),
        ({"response_type": None}, "unsupported_response_type"),
        ({"code_challenge": None}, "invalid_request"),
        ({"code_challenge": "c" * 42}, "invalid_request"),
        ({"code_challenge_method": None}, "invalid_request"),
        ({"code_challenge_method": "plain"}, "invalid_request"),
        ({"scope": "ninety:write"}, "invalid_scope"),
        ({"scope": "made:up Ninety:Read"}, "invalid_scope"),
        ({"resource": "https://ninety.test/api/v1"}, "invalid_target"),
        ({"resource": "http://localhost:8081/mcp/"}, "invalid_target"),
    ],
)
def test_once_client_and_redirect_address_are_known_a_refusal_goes_to_the_assistant(
    client: TestClient,
    database: Engine,
    assistant: Assistant,
    changed: dict[str, str | None],
    error: str,
) -> None:
    answer = redirected(client, authorize(client, **changed), database)
    assert answer == {"error": error, "state": STATE}


def test_a_request_without_a_state_is_answered_without_one(
    client: TestClient, database: Engine, assistant: Assistant
) -> None:
    refused = authorize(client, state=None, response_type="token")
    assert redirected(client, refused, database) == {"error": "unsupported_response_type"}


@pytest.mark.parametrize("state", ["s" * 513, "null\x00inside", "st\u00e9"])
def test_a_state_that_cannot_be_stored_is_refused_and_not_sent_back(
    client: TestClient, database: Engine, assistant: Assistant, state: str
) -> None:
    assert redirected(client, authorize(client, state=state), database) == {
        "error": "invalid_request"
    }


@pytest.mark.parametrize("state", ["s" * 513, "s" * 4000, "null\x00inside", "line\nfeed"])
@pytest.mark.parametrize(
    "wrong",
    [{"response_type": "token"}, {"code_challenge_method": "plain"}, {"scope": "made:up"}],
)
def test_no_refusal_sends_back_a_state_that_would_not_be_stored(
    client: TestClient, database: Engine, assistant: Assistant, state: str, wrong: dict[str, str]
) -> None:
    refused = authorize(client, ("resource", "one"), ("resource", "two"), state=state, **wrong)
    assert redirected(client, refused, database) == {"error": "invalid_request"}
    assert redirected(client, authorize(client, state=state, **wrong), database) == {
        "error": "invalid_request"
    }


@pytest.mark.parametrize("path", [METADATA_PATH, AUTHORIZE_PATH, TOKEN_PATH])
@pytest.mark.parametrize("method", ["GET", "POST", "OPTIONS"])
def test_a_slash_more_is_no_such_path_and_never_a_redirect_to_the_host_that_was_named(
    client: TestClient, assistant: Assistant, path: str, method: str
) -> None:
    asked = urlsplit(str(authorize(client).request.url)).query
    headers = {"host": "elsewhere.test"}
    answer = client.request(method, f"{path}/?{asked}", headers=headers)
    assert (answer.status_code, answer.json()["codes"]) == (404, ["not_found"])
    assert "location" not in answer.headers


def test_a_parameter_sent_twice_is_refused_and_one_without_a_value_counts_as_not_sent(
    client: TestClient, database: Engine, assistant: Assistant
) -> None:
    twice = authorize(client, ("unknown", "u"), ("scope", "ninety:read"))
    assert redirected(client, twice, database) == {"error": "invalid_request", "state": STATE}
    ignored = [("scope", ""), ("unknown", "u"), ("unknown", "again"), ("resource", "")]
    handle_of(client, authorize(client, *ignored))


@pytest.mark.parametrize(
    "client_id",
    [
        None,
        "made-up",
        f"http://{HOST}/oauth/client.json",
        f"https://{HOST.upper()}/oauth/client.json",
        f"https://user@{HOST}/oauth/client.json",
        f"https://{HOST}/oauth/client.json#fragment",
        "https://elsewhere.test/oauth/client.json",
        f"https://{HOST}.elsewhere.test/oauth/client.json",
        f"https://sub.{HOST}/oauth/client.json",
        f"https://{HOST}",
        f"https://{HOST}/",
        f"https://{HOST}?v=2",
        f"https://{HOST}/?v=2",
        f"https://{HOST}/oauth/../oauth/client.json",
        f"https://{HOST}/oauth/./client.json",
        f"https://{HOST}/oauth/client.json/..",
        f"https://{HOST}/oauth/%2E%2e/oauth/client.json",
        f"https://{HOST}/oauth/.%2e/oauth/client.json",
        f"https://{HOST}:8443/oauth/client.json",
        f"https://{HOST}:443/oauth/client.json",
    ],
)
def test_a_client_that_is_not_on_a_listed_host_gets_a_page_and_its_host_is_never_asked(
    client: TestClient, database: Engine, assistant: Assistant, client_id: str | None
) -> None:
    assert is_page(authorize(client, client_id=client_id), NOT_A_CLIENT, database)
    assert assistant.connected == []


def test_a_client_id_sent_twice_gets_a_page(
    client: TestClient, database: Engine, assistant: Assistant
) -> None:
    assert is_page(authorize(client, ("client_id", CLIENT_ID)), NOT_A_CLIENT, database)


def test_without_listed_hosts_every_request_is_refused(
    monkeypatch: pytest.MonkeyPatch, database: Engine, assistant: Assistant
) -> None:
    monkeypatch.delenv("MCP_CLIENT_HOSTS", raising=False)
    unlisted = TestClient(create_app(), follow_redirects=False)
    assert settings_of(unlisted).mcp_client_hosts == frozenset()
    assert is_page(authorize(unlisted), NOT_A_CLIENT, database)
    assert assistant.connected == []


@pytest.mark.parametrize(
    "document",
    [
        {"client_id": "https://elsewhere.test/oauth/client.json"},
        {"client_id": f"{CLIENT_ID}/"},
        {"client_id": CLIENT_ID.replace("assistant", "Assistant")},
        {"client_id": None},
        {"client_name": None},
        {"client_name": ["An assistant"]},
        {"redirect_uris": None},
        {"redirect_uris": REDIRECT},
    ],
)
def test_a_document_that_is_another_clients_or_lacks_a_part_gets_a_page(
    client: TestClient, database: Engine, assistant: Assistant, document: dict[str, object]
) -> None:
    assistant.publish(**document)
    assert is_page(authorize(client), NO_DOCUMENT, database)


@pytest.mark.parametrize("body", [b"<html>An assistant</html>", b"[]", b'"text"', b"", b"\xff{}"])
def test_a_document_that_is_not_a_json_object_gets_a_page(
    client: TestClient, database: Engine, assistant: Assistant, body: bytes
) -> None:
    assistant.answer(CLIENT_ID, body)
    assert is_page(authorize(client), NO_DOCUMENT, database)


@pytest.mark.parametrize("status", [201, 301, 302, 307, 404, 500])
def test_only_a_200_is_a_document_and_a_redirect_is_never_followed(
    client: TestClient, database: Engine, assistant: Assistant, status: int
) -> None:
    usable = assistant.answers["/oauth/client.json"][2]
    assistant.answer(f"https://{HOST}/moved.json", usable)
    assistant.answer(CLIENT_ID, usable, status, {"Location": "/moved.json"})
    assert is_page(authorize(client), NO_DOCUMENT, database)
    assert [path for path, _ in assistant.asked] == ["/oauth/client.json"]


@pytest.mark.parametrize(
    "answer",
    [
        b"not http\r\n\r\n",
        b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nffff\r\n{}",
        b"HTTP/1.1 200 OK\r\nContent-Length: 400\r\n\r\n{}",
    ],
)
def test_an_answer_that_is_not_http_or_ends_early_gets_a_page(
    client: TestClient, database: Engine, assistant: Assistant, answer: bytes
) -> None:
    assistant.answer(CLIENT_ID, answer, status=0)
    assert is_page(authorize(client), NO_DOCUMENT, database)


def test_a_refusal_is_a_page_while_the_client_or_its_address_is_unknown_whatever_else_is_wrong(
    client: TestClient, database: Engine, assistant: Assistant
) -> None:
    wrong = {"response_type": "token", "code_challenge": None, "scope": "made:up"}
    unlisted = authorize(client, client_id="https://elsewhere.test/client.json", **wrong)
    assert is_page(unlisted, NOT_A_CLIENT, database)
    elsewhere = authorize(client, redirect_uri="https://elsewhere.test/callback", **wrong)
    assert is_page(elsewhere, NOT_ITS_ADDRESS, database)
    assert redirected(client, authorize(client, ("state", "again"), **wrong), database) == {
        "error": "invalid_request",
        "state": STATE,
    }


def padded_to(length: int) -> bytes:
    document = {"client_id": CLIENT_ID, "client_name": "An assistant", "redirect_uris": [REDIRECT]}
    empty = len(json.dumps(document | {"padding": ""}))
    return json.dumps(document | {"padding": "p" * (length - empty)}).encode()


def test_a_document_of_16_kib_is_read_and_one_byte_more_is_refused(
    client: TestClient, database: Engine, assistant: Assistant
) -> None:
    most = client_documents.MOST_DOCUMENT_BYTES
    assert most == 16 * 1024
    assistant.answer(CLIENT_ID, padded_to(most + 1))
    assert is_page(authorize(client), NO_DOCUMENT, database)
    assistant.answer(CLIENT_ID, padded_to(most))
    handle_of(client, authorize(client))


def test_no_more_of_an_endless_answer_is_read_than_a_document_can_be(
    client: TestClient, database: Engine, assistant: Assistant
) -> None:
    assistant.answer(CLIENT_ID, padded_to(4 * 1024 * 1024))
    assert is_page(authorize(client), NO_DOCUMENT, database)
    assert assistant.bytes_read == client_documents.MOST_ANSWER_BYTES + 1


def test_a_host_that_does_not_answer_in_time_is_not_waited_for(
    client: TestClient,
    database: Engine,
    assistant: Assistant,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert client_documents.TIMEOUT_SECONDS == 3
    monkeypatch.setattr(client_documents, "TIMEOUT_SECONDS", 0.1)
    assistant.seconds_before_answering = 0.5
    assert is_page(authorize(client), NO_DOCUMENT, database)
    assert f"request of {HOST} was refused: its document: no answer in time" in caplog.text


def test_a_host_that_cannot_be_reached_gets_a_page(
    client: TestClient, database: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def refuse(host: str) -> None:
        raise ConnectionRefusedError

    monkeypatch.setattr(client_documents, "open_stream", refuse)
    assert is_page(authorize(client), NO_DOCUMENT, database)


def test_a_document_is_asked_for_once_in_five_minutes_per_client(
    client: TestClient, assistant: Assistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = f"https://{HOST}/other.json"
    assistant.publish(other)
    for client_id in (CLIENT_ID, CLIENT_ID, other, other, CLIENT_ID):
        handle_of(client, authorize(client, client_id=client_id))
    assert [path for path, _ in assistant.asked] == ["/oauth/client.json", "/other.json"]
    assert client_documents.KEPT_SECONDS == 5 * 60
    kept = client.app.state.client_documents._kept  # type: ignore[attr-defined]
    kept[CLIENT_ID] = (0.0, kept[CLIENT_ID][1])
    handle_of(client, authorize(client))
    assert len(assistant.asked) == 3


def test_a_refused_document_is_not_kept_and_only_the_newest_usable_ones_are(
    client: TestClient, database: Engine, assistant: Assistant, monkeypatch: pytest.MonkeyPatch
) -> None:
    assistant.answer(CLIENT_ID, b"not yet")
    assert is_page(authorize(client), NO_DOCUMENT, database)
    assistant.publish()
    handle_of(client, authorize(client))
    monkeypatch.setattr(client_documents, "MOST_KEPT", 1)
    assistant.publish(f"https://{HOST}/other.json")
    handle_of(client, authorize(client, client_id=f"https://{HOST}/other.json"))
    assert client.app.state.client_documents._kept.keys() == {  # type: ignore[attr-defined]
        f"https://{HOST}/other.json"
    }


def test_the_document_is_asked_for_with_the_path_and_the_query_of_the_client_id(
    client: TestClient, assistant: Assistant
) -> None:
    for client_id in (f"https://{HOST}/client.json?v=2", f"https://{HOST}/a..b/.c/client.json"):
        assistant.publish(client_id)
        handle_of(client, authorize(client, client_id=client_id))
    assert [path for path, _ in assistant.asked] == ["/client.json?v=2", "/a..b/.c/client.json"]
    assert assistant.connected == [HOST, HOST]


@pytest.mark.parametrize(
    ("published", "asked"),
    [
        ([REDIRECT], None),
        ([REDIRECT], "https://elsewhere.test/callback"),
        ([REDIRECT], f"https://{HOST}/Callback"),
        ([REDIRECT], f"{REDIRECT}/"),
        ([REDIRECT], f"{REDIRECT}?x=1"),
        ([REDIRECT], f"https://{HOST}:8443/callback"),
        ([f"https://{HOST}:443/callback"], REDIRECT),
        ([REDIRECT.replace("assistant", "Assistant")], REDIRECT),
        ([f"{REDIRECT}/"], REDIRECT),
        ([], REDIRECT),
        ([f"{REDIRECT}?code=planted"], f"{REDIRECT}?code=planted"),
        ([f"{REDIRECT}#fragment"], f"{REDIRECT}#fragment"),
        ([f"http://{HOST}/callback"], f"http://{HOST}/callback"),
        (["http://127.0.0.1/callback"], "http://127.0.0.1:5000/other"),
        (["http://127.0.0.1/callback"], "http://localhost:5000/callback"),
        (["http://127.0.0.1/callback"], "https://127.0.0.1:5000/callback"),
        (["http://127.0.0.1/a:1/callback"], "http://127.0.0.1/a/callback"),
        (["http://2130706433/callback"], "http://2130706433:5000/callback"),
    ],
)
def test_a_redirect_address_the_document_does_not_publish_as_it_was_asked_gets_a_page(
    client: TestClient,
    database: Engine,
    assistant: Assistant,
    published: list[str],
    asked: str | None,
) -> None:
    assistant.publish(redirect_uris=published)
    assert is_page(authorize(client, redirect_uri=asked), NOT_ITS_ADDRESS, database)


def test_a_redirect_address_sent_twice_gets_a_page(
    client: TestClient, database: Engine, assistant: Assistant
) -> None:
    assert is_page(authorize(client, ("redirect_uri", REDIRECT)), NOT_ITS_ADDRESS, database)


@pytest.mark.parametrize(
    ("published", "asked"),
    [
        ("http://127.0.0.1/cimd/callback", "http://127.0.0.1:53211/cimd/callback"),
        ("http://127.0.0.1:3000/callback", "http://127.0.0.1:4000/callback"),
        ("http://127.0.0.1:3000/callback", "http://127.0.0.1/callback"),
        ("http://[::1]:3000/callback?x=1", "http://[::1]:4000/callback?x=1"),
        ("http://localhost:3000/callback", "http://localhost:4000/callback"),
    ],
)
def test_a_program_on_the_users_device_is_answered_at_the_port_it_named(
    client: TestClient,
    sessions: sessionmaker[Session],
    assistant: Assistant,
    published: str,
    asked: str,
) -> None:
    assistant.publish(redirect_uris=[REDIRECT, 7, None, published])
    handle = handle_of(client, authorize(client, redirect_uri=asked))
    with sessions.begin() as session:
        shown = look_up_request(session, handle, datetime.now(UTC))
        assert shown is not None and shown.redirect_uri == asked
    refused = authorize(client, redirect_uri=asked, response_type="token")
    assert refused.headers["location"].startswith(f"{asked}{'&' if '?' in asked else '?'}error=")


def test_a_refusal_is_sent_to_the_address_as_it_was_published_character_for_character(
    client: TestClient, assistant: Assistant
) -> None:
    published = f'https://{HOST}/call^back|{{x}}/"<>`?next=https://a.test/x&a=1;b=2|c%20d'
    assistant.publish(redirect_uris=[published])
    refused = authorize(client, redirect_uri=published, response_type="token")
    assert refused.headers["location"].startswith(f"{published}&error=unsupported_response_type&")


def test_a_host_whose_certificate_is_not_trusted_is_not_read(
    monkeypatch: pytest.MonkeyPatch, database: Engine, tmp_path: Path
) -> None:
    """The one test that uses the real connection: to this machine, over TLS, with a certificate
    that nobody signed."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    today = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(today - timedelta(days=1))
        .not_valid_after(today + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .sign(key, hashes.SHA256())
    )
    pem = tmp_path / "self-signed.pem"
    pem.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        + certificate.public_bytes(serialization.Encoding.PEM)
    )
    asked: list[str] = []

    class Endpoint(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            client_id = f"https://localhost{self.path}"
            document = {"client_id": client_id, "client_name": "Local", "redirect_uris": [REDIRECT]}
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(document).encode())

        def log_message(self, *_: object) -> None:
            pass

    class Quiet(HTTPServer):
        def handle_error(self, *_: object) -> None:
            """The fetch hangs up during the handshake."""

    server = Quiet(("127.0.0.1", 0), Endpoint)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pem)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    connect = asyncio.open_connection
    reached: list[tuple[str, int]] = []

    async def to_this_machine(host: str, port: int, **how: Any) -> Any:
        """Port 443 of the host is this server's port; how it is connected to stays the fetch's."""
        reached.append((host, port))
        return await connect("127.0.0.1", server.server_port, server_hostname=host, **how)

    try:
        monkeypatch.setenv("MCP_CLIENT_HOSTS", "localhost")
        monkeypatch.setattr(asyncio, "open_connection", to_this_machine)
        local = TestClient(create_app(), raise_server_exceptions=False, follow_redirects=False)
        client_id = "https://localhost/client.json"
        assert is_page(authorize(local, client_id=client_id), NO_DOCUMENT, database)
        assert (asked, reached) == ([], [("localhost", 443)])
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


@pytest.mark.parametrize(
    "name", ["", "n" * 61, " An assistant", "An\u202eassistant", "An\nassistant"]
)
def test_a_name_that_cannot_be_shown_as_it_is_gets_a_page(
    client: TestClient, database: Engine, assistant: Assistant, name: str
) -> None:
    assistant.publish(client_name=name)
    assert is_page(authorize(client), NOT_A_CLIENT, database)


def test_a_code_is_exchanged_once(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    code = approved_code(client, sessions)
    assert exchange(client, code).status_code == 200
    again = exchange(client, code)
    assert (again.status_code, again.json()["error"]) == (400, "invalid_grant")
    assert (again.headers["cache-control"], again.headers["pragma"], again.json().keys()) == (
        "no-store",
        "no-cache",
        {"error", "error_description"},
    )


@pytest.mark.parametrize(
    ("changed", "error"),
    [
        ({"code_verifier": "w" * 43}, "invalid_grant"),
        ({"code_verifier": "short"}, "invalid_grant"),
        ({"client_id": f"https://{HOST}/other.json"}, "invalid_grant"),
        ({"redirect_uri": f"{REDIRECT}/"}, "invalid_grant"),
        ({"resource": "https://ninety.test/api/v1"}, "invalid_target"),
    ],
)
def test_a_wrong_attempt_spends_the_code_before_it_is_answered(
    client: TestClient,
    sessions: sessionmaker[Session],
    assistant: Assistant,
    changed: dict[str, str],
    error: str,
) -> None:
    code = approved_code(client, sessions)
    wrong = exchange(client, code, **changed)
    assert (wrong.status_code, wrong.json()["error"]) == (400, error)
    right = exchange(client, code)
    assert (right.status_code, right.json()["error"]) == (400, "invalid_grant")


@pytest.mark.parametrize(
    ("changed", "error"),
    [
        ({"grant_type": None}, "invalid_request"),
        ({"grant_type": "refresh_token"}, "unsupported_grant_type"),
        ({"grant_type": "client_credentials"}, "unsupported_grant_type"),
        ({"code_verifier": None}, "invalid_request"),
        ({"code_verifier": ""}, "invalid_request"),
        ({"client_id": None}, "invalid_request"),
        ({"redirect_uri": None}, "invalid_request"),
    ],
)
def test_a_request_that_is_no_exchange_is_refused_and_spends_no_code(
    client: TestClient,
    sessions: sessionmaker[Session],
    assistant: Assistant,
    changed: dict[str, str | None],
    error: str,
) -> None:
    code = approved_code(client, sessions)
    refused = exchange(client, code, **changed)
    assert (refused.status_code, refused.json()["error"]) == (400, error)
    assert refused.headers["cache-control"] == "no-store"
    assert exchange(client, code).status_code == 200


def test_an_exchange_without_a_code_or_with_a_made_up_one_is_refused(client: TestClient) -> None:
    assert exchange(client, "made-up").json()["error"] == "invalid_grant"
    missing = client.post(TOKEN_PATH, data={"grant_type": "authorization_code"})
    assert (missing.status_code, missing.json()["error"]) == (400, "invalid_request")


def test_a_token_request_is_a_form_with_every_parameter_once(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    code = approved_code(client, sessions)
    asked = exchange(client, "made-up").request.content.decode().replace("made-up", code)
    as_json = client.post(TOKEN_PATH, json=dict(parse_qsl(asked)))
    as_text = client.post(TOKEN_PATH, content=asked, headers={"content-type": "text/plain"})
    twice = client.post(TOKEN_PATH, content=f"{asked}&code={code}", headers={"content-type": FORM})
    for refused in (as_json, as_text, twice):
        assert (refused.status_code, refused.json()["error"]) == (400, "invalid_request")
    lenient = f"{asked}&unknown=u&unknown=v&resource="
    headers = {"content-type": f"{FORM}; charset=UTF-8"}
    assert client.post(TOKEN_PATH, content=lenient, headers=headers).status_code == 200


def test_a_token_request_with_a_long_body_is_refused_in_the_endpoints_shape(
    client: TestClient,
) -> None:
    refused = exchange(client, "c" * MAX_BODY_BYTES)
    assert (refused.status_code, refused.json()["error"]) == (413, "invalid_request")


@pytest.mark.parametrize("path", [METADATA_PATH, AUTHORIZE_PATH, TOKEN_PATH])
def test_each_endpoint_has_the_rate_limit_of_signing_in_and_says_so_in_its_own_shape(
    client: TestClient, path: str
) -> None:
    method = "POST" if path == TOKEN_PATH else "GET"
    answers = [client.request(method, path) for _ in range(REQUESTS_PER_WINDOW + 1)]
    assert {answer.status_code for answer in answers[:-1]} == {
        400 if path != METADATA_PATH else 200
    }
    limited = answers[-1]
    assert (limited.status_code, limited.headers["retry-after"]) == (429, "60")
    if path == TOKEN_PATH:
        assert limited.json()["error"] == "temporarily_unavailable"
        assert limited.headers["cache-control"] == "no-store"
    else:
        assert limited.text == "Too many requests. Try again in a minute."
    # Counted for each operation by itself.
    assert client.get("/health").status_code == 200
    other = TOKEN_PATH if path == METADATA_PATH else METADATA_PATH
    assert client.request("POST" if other == TOKEN_PATH else "GET", other).status_code != 429


def test_a_script_of_any_origin_reads_the_metadata_and_the_token_and_never_the_authorization(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    origin = {"origin": "https://elsewhere.test"}
    code = approved_code(client, sessions)
    readable = [
        client.get(METADATA_PATH, headers=origin),
        client.post(TOKEN_PATH, data={"grant_type": "made-up"}, headers=origin),
        client.post(
            TOKEN_PATH, content=b"x" * (MAX_BODY_BYTES + 1), headers=origin | {"content-type": FORM}
        ),
        client.post(
            TOKEN_PATH,
            data=dict(parse_qsl(exchange(client, "made-up").request.content.decode()))
            | {"code": code},
            headers=origin,
        ),
    ]
    assert [response.status_code for response in readable] == [200, 400, 413, 200]
    for response in readable:
        allowed = {n: v for n, v in response.headers.items() if n.startswith("access-control-")}
        assert allowed == {"access-control-allow-origin": "*"}
    closed = [
        client.get(AUTHORIZE_PATH, headers=origin),
        client.get(str(authorize(client, response_type="token").request.url), headers=origin),
        client.get(str(authorize(client).request.url), headers=origin),
        client.options(TOKEN_PATH, headers=origin | {"access-control-request-method": "POST"}),
    ]
    assert [response.status_code for response in closed] == [400, 303, 303, 405]
    for response in closed:
        assert not [name for name in response.headers if name.startswith("access-control-")]


def test_nothing_secret_is_logged_and_the_host_and_the_outcome_are(
    monkeypatch: pytest.MonkeyPatch,
    sessions: sessionmaker[Session],
    assistant: Assistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Before the application is built, so that its database engine logs too.
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("MCP_CLIENT_HOSTS", HOST)
    client = TestClient(create_app(), raise_server_exceptions=False, follow_redirects=False)
    challenge = challenge_of(VERIFIER)
    handle = handle_of(client, authorize(client))
    code = decided(client, sessions, handle)["code"]
    token = exchange(client, code).json()["access_token"]
    spent = approved_code(client, sessions)
    exchange(client, spent, code_verifier="marker-wrong-" + "w" * 30)
    authorize(client, response_type="token")
    authorize(client, state="marker-long-" + "s" * 501)
    authorize(client, redirect_uri=f"{REDIRECT}/marker-other")
    authorize(client, client_id="https://elsewhere.test/marker-client.json")
    assistant.answer(CLIENT_ID, b"marker-document")
    client.app.state.client_documents._kept.clear()  # type: ignore[attr-defined]
    authorize(client)
    # Not what the test's own client says about the requests it sends.
    server = "\n".join(
        record.getMessage()
        for record in caplog.records
        if not record.name.startswith(("httpx", "httpcore"))
    )
    for secret in (handle, code, token, spent, challenge, VERIFIER, STATE):
        assert secret not in server
    for part in ("marker-", "/callback", "client.json", "code_challenge", "testserver"):
        assert part not in server
    for line in (
        f"An assistant of {HOST} asked to be connected",
        f"an assistant of {HOST} is connected",
        "A token request was refused: invalid_grant",
        f"An authorization request of {HOST} was refused: unsupported_response_type",
        f"An authorization request of {HOST} was refused: invalid_request",
        f"An authorization request of {HOST} was refused: the redirect address",
        "An authorization request of elsewhere.test was refused: the host is not listed",
        f"An authorization request of {HOST} was refused: its document: not JSON",
    ):
        assert line in server
