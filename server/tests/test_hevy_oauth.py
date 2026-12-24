import json
import socket
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from http.client import HTTPConnection, HTTPSConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, ClassVar
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import SecretStr

from server.hevy import transport
from server.hevy.errors import HevyAccessRefused, HevyError, HevyUnavailable
from server.hevy.oauth import HevyOAuthClient, read_grant, read_refreshed
from server.hevy.oauth_stub import HevyOAuthStub

# The shape developers.hevy.com documents, with made-up values.
ANSWER = {
    "access_token": "marker-access",
    "token_type": "Bearer",
    "expires_in": 3600,
    "refresh_token": "marker-refresh",
    "user_id": "marker-user",
    "username": "marker-name",
    "profile_pic": "https://example.test/marker-picture.jpg",
}
CLIENT = HevyOAuthClient(
    "client-1", SecretStr("marker-secret"), "https://ninety.test/api/v1/auth/hevy/callback"
)


def assert_nothing_of_hevys(error: BaseException) -> None:
    """Neither in what is printed nor in what a debugger or an error reporter would find."""
    assert error.__cause__ is None
    assert error.__context__ is None
    assert "marker" not in f"{error!r} {error.args}"


class TokenEndpoint(BaseHTTPRequestHandler):
    """Records the request and gives one answer. Runs on this machine, in Hevy's place."""

    status = 200
    headers_sent: ClassVar[dict[str, str]] = {}
    received: ClassVar[list[tuple[str, str, str]]] = []

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["content-length"])).decode()
        self.received.append((self.path, self.headers["content-type"], body))
        self.send_response(self.status)
        for name, value in self.headers_sent.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(json.dumps(ANSWER).encode())

    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch) -> Callable[..., Any]:
    @contextmanager
    def answer_with(status: int, headers: dict[str, str]) -> Iterator[list[tuple[str, str, str]]]:
        received: list[tuple[str, str, str]] = []
        members = {"status": status, "headers_sent": headers, "received": received}
        server = HTTPServer(("127.0.0.1", 0), type("Answer", (TokenEndpoint,), members))
        port = server.server_port
        monkeypatch.setattr(
            transport, "connect", lambda _: HTTPConnection("127.0.0.1", port, timeout=5)
        )
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            yield received
        finally:
            server.shutdown()
            thread.join()
            server.server_close()

    return answer_with


def test_the_consent_address_carries_what_hevy_documents_and_nothing_else() -> None:
    address = urlsplit(CLIENT.consent_url("a state&"))
    assert (
        f"{address.scheme}://{address.netloc}{address.path}" == "https://hevy.com/oauth/authorize"
    )
    assert parse_qs(address.query) == {
        "client_id": ["client-1"],
        "redirect_uri": ["https://ninety.test/api/v1/auth/hevy/callback"],
        "state": ["a state&"],
    }


def test_a_code_is_exchanged_with_a_form_in_the_body(serve: Callable[..., Any]) -> None:
    with serve(200, {}) as received:
        grant = CLIENT.exchange("code-1&")
    [(path, content_type, body)] = received
    assert (path, content_type) == ("/api/token", "application/x-www-form-urlencoded")
    assert parse_qs(body) == {
        "grant_type": ["authorization_code"],
        "code": ["code-1&"],
        "client_id": ["client-1"],
        "client_secret": ["marker-secret"],
    }
    assert grant.hevy_user_id == "marker-user"
    assert grant.tokens.access.get_secret_value() == "marker-access"
    assert grant.tokens.refresh.get_secret_value() == "marker-refresh"
    assert grant.expires_in.total_seconds() == 3600


def test_a_refresh_sends_the_documented_form_and_needs_no_user_in_the_answer(
    serve: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Hevy documents that a refresh does not return the user.
    for field in ("user_id", "username", "profile_pic"):
        monkeypatch.delitem(ANSWER, field)
    with serve(200, {}) as received:
        refreshed = CLIENT.refresh(SecretStr("refresh-1&"))
    [(path, content_type, body)] = received
    assert (path, content_type) == ("/api/token", "application/x-www-form-urlencoded")
    assert parse_qs(body) == {
        "grant_type": ["refresh_token"],
        "refresh_token": ["refresh-1&"],
        "client_id": ["client-1"],
        "client_secret": ["marker-secret"],
    }
    assert refreshed.tokens.access.get_secret_value() == "marker-access"
    assert refreshed.tokens.refresh.get_secret_value() == "marker-refresh"
    assert refreshed.expires_in.total_seconds() == 3600


def test_the_client_secret_does_not_follow_a_redirect(serve: Callable[..., Any]) -> None:
    with serve(307, {"location": "/elsewhere"}) as received, pytest.raises(HevyError):
        CLIENT.exchange("code-1")
    assert [path for path, _, _ in received] == ["/api/token"]


def test_a_silent_hevy_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        impatient = HTTPConnection("127.0.0.1", port, timeout=0.05)
        monkeypatch.setattr(transport, "connect", lambda _: impatient)
        with pytest.raises(HevyUnavailable, match="TimeoutError"):
            CLIENT.exchange("code-1")
    assert impatient.sock is None


@contextmanager
def hevy_that_sends(
    monkeypatch: pytest.MonkeyPatch, *pieces: bytes, pause: float = 0
) -> Iterator[None]:
    """Sends the pieces as they are, after the request arrived, and hangs up."""

    def send_all() -> None:
        # The client hangs up first where that is what is tested.
        with suppress(OSError), listener.accept()[0] as caller:
            request = b""
            # To its last byte: hanging up on an unread request resets the connection instead.
            while not request.endswith(b"client_secret=marker-secret"):
                request += caller.recv(1024)
            for piece in pieces:
                caller.sendall(piece)
                time.sleep(pause)

    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        monkeypatch.setattr(
            transport, "connect", lambda _: HTTPConnection("127.0.0.1", port, timeout=5)
        )
        thread = threading.Thread(target=send_all)
        thread.start()
        yield
        thread.join()


@pytest.mark.parametrize(
    ("answer", "name"),
    [
        (b"marker-status-line\r\n\r\n", "BadStatusLine"),
        (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\nff\r\nmarker", "IncompleteRead"),
        (b"HTTP/1.1 200 OK\r\n" + b"marker: a\r\n" * 200 + b"\r\n", "HTTPException"),
        (b"", "RemoteDisconnected"),
    ],
)
def test_an_answer_that_is_not_http_is_unavailable_and_not_quoted(
    monkeypatch: pytest.MonkeyPatch, answer: bytes, name: str
) -> None:
    with hevy_that_sends(monkeypatch, answer), pytest.raises(HevyUnavailable) as failure:
        CLIENT.exchange("code-1")
    assert str(failure.value) == f"No answer from Hevy: {name}"
    assert_nothing_of_hevys(failure.value)


@pytest.mark.parametrize("head", [b"HTTP/1.1 200 OK\r\nx: ", b"HTTP/1.1 200 OK\r\n\r\n"])
def test_a_hevy_that_drips_is_given_up_at_the_deadline(
    monkeypatch: pytest.MonkeyPatch, head: bytes
) -> None:
    monkeypatch.setattr(transport, "DEADLINE_SECONDS", 0.2)
    before = time.monotonic()
    with (
        hevy_that_sends(monkeypatch, head, *[b" "] * 100, pause=0.05),
        pytest.raises(HevyUnavailable, match="deadline"),
    ):
        CLIENT.exchange("code-1")
    # Dripping to the end would take 5 seconds.
    assert time.monotonic() - before < 2


def test_no_more_than_64_kb_of_an_answer_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    head = b"HTTP/1.1 200 OK\r\n\r\n"
    # Valid JSON, but only to somebody who reads past the spaces.
    body = json.dumps(ANSWER).encode()
    with hevy_that_sends(monkeypatch, head, b" " * 1024, body):
        CLIENT.exchange("code-1")
    with hevy_that_sends(monkeypatch, head, b" " * 64 * 1024, body), pytest.raises(HevyError):
        CLIENT.exchange("code-1")


def test_hevy_is_asked_over_https_with_a_timeout() -> None:
    connection = transport.connect("hevy.com")
    assert isinstance(connection, HTTPSConnection)
    assert (connection.host, connection.timeout) == ("hevy.com", 10)


@pytest.mark.parametrize("status", [429, 500, 503])
def test_an_overloaded_hevy_is_unavailable(status: int) -> None:
    with pytest.raises(HevyUnavailable, match=str(status)) as refusal:
        read_grant(status, json.dumps(ANSWER).encode())
    assert_nothing_of_hevys(refusal.value)


@pytest.mark.parametrize("status", [201, 302, 400, 401, 403])
def test_any_other_status_is_a_refusal(status: int) -> None:
    with pytest.raises(HevyError, match=str(status)) as refusal:
        read_grant(status, json.dumps(ANSWER).encode())
    assert_nothing_of_hevys(refusal.value)


@pytest.mark.parametrize(
    "changes",
    [
        {"access_token": ""},
        {"refresh_token": None},
        {"expires_in": 0},
        {"expires_in": 10**12},
        {"user_id": ""},
        {"user_id": "marker\0user"},
    ],
)
def test_an_answer_without_usable_tokens_is_refused_without_quoting_it(
    changes: dict[str, object],
) -> None:
    with pytest.raises(HevyError) as refusal:
        read_grant(200, json.dumps(ANSWER | changes).encode())
    assert_nothing_of_hevys(refusal.value)


def test_a_grant_never_prints_its_tokens() -> None:
    printed = repr(read_grant(200, json.dumps(ANSWER).encode()))
    for value in ("marker-access", "marker-refresh", "marker-name", "marker-picture"):
        assert value not in printed


def test_a_code_of_the_stub_works_once() -> None:
    stub = HevyOAuthStub("http://localhost/consent")
    code = stub.approve("user-1")
    assert stub.exchange(code).hevy_user_id == "user-1"
    with pytest.raises(HevyError):
        stub.exchange(code)


@pytest.mark.parametrize("status", [400, 401])
@pytest.mark.parametrize(
    "body", [b"", b"marker", b'{"error": "invalid_grant", "marker": 1}', b'{"error": {}}']
)
def test_a_refused_refresh_token_is_told_apart_without_quoting_hevy(
    status: int, body: bytes
) -> None:
    with pytest.raises(HevyAccessRefused, match=str(status)) as refusal:
        read_refreshed(status, body)
    assert_nothing_of_hevys(refusal.value)


@pytest.mark.parametrize(
    ("status", "body"),
    [
        (401, b'{"error": "invalid_client"}'),
        (400, b'{"error": "unauthorized_client"}'),
        (400, b'{"error": "invalid_request"}'),
        (400, b'{"error": "unsupported_grant_type"}'),
        (302, b""),
        (403, b""),
        (404, b""),
        (200, b'{"access_token": "marker"}'),
    ],
)
def test_a_failed_refresh_that_is_not_about_the_token_does_not_blame_it(
    status: int, body: bytes
) -> None:
    with pytest.raises(HevyError, match=str(status)) as refusal:
        read_refreshed(status, body)
    assert not isinstance(refusal.value, HevyAccessRefused)
    assert_nothing_of_hevys(refusal.value)


@pytest.mark.parametrize("status", [429, 500, 503])
def test_an_overloaded_hevy_refuses_no_refresh_token(status: int) -> None:
    with pytest.raises(HevyUnavailable, match=str(status)):
        read_refreshed(status, b"")
