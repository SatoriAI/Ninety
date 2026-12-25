"""A server on this machine in the place of an assistant's host, which publishes the document the
authorization endpoint fetches. No test reaches a real host."""

import asyncio
import json
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from server.api import client_documents

HOST = "assistant.test"
CLIENT_ID = f"https://{HOST}/oauth/client.json"
REDIRECT = f"https://{HOST}/callback"


class Assistant:
    """What the host answers, and what it was asked."""

    def __init__(self) -> None:
        self.answers: dict[str, tuple[int, dict[str, str], bytes]] = {}
        self.asked: list[tuple[str, dict[str, str]]] = []
        self.connected: list[tuple[str, int]] = []
        self.seconds_before_answering = 0.0
        self.bytes_read = 0
        self.publish()

    def publish(self, at: str = CLIENT_ID, /, **changed: object) -> None:
        document = {"client_id": at, "client_name": "An assistant", "redirect_uris": [REDIRECT]}
        self.answer(at, json.dumps(document | changed).encode())

    def answer(
        self, client_id: str, body: bytes, status: int = 200, headers: dict[str, str] | None = None
    ) -> None:
        rest = client_id.removeprefix("https://")
        target = rest.removeprefix(rest.split("/")[0].split("?")[0])
        path = target if target.startswith("/") else f"/{target}"
        self.answers[path] = (status, headers or {}, body)


class Counted:
    """The stream the fetch reads from, counting what it took."""

    def __init__(self, reader: asyncio.StreamReader, played: Assistant) -> None:
        self._reader, self._played = reader, played

    async def read(self, most: int) -> bytes:
        arrived = await self._reader.read(most)
        self._played.bytes_read += len(arrived)
        return arrived


@pytest.fixture
def assistant(monkeypatch: pytest.MonkeyPatch) -> Iterator[Assistant]:
    played = Assistant()

    class Endpoint(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            played.asked.append((self.path, {name.lower(): v for name, v in self.headers.items()}))
            time.sleep(played.seconds_before_answering)
            status, headers, body = played.answers.get(self.path, (404, {}, b"{}"))
            if status == 0:
                # Not an answer of HTTP: the bytes as they are.
                self.wfile.write(body)
                return
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_: object) -> None:
            pass

    class Quiet(HTTPServer):
        def handle_error(self, *_: object) -> None:
            """A fetch that gave up has hung up, which is what its test is about."""

    server = Quiet(("127.0.0.1", 0), Endpoint)

    async def open_stream(host: str, port: int) -> tuple[Any, asyncio.StreamWriter]:
        played.connected.append((host, port))
        reader, writer = await asyncio.open_connection("127.0.0.1", server.server_port)
        return Counted(reader, played), writer

    monkeypatch.setattr(client_documents, "open_stream", open_stream)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield played
    server.shutdown()
    thread.join()
    server.server_close()
