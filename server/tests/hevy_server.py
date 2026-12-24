"""A server on this machine in Hevy's place, for the tests of what goes over the wire."""

import json
import threading
from collections.abc import Callable, Iterator
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from server.hevy import transport


def nothing(*_: object) -> tuple[int, object]:
    return 200, {}


class Hevy:
    """What the server on this machine answers in Hevy's place, and what it was asked."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str, dict[str, str]]] = []
        self.answer: Callable[[str, dict[str, list[str]]], tuple[int, object]] = nothing
        self.bodies: list[str] = []
        self.promised_length: int | None = None

    def lists(self, name: str, *pages: list[object]) -> None:
        def page(_: str, query: dict[str, list[str]]) -> tuple[int, object]:
            number = int(query["page"][0])
            return 200, {"page": number, "page_count": len(pages), name: pages[number - 1]}

        self.answer = page


@pytest.fixture
def hevy(monkeypatch: pytest.MonkeyPatch) -> Iterator[Hevy]:
    played = Hevy()

    class Endpoint(BaseHTTPRequestHandler):
        def answer(self) -> None:
            address = urlsplit(self.path)
            played.asked.append((self.command, self.path, dict(self.headers)))
            length = int(self.headers.get("content-length", 0))
            played.bodies.append(self.rfile.read(length).decode())
            status, body = played.answer(address.path, parse_qs(address.query))
            self.send_response(status)
            if played.promised_length is not None:
                self.send_header("content-length", str(played.promised_length))
            self.end_headers()
            self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = answer

        def log_message(self, *_: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Endpoint)

    def connect(host: str) -> HTTPConnection:
        assert host == "api.hevyapp.com"
        return HTTPConnection("127.0.0.1", server.server_port, timeout=5)

    monkeypatch.setattr(transport, "connect", connect)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield played
    server.shutdown()
    thread.join()
    server.server_close()
