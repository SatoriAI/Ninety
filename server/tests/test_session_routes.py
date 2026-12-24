"""The six session operations over HTTP, signed in through the stand-in for Hevy."""

import json
import logging
from base64 import urlsafe_b64encode
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from html import unescape
from re import findall
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, delete, select, update
from sqlalchemy.orm import Session

from server.api.app import create_app
from server.api.deps import AccountRowsDep
from server.api.rate_limit import REQUESTS_PER_WINDOW, RateLimiter
from server.api.routes import hevy_stub
from server.config.settings import REPOSITORY_ROOT, Settings
from server.domain.accounts.models import Account, AccountSession, HevyConnection, SignIn
from server.hevy import transport
from server.hevy.errors import HevyError, HevyUnavailable
from server.hevy.oauth import Grant, HevyTokens
from server.hevy.oauth_stub import HevyOAuthStub

VERIFIER = "v" * 43
CALLBACK = "/api/v1/auth/hevy/callback"
RETURN = "http://localhost:8810/sign-in/return#"


def challenge_of(verifier: str) -> str:
    return urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")


@pytest.fixture(autouse=True)
def local_settings(monkeypatch: pytest.MonkeyPatch, database: Engine) -> Iterator[None]:
    """Whatever this machine's `.env` holds, these tests never reach Hevy."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for name in Settings.model_fields.keys() - {"database_url"}:
        monkeypatch.delenv(name.upper(), raising=False)
    monkeypatch.setenv("ENVIRONMENT", "local")
    yield
    with Session(database) as session, session.begin():
        session.execute(delete(SignIn))
        session.execute(delete(Account))


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app, raise_server_exceptions=False, follow_redirects=False)


def bearer(token: str) -> dict[str, str]:
    return {"authorization": f"Bearer {token}"}


def refusal(response: httpx2.Response) -> tuple[int, list[str]]:
    assert response.json().keys() == {"detail", "codes", "fields"}
    return response.status_code, response.json()["codes"]


def start(client: TestClient, verifier: str = VERIFIER) -> str:
    """Return the address of the consent page."""
    asked = {"challenge": challenge_of(verifier), "return_to": "web"}
    response = client.post("/api/v1/sign-ins", json=asked)
    assert response.status_code == 201
    return str(response.json()["authorize_url"])


def state_of(address: str) -> str:
    return parse_qs(urlsplit(address).query)["state"][0]


def callback(client: TestClient, **query: str) -> dict[str, str]:
    """Return what the fragment of the return address says."""
    response = client.get(CALLBACK, params=query)
    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith(RETURN)
    return {name: value for name, [value] in parse_qs(location.removeprefix(RETURN)).items()}


def code_for(client: TestClient, user: str = "user-1") -> str:
    state = state_of(start(client))
    stub = client.app.state.hevy  # type: ignore[attr-defined]
    return callback(client, state=state, code=stub.approve(user))["code"]


def create(client: TestClient, code: str, verifier: str = VERIFIER) -> httpx2.Response:
    asked = {"code": code, "verifier": verifier, "delivery": "token"}
    return client.post("/api/v1/session", json=asked)


def sign_in(client: TestClient, user: str = "user-1") -> str:
    response = create(client, code_for(client, user))
    assert response.status_code == 201
    return str(response.json()["token"])


def answer_with(app: FastAPI, monkeypatch: pytest.MonkeyPatch, answer: Grant | Exception) -> None:
    def exchange(_: str) -> Grant:
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(app.state.hevy, "exchange", exchange)


def test_a_browser_signs_in_through_the_consent_page(client: TestClient) -> None:
    before = datetime.now(UTC)
    page = client.get(start(client))
    approve, _ = (unescape(link) for link in findall('href="([^"]+)"', page.text))
    back = client.get(approve)
    returned = client.get(back.headers["location"])
    code = parse_qs(returned.headers["location"].removeprefix(RETURN))["code"][0]
    response = create(client, code)
    assert response.status_code == 201
    created = response.json()
    session = created["session"]
    assert session | {"expires_at": ""} == {
        "expires_at": "",
        "hevy": "connected",
        "deletion_at": None,
        "program": None,
    }
    lifetime = datetime.fromisoformat(session["expires_at"]) - before
    assert timedelta(days=30) <= lifetime < timedelta(days=30, minutes=1)
    assert response.headers["cache-control"] == "no-store"
    read = client.get("/api/v1/session", headers=bearer(created["token"]))
    assert (read.status_code, read.json()) == (200, session)


def test_denying_on_the_consent_page_comes_back_as_access_denied(client: TestClient) -> None:
    page = client.get(start(client))
    _, deny = (unescape(link) for link in findall('href="([^"]+)"', page.text))
    assert client.get(deny).headers["location"] == f"{RETURN}error=access_denied"


@pytest.mark.parametrize(
    ("answer", "slug"),
    [
        (HevyError("status 400"), "sign_in_failed"),
        (HevyUnavailable("status 503"), "hevy_unavailable"),
    ],
)
def test_a_failed_exchange_comes_back_as_its_slug(
    app: FastAPI,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    answer: Exception,
    slug: str,
) -> None:
    answer_with(app, monkeypatch, answer)
    assert callback(client, state=state_of(start(client)), code="hevy-code") == {"error": slug}


@pytest.mark.parametrize(
    ("query", "slug"),
    [
        ({}, "sign_in_expired"),
        ({"code": "hevy-code"}, "sign_in_expired"),
        ({"state": "made-up", "code": "hevy-code"}, "sign_in_expired"),
        ({"state": "made-up\0", "error": "access_denied"}, "sign_in_expired"),
        # Hevy does not document whether `state` comes back with an error.
        ({"error": "access_denied"}, "access_denied"),
        ({"error": "server_error"}, "sign_in_expired"),
    ],
)
def test_a_return_that_names_no_sign_in_is_still_a_redirect(
    client: TestClient, query: dict[str, str], slug: str
) -> None:
    assert callback(client, **query) == {"error": slug}


def test_the_redirect_ignores_the_host_of_the_request_and_sends_no_referrer(
    client: TestClient,
) -> None:
    response = client.get(CALLBACK, headers={"host": "evil.test", "x-forwarded-host": "evil.test"})
    assert response.headers["location"] == f"{RETURN}error=sign_in_expired"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cache-control"] == "no-store"


def test_a_callback_the_client_did_not_start_cannot_become_its_session(
    client: TestClient, database: Engine
) -> None:
    """Login CSRF: the attacker started this sign-in and hands the victim its return address."""
    state = state_of(start(client, verifier="attacker-" + "a" * 40))
    stub: HevyOAuthStub = client.app.state.hevy  # type: ignore[attr-defined]
    code = callback(client, state=state, code=stub.approve("attacker"))["code"]
    assert refusal(create(client, code, verifier=VERIFIER)) == (409, ["sign_in_expired"])
    with Session(database) as session:
        assert session.scalars(select(Account)).all() == []


def test_a_wrong_verifier_spends_the_code(client: TestClient, database: Engine) -> None:
    code = code_for(client)
    assert refusal(create(client, code, verifier="w" * 43)) == (409, ["sign_in_expired"])
    assert refusal(create(client, code)) == (409, ["sign_in_expired"])
    with Session(database) as session:
        assert session.scalars(select(SignIn)).all() == []


def test_a_replayed_an_expired_and_a_made_up_code_are_answered_alike(
    client: TestClient, database: Engine
) -> None:
    replayed, expired = code_for(client), code_for(client)
    assert create(client, replayed).status_code == 201
    with Session(database) as session, session.begin():
        session.execute(update(SignIn).values(expires_at=datetime.now(UTC)))
    answers = [create(client, code) for code in (replayed, expired, "made-up")]
    assert [refusal(answer) for answer in answers] == [(409, ["sign_in_expired"])] * 3
    assert len({answer.text for answer in answers}) == 1


def test_a_value_that_is_not_valid_unicode_is_wrong_like_any_other(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    code = code_for(client)
    for values, expected in (
        ({"code": "\ud800", "verifier": VERIFIER}, (409, ["sign_in_expired"])),
        ({"code": code, "verifier": "\ud800"}, (422, ["invalid_request"])),
    ):
        # Written here, because the test client cannot encode the value. This spells it `\\ud800`.
        body = json.dumps(values | {"delivery": "token"})
        headers = {"content-type": "application/json"}
        response = client.post("/api/v1/session", content=body, headers=headers)
        assert refusal(response) == expected
    returned = client.get(f"{CALLBACK}?state=%ED%A0%80&code=%ED%A0%80")
    assert returned.headers["location"] == f"{RETURN}error=sign_in_expired"
    for token in (b"\xed\xa0\x80", b"\xff"):
        sent = [(b"authorization", b"Bearer " + token)]
        response = client.get("/api/v1/session", headers=sent)
        assert refusal(response) == (401, ["unauthorized"])
    assert "Unhandled exception" not in caplog.text
    assert create(client, code).status_code == 201


@pytest.mark.parametrize(
    ("path", "body", "field"),
    [
        ("/api/v1/sign-ins", {"challenge": "short", "return_to": "web"}, "challenge"),
        ("/api/v1/sign-ins", {"challenge": "c" * 43, "return_to": "https://x.test"}, "return_to"),
        ("/api/v1/sign-ins", {"challenge": "é" * 43, "return_to": "web"}, "challenge"),
        ("/api/v1/sign-ins", {"challenge": "c" * 43 + "\n", "return_to": "web"}, "challenge"),
        ("/api/v1/session", {"code": "c", "verifier": "v", "delivery": "token"}, "verifier"),
        ("/api/v1/session", {"code": "c", "verifier": "é" * 43, "delivery": "token"}, "verifier"),
        ("/api/v1/session", {"code": "c", "verifier": VERIFIER, "delivery": "cookie"}, "delivery"),
    ],
)
def test_a_malformed_request_names_its_field(
    client: TestClient, path: str, body: dict[str, str], field: str
) -> None:
    response = client.post(path, json=body)
    assert refusal(response) == (422, ["invalid_request"])
    assert response.json()["fields"].keys() == {field}


def test_no_hevy_token_or_secret_value_reaches_a_response_or_a_log(
    app: FastAPI,
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    # The test client logs the addresses it asks for, which a server does not.
    for name in ("httpx2", "httpcore2"):
        logging.getLogger(name).setLevel(logging.WARNING)
    tokens = HevyTokens(SecretStr("marker-access"), SecretStr("marker-refresh"))
    answer_with(app, monkeypatch, Grant("user-1", tokens, timedelta(hours=1)))
    state = state_of(start(client))
    back = client.get(CALLBACK, params={"state": state, "code": "marker-hevy-code"})
    code = back.headers["location"].split("code=")[1]
    created = create(client, code)
    token = created.json()["token"]
    read = client.get("/api/v1/session", headers=bearer(token))
    for response in (back, created, read):
        assert "marker" not in f"{response.headers} {response.text}"
    answer_with(app, monkeypatch, RuntimeError("a bug in the exchange"))
    failed = client.get(CALLBACK, params={"state": state_of(start(client)), "code": "marker-code"})
    assert refusal(failed) == (500, ["internal_error"])
    assert "Unhandled exception" in caplog.text
    for value in ("marker", state, code, token):
        assert value not in caplog.text


@pytest.mark.parametrize("name", ["Dockerfile", "Makefile"])
def test_the_server_never_starts_with_an_access_log_or_with_proxy_headers(name: str) -> None:
    """The log would print the query of the callback: Hevy's code and `state`. The headers would
    replace the address of a client with one it made up."""
    starts = [
        line
        for line in (REPOSITORY_ROOT / name).read_text().splitlines()
        if "uvicorn server.api.app" in line
    ]
    assert len(starts) == 1
    assert "--no-access-log" in starts[0]
    assert "--no-proxy-headers" in starts[0]


@pytest.mark.parametrize("header", [None, "Bearer", "Bearer made-up", "Basic made-up", "Bearer é"])
@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/api/v1/session"), ("DELETE", "/api/v1/session"), ("DELETE", "/api/v1/sessions")],
)
def test_without_a_session_every_operation_answers_401(
    client: TestClient, method: str, path: str, header: str | None
) -> None:
    headers = [] if header is None else [(b"authorization", header.encode())]
    response = client.request(method, path, headers=headers)
    assert refusal(response) == (401, ["unauthorized"])
    assert response.headers["www-authenticate"] == "Bearer"


def test_an_expired_session_is_signed_out(client: TestClient, database: Engine) -> None:
    token = sign_in(client)
    with Session(database) as session, session.begin():
        session.execute(update(AccountSession).values(expires_at=datetime.now(UTC)))
    assert refusal(client.get("/api/v1/session", headers=bearer(token))) == (401, ["unauthorized"])


def test_a_lost_connection_says_when_the_account_is_deleted(
    client: TestClient, database: Engine
) -> None:
    token = sign_in(client)
    lost_at = datetime(2026, 12, 1, tzinfo=UTC)
    lost: dict[str, Any] = {"sealed_tokens": None, "key_id": None, "access_expires_at": None}
    with Session(database) as session, session.begin():
        session.execute(update(HevyConnection).values(lost_at=lost_at, **lost))
    read = client.get("/api/v1/session", headers=bearer(token)).json()
    assert (read["hevy"], read["deletion_at"]) == ("reconnect_required", "2026-12-31T00:00:00Z")


def test_signing_out_ends_this_session_only(client: TestClient) -> None:
    first, second = sign_in(client), sign_in(client)
    assert client.delete("/api/v1/session", headers=bearer(first)).status_code == 204
    assert client.get("/api/v1/session", headers=bearer(first)).status_code == 401
    assert client.get("/api/v1/session", headers=bearer(second)).status_code == 200


def test_signing_out_everywhere_ends_every_session_of_the_account(client: TestClient) -> None:
    first, second, other = sign_in(client), sign_in(client), sign_in(client, "user-2")
    assert client.delete("/api/v1/sessions", headers=bearer(first)).status_code == 204
    assert client.get("/api/v1/session", headers=bearer(second)).status_code == 401
    assert client.get("/api/v1/session", headers=bearer(other)).status_code == 200


def test_an_assistant_reads_the_session_and_cannot_sign_out_everywhere(
    client: TestClient, database: Engine
) -> None:
    token = sign_in(client)
    with Session(database) as session, session.begin():
        session.execute(update(AccountSession).values(kind="assistant"))
    assert client.get("/api/v1/session", headers=bearer(token)).status_code == 200
    refused = client.delete("/api/v1/sessions", headers=bearer(token))
    assert refusal(refused) == (403, ["assistant_not_allowed"])
    assert client.get("/api/v1/session", headers=bearer(token)).status_code == 200


def test_an_assistant_can_end_its_own_token_and_no_other(
    client: TestClient, database: Engine
) -> None:
    token = sign_in(client)
    with Session(database) as session, session.begin():
        session.execute(update(AccountSession).values(kind="assistant"))
    other = sign_in(client)
    assert client.delete("/api/v1/session", headers=bearer(token)).status_code == 204
    assert client.get("/api/v1/session", headers=bearer(token)).status_code == 401
    assert client.get("/api/v1/session", headers=bearer(other)).status_code == 200


def test_somebody_elses_row_is_a_404(app: FastAPI, client: TestClient, database: Engine) -> None:
    @app.get("/rows/{row_id}")
    def read_row(rows: AccountRowsDep, row_id: int) -> int:
        return rows.one(AccountSession, AccountSession.id == row_id).id

    mine, _ = sign_in(client, "user-1"), sign_in(client, "user-2")
    with Session(database) as session:
        first, second = session.scalars(select(AccountSession.id).order_by(AccountSession.id))
    assert client.get(f"/rows/{first}", headers=bearer(mine)).json() == first
    for hidden in (second, 0):
        response = client.get(f"/rows/{hidden}", headers=bearer(mine))
        assert refusal(response) == (404, ["not_found"])


def ask_until_limited(client: TestClient, path: str, headers: dict[str, str]) -> int:
    for asked in range(REQUESTS_PER_WINDOW + 5):
        if client.post(path, json={}, headers=headers).status_code == 429:
            return asked
    return -1


@pytest.mark.parametrize("path", ["/api/v1/sign-ins", "/api/v1/session"])
def test_the_operations_without_a_session_allow_20_requests_a_minute(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    clock = 600.0
    monkeypatch.setattr("time.monotonic", lambda: clock)
    assert ask_until_limited(client, path, {}) == 20
    refused = client.post(path, json={})
    assert refusal(refused) == (429, ["rate_limited"])
    assert refused.headers["retry-after"] == "60"
    clock += 60
    assert client.post(path, json={}).status_code == 422


def test_one_operation_does_not_use_up_the_limit_of_another(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Or the minute could turn between two of the requests.
    monkeypatch.setattr("time.monotonic", lambda: 600.0)
    assert ask_until_limited(client, "/api/v1/sign-ins", {}) == 20
    assert create(client, "made-up").status_code == 409


def test_a_forwarded_address_is_not_believed_without_the_setting(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Or the minute could turn between two of the requests.
    monkeypatch.setattr("time.monotonic", lambda: 600.0)
    ask_until_limited(client, "/api/v1/session", {"x-real-ip": "192.0.2.1"})
    other = client.post("/api/v1/session", json={}, headers={"x-real-ip": "192.0.2.2"})
    assert other.status_code == 429


@pytest.mark.parametrize(
    ("first", "second", "shared"),
    [
        ("192.0.2.1", "192.0.2.2", False),
        ("2001:db8:1:1::1", "2001:db8:1:1:ffff::2", True),
        ("2001:db8:1:1::1", "2001:db8:1:2::1", False),
        ("::ffff:192.0.2.1", "192.0.2.1", True),
        ("::ffff:192.0.2.1", "::ffff:192.0.2.2", False),
        # Not addresses, so both are counted by the socket.
        ("made-up-1", "made-up-2", True),
        ("2001:db8:1:1::1%" + "a" * 40, "2001:db8:1:2::1%" + "a" * 40, True),
    ],
)
def test_behind_a_proxy_each_client_has_a_limit_of_its_own(
    monkeypatch: pytest.MonkeyPatch, first: str, second: str, shared: bool
) -> None:
    # Or the minute could turn between two of the requests.
    monkeypatch.setattr("time.monotonic", lambda: 600.0)
    monkeypatch.setenv("BEHIND_PROXY", "true")
    client = TestClient(create_app())
    ask_until_limited(client, "/api/v1/session", {"x-real-ip": first})
    # `X-Forwarded-For` starts with whatever the client sent, so it plays no part.
    headers = {"x-real-ip": second, "x-forwarded-for": first}
    other = client.post("/api/v1/session", json={}, headers=headers)
    assert (other.status_code == 429) == shared


def test_the_limiter_forgets_the_oldest_of_more_than_10_000_addresses() -> None:
    limiter = RateLimiter()
    while limiter.allow("operation", "first"):
        pass
    for number in range(9_999):
        limiter.allow("operation", str(number))
    assert not limiter.allow("operation", "first")
    limiter.allow("operation", "one too many")
    assert limiter.allow("operation", "first")


def test_with_a_client_id_the_browser_goes_to_hevy_and_the_stand_in_is_gone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(transport, "connect", lambda _: pytest.fail("Hevy must not be asked"))
    monkeypatch.setenv("PUBLIC_URL", "http://localhost:9999")
    monkeypatch.setenv("HEVY_CLIENT_ID", "client-1")
    monkeypatch.setenv("HEVY_CLIENT_SECRET", "made-up-secret")
    app = create_app()
    client = TestClient(app)
    address = start(client)
    assert address.startswith("https://hevy.com/oauth/authorize?")
    query = parse_qs(urlsplit(address).query)
    assert query["redirect_uri"] == [f"http://localhost:9999{CALLBACK}"]
    # A mounted path would answer 405 to a method it does not have.
    assert client.post(hevy_stub.CONSENT_PATH).status_code == 404
    # Mounted by mistake, it still refuses.
    app.include_router(hevy_stub.router)
    assert client.get(f"{hevy_stub.CONSENT_PATH}/approve?state=s").status_code == 404


def test_the_stand_in_refuses_outside_a_local_run(app: FastAPI, client: TestClient) -> None:
    app.state.settings = app.state.settings.model_copy(update={"environment": "production"})
    assert client.get(f"{hevy_stub.CONSENT_PATH}/approve?state=s").status_code == 404


def test_the_stand_in_escapes_what_it_was_given(client: TestClient) -> None:
    page = client.get(hevy_stub.CONSENT_PATH, params={"state": '"><script>'})
    assert "<script>" not in page.text
