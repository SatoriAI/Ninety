"""The MCP endpoint: who gets in, what it costs to ask, and what the first two tools answer."""

import asyncio
import json
import logging
from collections.abc import Iterator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import httpx2
import pytest
from fastapi.testclient import TestClient
from mcp_types import INVALID_PARAMS, METHOD_NOT_FOUND
from sqlalchemy import Engine, delete, select, update
from sqlalchemy.orm import Session, sessionmaker
from starlette.types import Receive, Scope, Send

from server.api.admission import TRANSACTIONS, current_admission
from server.api.app import create_app
from server.api.rate_limit import REQUESTS_PER_WINDOW
from server.api.routes import mcp
from server.api.routes.mcp import MAX_BODY_BYTES, transport_security
from server.api.schemas.settings import Settings as AccountSettings
from server.config.settings import Settings
from server.domain.accounts.assistant_grants import Access, find_access
from server.domain.accounts.models import (
    Account,
    AccountSession,
    AssistantGrant,
    AssistantRequest,
)
from server.mcp.tools import assistant_tools
from server.tests.accounts import add_account, add_token
from server.tests.assistant_host import HOST, Assistant
from server.tests.assistant_host import assistant as assistant
from server.tests.test_oauth_endpoints import DECISION, authorize, exchange, handle_of
from server.tests.workouts import connect, start_program

MCP = "/mcp"
METADATA = "/.well-known/oauth-protected-resource/mcp"
VERSION = "2026-07-28"
META = {
    "io.modelcontextprotocol/protocolVersion": VERSION,
    "io.modelcontextprotocol/clientCapabilities": {},
    "io.modelcontextprotocol/clientInfo": {"name": "a test", "version": "1"},
}


@pytest.fixture(autouse=True)
def nothing_left(database: Engine) -> Iterator[None]:
    yield
    with Session(database) as session, session.begin():
        session.execute(delete(AssistantRequest))
        session.execute(delete(Account))


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    """Asked at the public address, and started as the server starts: the SDK needs the app's
    lifespan."""
    monkeypatch.setenv("MCP_CLIENT_HOSTS", HOST)
    app = create_app()
    with TestClient(
        app,
        base_url=app.state.settings.public_url,
        raise_server_exceptions=False,
        follow_redirects=False,
    ) as started:
        yield started


def settings_of(client: TestClient) -> Settings:
    settings: Settings = client.app.state.settings  # type: ignore[attr-defined]
    return settings


def user_with_a_program(sessions: sessionmaker[Session]) -> tuple[int, dict[str, str]]:
    account = connect(sessions, user=f"user-{uuid4().hex}")
    start_program(account)
    with sessions.begin() as session:
        return account.account_id, {
            "authorization": f"Bearer {add_token(session, account.account_id)}"
        }


def connected(
    client: TestClient, user: dict[str, str], scope: str = "ninety:read ninety:propose"
) -> str:
    """An assistant's token as an assistant gets one: authorize, the user's approval, the code."""
    handle = handle_of(client, authorize(client, scope=scope))
    decision = client.post(DECISION, json={"request": handle, "approve": True}, headers=user)
    code = dict(httpx2.URL(decision.json()["redirect_to"]).params)["code"]
    token: str = exchange(client, code).json()["access_token"]
    return token


def ask(
    client: TestClient, token: str | None, method: str, params: dict[str, Any] | None = None
) -> httpx2.Response:
    headers = {"mcp-protocol-version": VERSION, "mcp-method": method}
    if token is not None:
        headers["authorization"] = f"Bearer {token}"
    if method == "tools/call" and params:
        headers["mcp-name"] = params["name"]
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": method,
        "params": {**(params or {}), "_meta": META},
    }
    return client.post(MCP, json=body, headers=headers)


def call(client: TestClient, token: str, tool: str, **arguments: Any) -> dict[str, Any]:
    answer = ask(client, token, "tools/call", {"name": tool, "arguments": arguments})
    assert answer.status_code == 200, answer.text
    result: dict[str, Any] = answer.json()["result"]
    return result


def refusal(response: httpx2.Response) -> tuple[int, str, str]:
    """The status, the error in the body, and the challenge."""
    assert response.headers["cache-control"] == "no-store"
    return response.status_code, response.json()["error"], response.headers["www-authenticate"]


def challenge(client: TestClient, *said: str, scope: str = "ninety:read") -> str:
    where = f'resource_metadata="{settings_of(client).public_url}{METADATA}"'
    return f"Bearer {', '.join([*said, where, f'scope="{scope}"'])}"


NOT_VALID = ('error="invalid_token"', 'error_description="The token is not valid here."')


def test_the_endpoint_says_where_its_authorization_server_is_with_the_strings_of_that_server(
    client: TestClient,
) -> None:
    settings = settings_of(client)
    said = client.get(METADATA)
    assert said.status_code == 200
    assert said.json() == {
        "resource": settings.mcp_resource,
        "authorization_servers": [settings.issuer],
        "scopes_supported": ["ninety:read", "ninety:propose"],
        "bearer_methods_supported": ["header"],
    }
    server = client.get("/.well-known/oauth-authorization-server").json()
    assert said.json()["authorization_servers"] == [server["issuer"]]
    assert said.json()["scopes_supported"] == server["scopes_supported"]
    assert said.json()["resource"] == f"{server['issuer']}{MCP}"


@pytest.mark.parametrize("method", ["GET", "POST", "DELETE", "OPTIONS"])
@pytest.mark.parametrize(
    "path", [f"{MCP}/", f"{METADATA}/", "/.well-known/oauth-protected-resource", "/mcp/nothing"]
)
def test_a_path_beside_the_two_is_no_such_path_and_never_a_redirect(
    client: TestClient, method: str, path: str
) -> None:
    answer = client.request(method, path, headers={"host": "elsewhere.test"})
    assert (answer.status_code, answer.json()["codes"]) == (404, ["not_found"])
    assert "location" not in answer.headers


def test_neither_address_is_in_the_rest_contract(client: TestClient) -> None:
    assert not {MCP, METADATA} & client.app.openapi()["paths"].keys()  # type: ignore[attr-defined]


def test_without_a_token_the_answer_is_a_challenge_and_the_database_is_not_asked(
    client: TestClient,
) -> None:
    def no_database() -> None:
        raise AssertionError("the database was asked")

    client.app.state.sessions = SimpleNamespace(begin=no_database)  # type: ignore[attr-defined]
    for sent in ({}, {"authorization": "Basic dXNlcjpwYXNz"}, {"authorization": "Bearer "}):
        refused = client.post(MCP, json={}, headers=sent)
        assert refusal(refused) == (401, "invalid_token", challenge(client))
    assert refusal(client.get(MCP)) == (401, "invalid_token", challenge(client))
    in_the_address = client.post(f"{MCP}?access_token=made-up", json={})
    assert refusal(in_the_address) == (401, "invalid_token", challenge(client))


def test_a_token_that_is_not_an_assistants_for_this_resource_is_refused(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    _, user = user_with_a_program(sessions)
    token = connected(client, user)
    assert ask(client, token, "tools/list").status_code == 200
    users = user["authorization"].removeprefix("Bearer ")
    for other in ("made-up", users, token.lower(), f"{token}x"):
        assert refusal(ask(client, other, "tools/list")) == (
            401,
            "invalid_token",
            challenge(client, *NOT_VALID),
        )


@pytest.mark.parametrize(
    "ends",
    [
        update(AccountSession).values(expires_at=datetime(2026, 1, 1, tzinfo=UTC)),
        update(AssistantGrant).values(resource="https://elsewhere.test/mcp"),
        update(AssistantGrant).values(resource=AssistantGrant.resource + "/"),
        delete(AssistantGrant),
    ],
    ids=["expired", "another resource", "a slash more", "ended"],
)
def test_a_token_that_has_ended_or_is_for_another_resource_is_refused(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant, ends: Any
) -> None:
    _, user = user_with_a_program(sessions)
    token = connected(client, user)
    with sessions.begin() as session:
        session.execute(ends)
    refused = ask(client, token, "tools/call", {"name": "read_settings", "arguments": {}})
    assert refusal(refused) == (401, "invalid_token", challenge(client, *NOT_VALID))


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/v1/assistants/{grant}", None),
        ("/api/v1/sessions", None),
        ("/api/v1/account", None),
    ],
    ids=["ending the assistant", "signing out everywhere", "deleting the account"],
)
def test_what_the_user_ends_is_refused_at_the_next_call(
    client: TestClient,
    sessions: sessionmaker[Session],
    assistant: Assistant,
    path: str,
    body: None,
) -> None:
    _, user = user_with_a_program(sessions)
    token = connected(client, user)
    assert call(client, token, "read_settings")["isError"] is False
    with sessions.begin() as session:
        grant = session.scalars(select(AssistantGrant.id)).one()
    assert client.delete(path.format(grant=grant), headers=user).status_code == 204
    refused = ask(client, token, "tools/call", {"name": "read_settings", "arguments": {}})
    assert refusal(refused) == (401, "invalid_token", challenge(client, *NOT_VALID))


def test_a_tool_whose_scope_the_token_lacks_is_refused_with_the_scope_to_ask_for(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    _, user = user_with_a_program(sessions)
    token = connected(client, user)
    with sessions.begin() as session:
        session.execute(update(AssistantGrant).values(scopes=["ninety:propose"]))
    for tool in ("get_program", "read_settings"):
        refused = ask(client, token, "tools/call", {"name": tool, "arguments": {}})
        said = ('error="insufficient_scope"', 'error_description="The tool needs it."')
        assert refusal(refused) == (403, "insufficient_scope", challenge(client, *said))
    unknown = ask(client, token, "tools/call", {"name": "made_up", "arguments": {}})
    assert (unknown.status_code, unknown.json()["error"]["code"]) == (200, INVALID_PARAMS)


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"not json",
        b"[]",
        b'"tools/call"',
        b'{"method": "tools/call"}',
        b"\xff",
        pytest.param(b"[" * 60_000, id="nested too deep"),
        b'{"method": "tools/call", "params": {"name": ["read_settings"]}}',
        b'{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": [1]}',
    ],
)
def test_a_body_that_is_no_call_of_a_tool_is_left_to_the_sdk(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant, body: bytes
) -> None:
    _, user = user_with_a_program(sessions)
    headers = {"authorization": f"Bearer {connected(client, user)}"}
    with sessions.begin() as session:
        session.execute(update(AssistantGrant).values(scopes=["ninety:propose"]))
    answered = client.post(
        MCP, content=body, headers=headers | {"content-type": "application/json"}
    )
    assert answered.status_code in (400, 202) and "jsonrpc" in answered.text


def test_nothing_listens_for_changes_and_the_metadata_has_the_rate_limit_of_signing_in(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    _, user = user_with_a_program(sessions)
    token = connected(client, user)
    offered = ask(client, token, "server/discover").json()["result"]["capabilities"]
    # Asserted first: a server that listens would keep the next request open.
    assert not offered["tools"].get("listChanged")
    listen = ask(client, token, "subscriptions/listen", {"notifications": {}})
    assert listen.json()["error"]["code"] == METHOD_NOT_FOUND
    answers = [client.get(METADATA).status_code for _ in range(REQUESTS_PER_WINDOW + 1)]
    assert answers == [200] * REQUESTS_PER_WINDOW + [429]


@pytest.mark.parametrize("gone", [AccountSession, Account])
def test_access_that_ends_during_a_call_is_no_fault_and_the_next_call_is_refused(
    client: TestClient,
    sessions: sessionmaker[Session],
    assistant: Assistant,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    gone: type[AccountSession] | type[Account],
) -> None:
    def look_up_first(*asked: Any) -> Access | None:
        access = find_access(*asked)
        with sessions.begin() as other:
            other.execute(delete(gone))
        return access

    _, user = user_with_a_program(sessions)
    token = connected(client, user)
    asked = {"name": "get_program", "arguments": {}}
    with monkeypatch.context() as patch:
        patch.setattr(mcp, "find_access", look_up_first)
        ended = ask(client, token, "tools/call", asked)
    assert ended.json()["error"]["message"] == "The assistant's access has ended."
    assert "Traceback" not in caplog.text
    refused = ask(client, token, "tools/call", asked)
    assert refusal(refused) == (401, "invalid_token", challenge(client, *NOT_VALID))


def test_a_fault_in_the_lookup_of_a_token_is_logged_as_one_of_the_endpoint(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(*_: object) -> None:
        raise RuntimeError

    monkeypatch.setattr(mcp, "find_access", fail)
    answer = ask(client, "made-up", "tools/list")
    assert (answer.status_code, answer.json()["codes"]) == (500, ["internal_error"])
    assert "Unhandled exception in POST /mcp" in [one.getMessage() for one in caplog.records]


def test_a_client_of_the_handshake_era_is_answered_too(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    _, user = user_with_a_program(sessions)
    headers = {"authorization": f"Bearer {connected(client, user)}"}
    asked = {"name": "read_settings", "arguments": {}}
    body = {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": asked}
    answer = client.post(MCP, json=body, headers=headers)
    assert answer.status_code == 200
    assert (
        answer.json()["result"]["structuredContent"]
        == client.get("/api/v1/settings", headers=user).json()
    )


def test_a_refusal_the_contract_names_is_a_tool_error_with_its_code_and_sentence(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    with sessions.begin() as session:
        user = {"authorization": f"Bearer {add_token(session, add_account(session))}"}
    refused = client.get("/api/v1/program", headers=user).json()
    result = call(client, connected(client, user), "get_program")
    assert result["isError"] is True and "structuredContent" not in result
    said = f"Error executing tool get_program: no_program: {refused['detail']}"
    assert [block["text"] for block in result["content"]] == [said]
    assert refused["codes"] == ["no_program"]


@pytest.mark.parametrize("fault", ["any", "a model that refuses a row"])
def test_a_fault_of_ours_tells_the_assistant_nothing_of_it(
    client: TestClient,
    sessions: sessionmaker[Session],
    assistant: Assistant,
    monkeypatch: pytest.MonkeyPatch,
    fault: str,
) -> None:
    def fail(*_: object) -> None:
        if fault == "any":
            raise RuntimeError("marker-of-a-fault")
        AccountSettings.model_validate({"automatic": "marker-of-a-row"})

    _, user = user_with_a_program(sessions)
    token = connected(client, user)
    monkeypatch.setattr("server.api.routes.settings.read_settings", fail)
    answer = ask(client, token, "tools/call", {"name": "read_settings", "arguments": {}})
    assert answer.status_code == 200 and "marker" not in answer.text
    result = answer.json()["result"]
    assert result["isError"] is True
    assert [block["text"] for block in result["content"]] == ["Error executing tool read_settings"]


def test_a_body_over_64_kib_is_refused_before_anything_is_looked_up(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    _, user = user_with_a_program(sessions)
    token = connected(client, user)
    assert MAX_BODY_BYTES == 64 * 1024
    padded = {"name": "read_settings", "arguments": {}, "padding": "p" * MAX_BODY_BYTES}
    for sent in (token, "made-up"):
        refused = ask(client, sent, "tools/call", padded)
        assert (refused.status_code, refused.json()["codes"]) == (413, ["content_too_large"])
        assert refused.headers["cache-control"] == "no-store"


def test_a_body_of_64_kib_exactly_is_answered(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    _, user = user_with_a_program(sessions)
    headers = {
        "authorization": f"Bearer {connected(client, user)}",
        "content-type": "application/json",
    }
    asked: dict[str, Any] = {"name": "read_settings", "arguments": {}, "padding": ""}
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": asked})
    for more, status in ((0, 200), (1, 413)):
        filled = body.replace('""', f'"{"p" * (MAX_BODY_BYTES - len(body) + more)}"')
        assert len(filled) == MAX_BODY_BYTES + more
        assert client.post(MCP, content=filled, headers=headers).status_code == status


def test_the_scheme_of_a_token_is_read_in_any_letter_case(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    _, user = user_with_a_program(sessions)
    token = connected(client, user)
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    for scheme in ("bearer", "BEARER"):
        answer = client.post(MCP, json=body, headers={"authorization": f"{scheme} {token}"})
        assert answer.status_code == 200


def test_the_token_is_looked_up_in_a_thread_and_not_on_the_event_loop(
    client: TestClient,
    sessions: sessionmaker[Session],
    assistant: Assistant,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def in_a_thread(*asked: Any) -> Access | None:
        with pytest.raises(RuntimeError, match="no running event loop"):
            asyncio.get_running_loop()
        looked.append(True)
        return find_access(*asked)

    looked: list[bool] = []
    _, user = user_with_a_program(sessions)
    token = connected(client, user)
    monkeypatch.setattr(mcp, "find_access", in_a_thread)
    assert ask(client, token, "tools/list").status_code == 200
    assert looked == [True]


def test_making_the_tools_leaves_the_log_as_it_was(monkeypatch: pytest.MonkeyPatch) -> None:
    root = logging.getLogger()
    # Where a handler is there already, the SDK would leave it alone.
    monkeypatch.setattr(root, "handlers", [])
    before = root.level
    assistant_tools()
    assert (root.handlers, root.level) == ([], before)


def test_only_the_public_host_is_answered_and_no_origin_at_all(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    _, user = user_with_a_program(sessions)
    bearer = {"authorization": f"Bearer {connected(client, user)}"}
    public = settings_of(client).public_url
    for origin in (public, "https://elsewhere.test", "null"):
        for sent in (bearer, {}):
            refused = client.post(MCP, json={}, headers=sent | {"origin": origin})
            assert (refused.status_code, refused.text) == (403, "Invalid Origin header")
            preflight = client.options(
                MCP, headers={"origin": origin, "access-control-request-method": "POST"}
            )
            assert preflight.status_code == 403
            for closed in (refused, preflight):
                assert closed.headers["cache-control"] == "no-store"
                assert not [name for name in closed.headers if name.startswith("access-control-")]
    for host in ("elsewhere.test", f"{public.partition('://')[2]}.elsewhere.test"):
        for sent in (bearer, {}):
            refused = client.post(MCP, json={}, headers=sent | {"host": host})
            assert (refused.status_code, refused.text) == (421, "Invalid Host header")


@pytest.mark.usefixtures("deployment")
def test_a_deployment_answers_at_its_public_host_only() -> None:
    allowed = transport_security(Settings())
    assert (allowed.allowed_hosts, allowed.allowed_origins) == (["ninety.test"], [])
    assert allowed.enable_dns_rebinding_protection and allowed.validate_host


def test_the_place_of_a_request_is_given_back_when_its_answer_begins(
    client: TestClient, sessions: sessionmaker[Session], assistant: Assistant
) -> None:
    free: list[int] = []

    def places() -> int:
        return current_admission().transactions._places._value

    async def tools(scope: Scope, receive: Receive, send: Send) -> None:
        free.append(places())
        await send({"type": "http.response.start", "status": 200, "headers": []})
        free.append(places())
        await send({"type": "http.response.body", "body": b"{}"})

    _, user = user_with_a_program(sessions)
    token = connected(client, user)
    [route] = [one for one in client.app.router.routes if getattr(one, "path", "") == MCP]  # type: ignore[attr-defined]
    route.app._tools = tools
    answer = ask(client, token, "tools/list")
    assert (answer.status_code, answer.headers["cache-control"]) == (200, "no-store")
    assert free == [TRANSACTIONS - 1, TRANSACTIONS]


def test_nothing_of_a_token_or_of_what_was_asked_is_logged(
    monkeypatch: pytest.MonkeyPatch,
    sessions: sessionmaker[Session],
    assistant: Assistant,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("MCP_CLIENT_HOSTS", HOST)
    app = create_app()
    with TestClient(app, base_url=app.state.settings.public_url, follow_redirects=False) as client:
        account_id, user = user_with_a_program(sessions)
        token = connected(client, user)
        ask(client, token, "tools/list")
        call(client, token, "get_program")
        asked = {"arguments": {"marker-argument": 1, "track": "marker-track", "limit": "marker"}}
        for tool in ("marker-tool", "list_changes", "explain_weight", "propose_training_max"):
            ask(client, token, "tools/call", {"name": tool} | asked)
        ask(client, "marker-made-up-token", "tools/list")
        with sessions.begin() as session:
            session.execute(update(AssistantGrant).values(scopes=["ninety:propose"]))
        ask(client, token, "tools/call", {"name": "get_program", "arguments": {}})
        client.post(MCP, content=b"marker-body", headers={"authorization": f"Bearer {token}"})
    # As a handler writes it, with the traceback of an error.
    server = "\n".join(
        caplog.handler.format(record)
        for record in caplog.records
        if not record.name.startswith(("httpx", "httpcore"))
    )
    for secret in (token, user["authorization"], "marker-", "TM 60 kg", "Bearer "):
        assert secret not in server
    assert "A request to the MCP endpoint was refused: no such access" in server
    assert f"Account {account_id}: an assistant lacks ninety:read" in server
