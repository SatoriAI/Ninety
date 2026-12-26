"""An assistant as the MCP SDK builds one: its own client and its own OAuth, against the server
as it runs, from the first 401 to a tool's answer. No step is taken for it by a test."""

import socket
import threading
from collections.abc import Iterator
from urllib.parse import parse_qsl, urlsplit

import anyio
import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.oauth import BrowserAuth
from sqlalchemy import Engine, delete
from sqlalchemy.orm import Session, sessionmaker

from server.api.app import create_app
from server.domain.accounts.models import Account, AssistantRequest
from server.mcp.tools import TOOLS
from server.tests.assistant_host import CLIENT_ID, HOST, Assistant
from server.tests.assistant_host import assistant as assistant
from server.tests.test_mcp_endpoint import user_with_a_program
from server.tests.test_oauth_endpoints import DECISION


@pytest.fixture(autouse=True)
def nothing_left(database: Engine) -> Iterator[None]:
    yield
    with Session(database) as session, session.begin():
        session.execute(delete(AssistantRequest))
        session.execute(delete(Account))


@pytest.fixture
def origin(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """The API on a port of this machine, which is also its public address."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    monkeypatch.setenv("PUBLIC_URL", f"http://127.0.0.1:{port}")
    monkeypatch.setenv("MCP_CLIENT_HOSTS", HOST)
    config = uvicorn.Config(
        create_app(), host="127.0.0.1", port=port, log_level="warning", access_log=False
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        assert thread.is_alive()
        threading.Event().wait(0.01)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join()


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_the_sdks_own_client_connects_and_calls_a_tool(
    origin: str, sessions: sessionmaker[Session], assistant: Assistant, mode: str
) -> None:
    _, user = user_with_a_program(sessions)
    # Where the SDK listens for a client with a document, on a port it gets when it starts.
    assistant.publish(redirect_uris=["http://127.0.0.1/cimd/callback"])
    seen: list[str] = []

    async def consent(start: str) -> None:
        """What the browser and the user do: go where the assistant sends them, approve in the
        app, and go where Ninety sends them."""
        async with httpx2.AsyncClient(trust_env=False) as browser:
            authorization = (await browser.get(start)).headers["location"]
            there = urlsplit(authorization)
            seen.append(f"{there.scheme}://{there.netloc}{there.path}")
            asked = dict(parse_qsl(there.query))
            assert asked["client_id"] == CLIENT_ID and asked["resource"] == f"{origin}/mcp"
            assert asked["code_challenge_method"] == "S256"
            assert asked["scope"] == "ninety:read"
            connect = (await browser.get(authorization)).headers["location"]
            handle = dict(parse_qsl(urlsplit(connect).fragment))["request"]
            body = {"request": handle, "approve": True}
            decision = await browser.post(f"{origin}{DECISION}", json=body, headers=user)
            await browser.get(decision.json()["redirect_to"])

    async def connect_and_call() -> tuple[list[str], object, object]:
        auth = BrowserAuth(
            "An assistant",
            client_metadata_url=CLIENT_ID,
            open_url=consent,
        )
        async with Client(f"{origin}/mcp", auth=auth, mode=mode) as client:
            tools = await client.list_tools()
            settings = await client.call_tool("read_settings", {})
            program = await client.call_tool("get_program", {})
            return [tool.name for tool in tools.tools], settings, program

    names, settings, program = anyio.run(connect_and_call)
    assert names == list(TOOLS)
    assert seen == [f"{origin}/oauth/authorize"]
    with httpx2.Client(trust_env=False) as app:
        for answer, path in ((settings, "/api/v1/settings"), (program, "/api/v1/program")):
            contract = app.get(f"{origin}{path}", headers=user).json()
            assert (answer.is_error, answer.structured_content) == (False, contract)  # type: ignore[attr-defined]
    assert [path for path, _ in assistant.asked] == ["/oauth/client.json"]
