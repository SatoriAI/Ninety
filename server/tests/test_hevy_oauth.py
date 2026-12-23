import json
import socket
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPSConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, ClassVar
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import SecretStr

from server.hevy import oauth
from server.hevy.errors import HevyError, HevyUnavailable
from server.hevy.oauth import HevyOAuthClient, read_grant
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
        monkeypatch.setattr(oauth, "connect", lambda: HTTPConnection("127.0.0.1", port, timeout=5))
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


def test_the_client_secret_does_not_follow_a_redirect(serve: Callable[..., Any]) -> None:
    with serve(307, {"location": "/elsewhere"}) as received, pytest.raises(HevyError):
        CLIENT.exchange("code-1")
    assert [path for path, _, _ in received] == ["/api/token"]


def test_a_silent_hevy_is_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    with socket.create_server(("127.0.0.1", 0)) as listener:
        port = listener.getsockname()[1]
        impatient = HTTPConnection("127.0.0.1", port, timeout=0.05)
        monkeypatch.setattr(oauth, "connect", lambda: impatient)
        with pytest.raises(HevyUnavailable, match="TimeoutError"):
            CLIENT.exchange("code-1")


def test_hevy_is_asked_over_https_with_a_timeout() -> None:
    connection = oauth.connect()
    assert isinstance(connection, HTTPSConnection)
    assert (connection.host, connection.timeout) == ("hevy.com", 10)


@pytest.mark.parametrize("status", [429, 500, 503])
def test_an_overloaded_hevy_is_unavailable(status: int) -> None:
    with pytest.raises(HevyUnavailable, match=str(status)):
        read_grant(status, b"")


@pytest.mark.parametrize("status", [201, 302, 400, 401, 403])
def test_any_other_status_is_a_refusal(status: int) -> None:
    with pytest.raises(HevyError, match=str(status)):
        read_grant(status, json.dumps(ANSWER).encode())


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
    assert refusal.value.__suppress_context__
    assert "marker" not in f"{refusal.value} {refusal.value.__context__}"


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
