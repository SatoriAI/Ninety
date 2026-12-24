import asyncio
import hmac
import logging
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, event, select
from sqlalchemy.orm import Session
from starlette.types import Message

from server.api.app import create_app
from server.api.routes.webhooks import MAX_BODY_BYTES
from server.config.settings import Settings
from server.domain.accounts.models import Account
from server.domain.webhooks.models import WebhookRecording
from server.worker import clean_up

SECRET = "made-up-client-secret"
# Spaced unlike any JSON library writes it, so a body that was parsed and written again differs.
BODY = b'{ "type":"workout.created",\n "workoutId":"workout-1", "userId":"user-1" }'


def signed(body: bytes, secret: str = SECRET) -> dict[str, str]:
    digest = hmac.new(secret.encode(), body, "sha256").hexdigest()
    return {"hevy-signature": f"sha256={digest}"}


@pytest.fixture
def stored(database: Engine) -> Iterator[Session]:
    with Session(database) as session:
        session.add(Account(hevy_user_id="user-1"))
        session.commit()
        yield session
        session.rollback()
        session.execute(delete(WebhookRecording))
        session.execute(delete(Account))
        session.commit()


def recordings(session: Session) -> Sequence[WebhookRecording]:
    return session.scalars(select(WebhookRecording).order_by(WebhookRecording.id)).all()


@pytest.fixture
def app(monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    monkeypatch.setenv("HEVY_CLIENT_SECRET", SECRET)
    return create_app()


@pytest.fixture
def client_without_secret(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.delenv("HEVY_CLIENT_SECRET", raising=False)
    return TestClient(create_app())


def test_a_signed_delivery_is_recorded_as_it_arrived(client: TestClient, stored: Session) -> None:
    before = datetime.now(UTC)
    response = client.post("/webhooks/hevy", content=BODY, headers=signed(BODY))
    assert (response.status_code, response.json()) == (200, {})
    [row] = recordings(stored)
    assert (row.body, row.signature_valid) == (BODY, True)
    assert (row.hevy_workout_id, row.hevy_user_id) == ("workout-1", "user-1")
    assert before <= row.received_at <= datetime.now(UTC)


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"hevy-signature": ""},
        {"hevy-signature": b"sha256=\xff"},
        {"hevy-signature": signed(BODY)["hevy-signature"].removeprefix("sha256=")},
        signed(BODY, "another-secret"),
        signed(BODY + b" "),
    ],
)
def test_a_delivery_without_a_valid_signature_is_refused_and_not_recorded(
    client: TestClient, stored: Session, headers: dict[str, str]
) -> None:
    response = client.post("/webhooks/hevy", content=BODY, headers=headers)
    assert response.status_code == 401
    assert response.json() == {
        "detail": "The signature is missing or wrong.",
        "codes": ["unauthorized"],
        "fields": {},
    }
    assert recordings(stored) == []


@pytest.mark.parametrize("headers", [{}, signed(BODY), signed(BODY, "another-secret")])
def test_without_a_secret_a_delivery_is_recorded_as_unchecked(
    client_without_secret: TestClient, stored: Session, headers: dict[str, str]
) -> None:
    response = client_without_secret.post("/webhooks/hevy", content=BODY, headers=headers)
    assert (response.status_code, response.json()) == (200, {})
    [row] = recordings(stored)
    assert (row.body, row.signature_valid) == (BODY, None)


def test_a_delivery_about_somebody_without_an_account_is_confirmed_and_not_recorded(
    client: TestClient, stored: Session
) -> None:
    body = BODY.replace(b"user-1", b"user-2")
    response = client.post("/webhooks/hevy", content=body, headers=signed(body))
    assert (response.status_code, response.json()) == (200, {})
    assert recordings(stored) == []


def test_only_headers_on_the_list_are_recorded(client: TestClient, stored: Session) -> None:
    headers = [
        ("Authorization", "Bearer made-up"),
        ("Cookie", "session=made-up"),
        *signed(BODY).items(),
        ("X-Unheard-Of", "made-up"),
        ("User-Agent", "Hevy"),
        ("X-Forwarded-For", "192.0.2.1"),
        ("X-Forwarded-For", "192.0.2.2"),
    ]
    client.post("/webhooks/hevy", content=BODY, headers=headers)
    [row] = recordings(stored)
    assert sorted(row.headers) == [
        ["content-length", str(len(BODY))],
        ["user-agent", "Hevy"],
        ["x-forwarded-for", "192.0.2.1"],
        ["x-forwarded-for", "192.0.2.2"],
    ]


def test_an_unsigned_request_takes_no_database_connection(
    app: FastAPI, client: TestClient, stored: Session
) -> None:
    taken: list[object] = []
    event.listen(app.state.sessions.kw["bind"], "checkout", lambda *_: taken.append(1))
    client.post("/webhooks/hevy", content=BODY)
    assert taken == []
    client.post("/webhooks/hevy", content=BODY, headers=signed(BODY))
    assert taken == [1]


def test_a_caller_who_hangs_up_is_not_an_error(
    app: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    async def hang_up() -> Message:
        return {"type": "http.disconnect"}

    async def ignore(_: Message) -> None: ...

    scope = {"type": "http", "method": "POST", "path": "/webhooks/hevy", "headers": []}
    asyncio.run(app({**scope, "query_string": b""}, hang_up, ignore))
    assert [record for record in caplog.records if record.levelno >= logging.ERROR] == []


def test_the_largest_accepted_body_is_recorded(client: TestClient, stored: Session) -> None:
    body = b"x" * MAX_BODY_BYTES
    assert client.post("/webhooks/hevy", content=body, headers=signed(body)).status_code == 200
    assert [len(row.body) for row in recordings(stored)] == [MAX_BODY_BYTES]


def test_a_larger_body_is_refused_and_not_recorded(client: TestClient, stored: Session) -> None:
    body = b"x" * (MAX_BODY_BYTES + 1)
    response = client.post("/webhooks/hevy", content=body, headers=signed(body))
    assert (response.status_code, response.json()["codes"]) == (413, ["content_too_large"])
    assert recordings(stored) == []


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"not JSON",
        b"\xff\x00",
        b"[" * 5000,
        b'["workout-1", "user-1"]',
        b'{"workoutId": "workout-1"}',
        b'{"workoutId": 1, "userId": 2}',
        b'{"workoutId": "", "userId": "user-1"}',
        b'{"workoutId": "workout-\\u0000", "userId": "user-1"}',
        b'{"workoutId": "workout-1", "userId": "\\ud800"}',
    ],
)
def test_a_body_in_another_shape_is_recorded_without_ids(
    client: TestClient, stored: Session, body: bytes
) -> None:
    response = client.post("/webhooks/hevy", content=body, headers=signed(body))
    assert (response.status_code, response.json()) == (200, {})
    [row] = recordings(stored)
    assert (row.body, row.hevy_workout_id, row.hevy_user_id) == (body, None, None)


def test_the_same_delivery_twice_is_two_recordings(client: TestClient, stored: Session) -> None:
    for _ in range(2):
        client.post("/webhooks/hevy", content=BODY, headers=signed(BODY))
    assert [row.body for row in recordings(stored)] == [BODY, BODY]


def test_the_receiver_is_not_part_of_the_client_contract(app: FastAPI) -> None:
    assert "/webhooks/hevy" not in app.openapi()["paths"]


def test_the_clean_up_deletes_recordings_older_than_14_days(stored: Session) -> None:
    now = datetime.now(UTC)
    ages = {b"kept": timedelta(days=14, minutes=-1), b"expired": timedelta(days=14, minutes=1)}
    stored.add_all(
        WebhookRecording(body=body, headers=[], received_at=now - age) for body, age in ages.items()
    )
    stored.commit()
    clean_up.main()
    assert [row.body for row in recordings(stored)] == [b"kept"]
