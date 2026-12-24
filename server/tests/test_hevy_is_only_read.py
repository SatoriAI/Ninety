"""Holds rules 3 and 4 of CLAUDE.md in the source: what the server can send to Hevy, and from where.

It stops a change that was written without knowing it, and not somebody who works around it."""

import ast
from collections.abc import Iterator
from pathlib import Path
from typing import get_args, get_type_hints

import pytest

from server.hevy import transport

SERVER = Path(__file__).parents[1]
TRANSPORT = "server/hevy/transport.py"
# The one place that allows a request. Adding a file or a verb here is the review point for rule 3
# (only routines Ninety created) and rule 4 (workouts are read-only): the write path belongs in one
# file of its own, behind the ownership check, and nothing may ever write a workout.
VERBS = {"server/hevy/api.py": {"GET"}, "server/hevy/oauth.py": {"POST"}}
# `POST` is the token request.
VERBS_OF_THE_TRANSPORT = {"GET", "POST"}
FOR_THE_KNOWN_FILES = {"server.hevy.transport.send", "server.hevy.transport.read_answer"}
NETWORK = {
    *("http.client", "urllib.request", "socket"),
    *("aiohttp", "httpx", "httpx2", "requests", "urllib3"),
}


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
    if path == TRANSPORT:
        return problems_of_the_transport(tree)
    found = []
    allowed = VERBS.get(path, set())
    for name, alias in imported(tree, path):
        module, _, last = name.rpartition(".")
        if allowed and alias is None and name in FOR_THE_KNOWN_FILES:
            continue
        # The last one is `send` taken from a file that has it from the transport.
        if (
            reaches_the_network(name)
            or f"{name}.".startswith("server.hevy.transport.")
            or (module.startswith("server.hevy") and last in {"send", "connect", "*"})
        ):
            found.append(f"imports {name}")
    called = {id(node.func): node for node in ast.walk(tree) if isinstance(node, ast.Call)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr == "send":
            found.append("uses send of something")
        if allowed and isinstance(node, ast.Name) and node.id == "send":
            call = called.get(id(node))
            verb = call.args[0] if call and call.args else None
            if not isinstance(verb, ast.Constant) or verb.value not in allowed:
                found.append("sends something else")
    return found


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


def test_only_the_two_known_files_send_and_only_their_verbs() -> None:
    files = {
        path.relative_to(SERVER.parent).as_posix(): path.read_text()
        for path in SERVER.rglob("*.py")
        if ".venv" not in path.parts and not path.is_relative_to(SERVER / "tests")
    }
    # A file that is renamed takes its permission with it only when somebody says so here.
    assert {TRANSPORT, *VERBS} <= set(files)
    found = {path: problems(path, source) for path, source in files.items()}
    assert {path: what for path, what in found.items() if what} == {}


def test_the_transport_can_send_two_verbs() -> None:
    assert set(get_args(get_type_hints(transport.send)["method"])) == VERBS_OF_THE_TRANSPORT


API = "server/hevy/api.py"
NEW = "server/hevy/writing.py"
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
        ("server/hevy/oauth.py", 'send("GET", HOST, "/", {}, max_answer_bytes=1)'),
        (TRANSPORT, f"def write():\n    return {SEND}"),
        (TRANSPORT, 'def write():\n    connect("h").request("PUT", "/")'),
        (TRANSPORT, 'def write(method):\n    connect("h").request(method, "/")'),
        (TRANSPORT, 'http.client.HTTPSConnection("h").putrequest("PUT", "/")'),
        ("server/worker/transport.py", "import http.client"),
        ("server/worker/api.py", "from server.hevy.transport import send"),
    ],
)
def test_a_new_way_of_writing_is_noticed(path: str, change: str) -> None:
    file = SERVER.parent / path
    before = file.read_text() if file.exists() else ""
    assert problems(path, before) == []
    assert problems(path, f"{before}\n{change}\n") != []
