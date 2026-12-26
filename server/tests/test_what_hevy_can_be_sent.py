"""Holds rules 3 and 4 of CLAUDE.md in the source: what Ninety can send to Hevy, and from where.

It stops a change that was written without knowing it, and not somebody who works around it."""

import ast
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any, get_args, get_type_hints

import pytest

from server.hevy import api, oauth, transport, writing

SERVER = Path(__file__).parents[1]
TRANSPORT = "server/hevy/transport.py"
# The one place that allows a request: how each call of `send` in a file must begin. Changing it is
# the review point for rule 3 (only routines Ninety created) and rule 4 (workouts are read-only):
# whatever changes something names its path, goes through the gate, and is never a workout.
VERBS: dict[str, set[tuple[str, ...]]] = {
    "server/hevy/api.py": {("'GET'", "HOST")},
    "server/hevy/oauth.py": {("'POST'", "HOST", "TOKEN_PATH")},
    "server/hevy/writing.py": {
        ("'POST'", "HOST", "FOLDERS_PATH"),
        ("'POST'", "HOST", "ROUTINES_PATH"),
        ("'PUT'", "HOST", "f'{ROUTINES_PATH}/{routine_id}'"),
    },
}
# The one file that checks who owns what before anything is changed, and what only it may use.
GATE = "server/domain/hevy_routines/gate.py"
FOR_THE_GATE = {"create_folder", "create_routine", "update_routine"}
THE_CLIENT_IN_THE_GATE = "_writes"
REVIEW = (
    "What the server can send to Hevy is listed in VERBS in this file. Widening it is the review"
    " point for rules 3 and 4 of CLAUDE.md: only routines Ninety created, and never a workout."
)
VERBS_OF_THE_TRANSPORT = {"GET", "POST", "PUT"}
FOR_THE_KNOWN_FILES = {
    f"server.hevy.transport.{name}" for name in ("send", "read_answer", "RATE_LIMIT_WINDOW")
}
NETWORK = {
    *("http.client", "urllib.request", "socket", "xmlrpc.client"),
    *("aiohttp", "httpcore", "httpcore2", "httpx", "httpx2", "requests", "urllib3", "websockets"),
    *("fastapi.testclient", "starlette.testclient"),
    # `Client` of the MCP SDK is in both places. The second also fetches keys.
    *("mcp.client", "mcp.Client", "jwt"),
}
# The one file beside the transport that opens a connection: it asks a listed host of an assistant
# for the document at a client ID. It is held to one request, a GET, and to no word of Hevy.
CLIENT_DOCUMENTS = "server/api/client_documents.py"
# The product code that needs one of them.
USES_THE_NETWORK = {TRANSPORT: {"http.client", "socket"}, CLIENT_DOCUMENTS: {"http.client"}}
REQUEST_LINE = re.compile(r"(GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS|CONNECT|TRACE) ")
# What opens a connection in `asyncio`, which has many other uses.
CONNECTING = {"open_connection", "open_unix_connection", "create_connection"}


def imported(tree: ast.AST, path: str) -> Iterator[tuple[str, str | None]]:
    """Each imported thing by its full name, and the name it is given here if that is another."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from ((alias.name, alias.asname) for alias in node.names)
        if isinstance(node, ast.ImportFrom):
            package = path.removesuffix(".py").split("/")[: -node.level] if node.level else []
            module = ".".join([*package, *filter(None, [node.module])])
            yield from ((f"{module}.{alias.name}", alias.asname) for alias in node.names)


def reaches_the_network(name: str) -> bool:
    # `import http` and `from http import *` give `http.client` as well.
    opened = name.removesuffix(".*")
    return any(
        f"{name}.".startswith(f"{module}.")
        or (module.startswith(f"{opened}.") and (opened == name or name.endswith("*")))
        for module in NETWORK
    )


def problems(path: str, source: str) -> list[str]:
    tree = ast.parse(source)
    found = problems_of_the_transport(tree) if path == TRANSPORT else []
    fetches = path == CLIENT_DOCUMENTS
    if fetches:
        found += problems_of_the_fetch(tree, source)
    expected = VERBS.get(path, set())
    for name, alias in imported(tree, path):
        module, _, last = name.rpartition(".")
        if name in USES_THE_NETWORK.get(path, ()):
            continue
        if expected and alias is None and name in FOR_THE_KNOWN_FILES:
            continue
        # The last one is `send` taken from a file that has it from the transport.
        if (
            reaches_the_network(name)
            or last in CONNECTING
            or f"{name}.".startswith(("server.hevy.transport.", "server.tests."))
            or (f"{name}.".startswith("server.hevy.writing.") and path != GATE)
            or (module.startswith("server.hevy") and last in {"send", "connect", "*"})
        ):
            found.append(f"imports {name}")
    called = {id(node.func): node for node in ast.walk(tree) if isinstance(node, ast.Call)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in {"send", *CONNECTING}:
            if not (fetches and node.attr == "open_connection"):
                found.append(f"uses {node.attr} of something")
        if (
            isinstance(node, ast.Attribute)
            and path != GATE
            and (node.attr in {*FOR_THE_GATE, THE_CLIENT_IN_THE_GATE})
        ):
            found.append(f"uses {node.attr} without the gate")
        if expected and isinstance(node, ast.Name) and node.id == "send":
            call = called.get(id(node))
            begins = tuple(ast.unparse(one) for one in call.args) if call else ()
            if all(begins[: len(one)] != one for one in expected):
                found.append(f"sends {begins}")
    if expected:
        # A second value for one of these names would lead the same call somewhere else.
        words = " ".join(part for one in expected for part in one)
        fixed = set(re.findall(r"[A-Z][A-Z_]{3,}", words))
        given = [name for name in names_given(tree) if name in fixed]
        found += [f"gives {name} again" for name in {*given} if given.count(name) > 1]
    return found


def names_given(tree: ast.AST) -> Iterator[str]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            yield node.id
        if isinstance(node, ast.arg):
            yield node.arg
        if isinstance(node, ast.alias):
            yield node.asname or node.name


def problems_of_the_transport(tree: ast.AST) -> list[str]:
    """It holds one request, whose verb is the parameter of `send`."""
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    names = {id(call): ast.unparse(call.func).split(".")[-1] for call in calls}
    requests = [ast.unparse(call.args[0]) for call in calls if names[id(call)] == "request"]
    others = {"send", "sendall", "putrequest", "urlopen"} & set(names.values())
    found = [f"calls {name}" for name in others]
    if requests != ["method"]:
        found.append(f"requests {requests}")
    return found


def problems_of_the_fetch(tree: ast.AST, source: str) -> list[str]:
    """It opens one connection, to the host it was given, and writes one request that begins with
    GET and has the four headers it has today. It names no Hevy and knows nothing else of Ninety."""
    attributes = [node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)]
    writes = ["write" if name == "writelines" else name for name in attributes]
    constants = [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)]
    texts = [text for text in constants if isinstance(text, str)]
    lines = [text for text in texts if REQUEST_LINE.match(text)]
    found = [f"{name} {writes.count(name)} times" for name in ("write", "open_connection")]
    found = [what for what in found if not what.endswith(" 1 times")]
    headers = re.findall(r"\r\n([A-Za-z-]+):", "".join(texts))
    if headers != ["Host", "Accept", "User-Agent", "Connection"]:
        found.append(f"sends the headers {headers}")
    connections = [
        ast.unparse(node.args[0]) if node.args else "nothing"
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and ast.unparse(node.func).endswith("open_connection")
    ]
    found += [f"connects to {where}" for where in connections if where != "host"]
    found += [
        f"imports {name}"
        for name, _ in imported(tree, CLIENT_DOCUMENTS)
        if name.startswith("server")
    ]
    if [line[:4] for line in lines] != ["GET "]:
        found.append(f"requests {[line.split()[0] for line in lines]}")
    if "hevy" in source.lower():
        found.append("names Hevy")
    return found


def test_only_the_known_files_send_and_only_what_the_table_says() -> None:
    files = {
        path.relative_to(SERVER.parent).as_posix(): path.read_text()
        for path in SERVER.rglob("*.py")
        if ".venv" not in path.parts and not path.is_relative_to(SERVER / "tests")
    }
    # A file that is renamed takes its permission with it only when somebody says so here.
    assert {TRANSPORT, GATE, CLIENT_DOCUMENTS, *VERBS} <= set(files), REVIEW
    found = {path: problems(path, source) for path, source in files.items()}
    assert {path: what for path, what in found.items() if what} == {}, REVIEW


def test_a_failure_says_where_a_change_is_reviewed() -> None:
    assert "VERBS" in REVIEW and "rules 3 and 4" in REVIEW


def test_the_known_files_send_to_the_documented_addresses() -> None:
    assert (oauth.HOST, oauth.TOKEN_PATH) == ("hevy.com", "/api/token"), REVIEW
    assert api.HOST == vars(writing)["HOST"] == "api.hevyapp.com", REVIEW
    assert writing.FOLDERS_PATH == "/v1/routine_folders", REVIEW
    assert writing.ROUTINES_PATH == "/v1/routines", REVIEW


def test_the_write_client_has_three_methods_and_no_client_can_write_a_workout() -> None:
    assert public(writing.HevyWritesClient) == FOR_THE_GATE, REVIEW
    clients = (api.HevyApiClient, writing.HevyWritesClient, oauth.HevyOAuthClient)
    about_workouts = {name for one in clients for name in public(one) if "workout" in name}
    assert about_workouts == {"workout", "newest_workouts"}, REVIEW


def public(client: type) -> set[str]:
    return {name for name in vars(client) if not name.startswith("_")}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        *(
            (method, path)
            for method in ("POST", "PUT", "PATCH", "DELETE")
            for path in (
                *("/v1/workouts", "/v1/workouts/workout-1", "/v1/workouts/workout-1/images"),
                *("/v1/exercise_templates", "/v1/body_measurements", "/v1/pinned_notes"),
                *("/v1/routines/../workouts", "/v1/routines/a/b", "/v1/routines/"),
                "/v1/routines?x=1",
            )
        ),
        *(("DELETE", "/v1/routines/routine-1"), ("PUT", "/v1/routines")),
        *(("PUT", "/v1/routines/.."), ("PUT", "/v1/routines/a.b")),
        *(("PUT", "/v1/routine_folders/42"), ("POST", "/v1/routines/routine-1")),
    ],
)
def test_the_transport_refuses_to_change_a_workout_or_anything_else_that_is_not_listed(
    monkeypatch: pytest.MonkeyPatch, method: Any, path: str
) -> None:
    monkeypatch.setattr(transport, "connect", lambda _: pytest.fail("Hevy must not be asked"))
    with pytest.raises(ValueError, match="never changes"):
        transport.send(method, api.HOST, path, {}, max_answer_bytes=1)


def test_the_transport_can_send_three_verbs() -> None:
    assert set(get_args(get_type_hints(transport.send)["method"])) == VERBS_OF_THE_TRANSPORT, REVIEW


@pytest.mark.parametrize(
    ("method", "host", "path"),
    [
        ("POST", "elsewhere.test", "/v1/routines"),
        ("PUT", "elsewhere.test", "/v1/routines/routine-1"),
        ("POST", "hevy.com", "/v1/routines"),
        ("POST", "api.hevyapp.com", "/api/token"),
        # The right text, cut in the wrong place.
        *(
            ("POST", whole[:cut], whole[cut:])
            for whole, cut in (
                *(("api.hevyapp.com/v1/routines", 14), ("api.hevyapp.com/v1/routines", 27)),
                ("hevy.com/api/token", 7),
            )
        ),
    ],
)
def test_the_transport_changes_nothing_at_another_host(
    monkeypatch: pytest.MonkeyPatch, method: Any, host: str, path: str
) -> None:
    monkeypatch.setattr(transport, "connect", lambda _: pytest.fail("Nobody must be asked"))
    with pytest.raises(ValueError, match="never changes"):
        transport.send(method, host, path, {}, max_answer_bytes=1)


def test_only_the_file_that_keeps_them_knows_the_copy_and_what_the_user_had() -> None:
    users = {
        path.name
        for path in SERVER.rglob("*.py")
        if ".venv" not in path.parts
        and not path.is_relative_to(SERVER / "tests")
        and re.search(r"\bHevy(Copy|Before)\b", path.read_text())
    }
    assert users == {"models.py", "copying.py"}


API = "server/hevy/api.py"
OAUTH = "server/hevy/oauth.py"
NEW = "server/hevy/another.py"
WRITING = "server/hevy/writing.py"
DOMAIN = "server/domain/hevy_routines/creating.py"
SEND = 'send("PUT", HOST, "/v1/routines/1", {}, max_answer_bytes=1)'


@pytest.mark.parametrize(
    ("path", "change"),
    [
        (
            NEW,
            'from http.client import HTTPSConnection\nHTTPSConnection("h").request("DELETE", "/")',
        ),
        (NEW, "from http import client"),
        (NEW, "from http import *"),
        (NEW, "import http"),
        (NEW, "import http.client as c"),
        (NEW, "import urllib"),
        (NEW, "from urllib.request import urlopen"),
        (NEW, "from urllib import request"),
        (NEW, "from httpx2 import Client"),
        (NEW, "import httpx2"),
        (NEW, "import httpx"),
        (NEW, "import requests"),
        (NEW, "from requests.sessions import Session"),
        (NEW, "from urllib3 import PoolManager"),
        (NEW, "import aiohttp"),
        (NEW, "import socket, ssl"),
        (API, "import socket"),
        (NEW, "from server.hevy.transport import connect"),
        (API, "from server.hevy.transport import connect"),
        (NEW, "from server.hevy.transport import send"),
        (NEW, "from server.hevy.transport import read_answer"),
        (NEW, "from server.hevy.transport import *"),
        (NEW, "from server.hevy.transport import http"),
        (NEW, "from .transport import send"),
        (NEW, "from . import transport"),
        (NEW, "from server.hevy import transport"),
        (API, "from server.hevy import transport"),
        (NEW, "import server.hevy.transport"),
        (NEW, "from server.hevy.api import send"),
        (NEW, f"from server.hevy import api\napi.{SEND}"),
        (API, "from server.hevy.transport import send as deliver"),
        (API, 'import functools\nfunctools.partial(send, "PUT")'),
        (API, "deliver = send"),
        (API, SEND),
        (API, 'send("POST", HOST, "/v1/workouts", {}, max_answer_bytes=1)'),
        (API, 'send(method="PUT", host=HOST, path="/", headers={}, max_answer_bytes=1)'),
        (API, 'verb = "PUT"\nsend(verb, HOST, "/", {}, max_answer_bytes=1)'),
        (API, 'send("GET", "elsewhere.test", "/", {}, max_answer_bytes=1)'),
        (API, 'def f(HOST):\n    send("GET", HOST, "/", {}, max_answer_bytes=1)'),
        (WRITING, 'send("PUT", HOST, "/v1/workouts/1", {}, max_answer_bytes=1)'),
        (WRITING, 'send("POST", HOST, "/v1/workouts", {}, max_answer_bytes=1)'),
        (WRITING, 'send("PUT", HOST, ROUTINES_PATH, {}, max_answer_bytes=1)'),
        (WRITING, 'send("DELETE", HOST, ROUTINES_PATH, {}, max_answer_bytes=1)'),
        (WRITING, 'ROUTINES_PATH = "/v1/workouts"'),
        (DOMAIN, "from server.hevy.writing import HevyWritesClient"),
        (DOMAIN, "from server.hevy import writing"),
        (DOMAIN, "gate._writes.update_routine(access, 'routine-1', content)"),
        (DOMAIN, "client = gate._writes"),
        (DOMAIN, "HevyWritesStub(hevy).create_routine(access, content)"),
        ("server/api/app.py", "from server.hevy.writing import HevyWritesClient"),
        (OAUTH, 'send("GET", HOST, TOKEN_PATH, {}, max_answer_bytes=1)'),
        (OAUTH, 'send("POST", "api.hevyapp.com", "/v1/workouts", {}, max_answer_bytes=1)'),
        (OAUTH, 'send("POST", "api.hevyapp.com", TOKEN_PATH, {}, max_answer_bytes=1)'),
        (OAUTH, 'send("POST", HOST, "/v1/routines", {}, max_answer_bytes=1)'),
        (OAUTH, 'TOKEN_PATH = "/v1/routines"'),
        (OAUTH, "from server.hevy.api import HOST"),
        (NEW, "import httpcore2"),
        (NEW, "from httpcore import ConnectionPool"),
        (NEW, "import asyncio\nasyncio.open_connection('h', 443)"),
        (NEW, "from asyncio import open_connection"),
        (NEW, "from xmlrpc.client import ServerProxy"),
        (NEW, "from websockets.sync.client import connect"),
        (NEW, "from mcp.client.streamable_http import streamablehttp_client"),
        (NEW, "from starlette.testclient import TestClient"),
        (NEW, "from fastapi.testclient import TestClient"),
        (NEW, "from server.tests.conftest import client"),
        (NEW, "from server import tests"),
        (NEW, "from ..tests import conftest"),
        (TRANSPORT, "import httpx2"),
        (TRANSPORT, f"def write():\n    return {SEND}"),
        (TRANSPORT, 'def write():\n    connect("h").request("PUT", "/")'),
        (TRANSPORT, 'def write(method):\n    connect("h").request(method, "/")'),
        (TRANSPORT, 'http.client.HTTPSConnection("h").putrequest("PUT", "/")'),
        ("server/worker/transport.py", "import http.client"),
        (CLIENT_DOCUMENTS, "import socket"),
        (CLIENT_DOCUMENTS, "import httpx2"),
        (CLIENT_DOCUMENTS, "from server.hevy.transport import send"),
        (CLIENT_DOCUMENTS, 'async def more(writer):\n    writer.write(b"x")'),
        (CLIENT_DOCUMENTS, 'async def more():\n    await asyncio.open_connection("h", 443)'),
        (CLIENT_DOCUMENTS, 'async def more():\n    await asyncio.open_unix_connection("h")'),
        (CLIENT_DOCUMENTS, 'REQUEST = f"POST {1} HTTP/1.1"'),
        (CLIENT_DOCUMENTS, 'REQUEST = "DELETE /v1/routines/1 HTTP/1.1"'),
        (CLIENT_DOCUMENTS, 'HOST = "api.hevyapp.com"'),
        (CLIENT_DOCUMENTS, "from server.domain.accounts.sealing import TokenSealer"),
        (CLIENT_DOCUMENTS, "from server.domain.accounts import models"),
        (CLIENT_DOCUMENTS, "from server.config.settings import Settings"),
        (CLIENT_DOCUMENTS, "from . import deps"),
        (CLIENT_DOCUMENTS, 'MORE = "\\r\\nCookie: c"'),
        (CLIENT_DOCUMENTS, 'MORE = f"{1}\\r\\nAuthorization: Bearer {2}"'),
        (CLIENT_DOCUMENTS, "async def more(writer):\n    writer.writelines([b'x'])"),
        ("server/api/routes/oauth.py", "import asyncio\nasyncio.open_connection('h', 443)"),
        ("server/worker/api.py", "from server.hevy.transport import send"),
        ("server/mcp/tools.py", "from mcp import Client"),
        ("server/mcp/tools.py", "from jwt import PyJWKClient"),
    ],
)
def test_a_new_way_of_writing_is_noticed(path: str, change: str) -> None:
    file = SERVER.parent / path
    before = file.read_text() if file.exists() else ""
    assert problems(path, before) == []
    assert problems(path, f"{before}\n{change}\n") != []


@pytest.mark.parametrize(
    "harmless",
    ["import asyncio", "from http import HTTPStatus", "from urllib.parse import quote"],
)
def test_what_does_not_reach_the_network_is_allowed(harmless: str) -> None:
    assert problems(NEW, harmless) == []


@pytest.mark.parametrize(
    ("there", "instead"),
    [
        ("open_connection(host, 443", 'open_connection("elsewhere.test", 443'),
        ("open_connection(host, 443", "open_connection(other, 443"),
        ("Accept: application/json", "Cookie: c"),
        ("User-Agent: Ninety\\r\\n", "User-Agent: Ninety\\r\\nX-More: 1\\r\\n"),
        ("GET ", "POST "),
    ],
)
def test_the_fetch_of_a_client_document_changed_in_place_is_noticed(
    there: str, instead: str
) -> None:
    source = (SERVER.parent / CLIENT_DOCUMENTS).read_text()
    assert there in source
    assert problems(CLIENT_DOCUMENTS, source.replace(there, instead)) != []
