"""Signing in with Hevy: the consent address and the exchange of its code for tokens."""

import http.client
import socket
import threading
import time
from contextlib import suppress
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError

from server.hevy.errors import HevyError, HevyUnavailable
from server.hevy.webhooks import Identifier

HOST = "hevy.com"
CONSENT_URL = f"https://{HOST}/oauth/authorize"
TOKEN_PATH = "/api/token"
# Of the connection, and of each read after it.
TIMEOUT_SECONDS = 10
# Of the whole exchange: a server that sends a byte now and then never runs into the one above.
DEADLINE_SECONDS = 20
# A documented answer is under 1 kB.
MAX_ANSWER_BYTES = 64 * 1024


@dataclass(frozen=True)
class HevyTokens:
    access: SecretStr
    refresh: SecretStr


@dataclass(frozen=True)
class Grant:
    """What a user gave us by consenting. Hevy also sends a username and a picture: not kept."""

    hevy_user_id: str
    tokens: HevyTokens
    # Of the access token. How long the refresh token lives is not documented.
    expires_in: timedelta


class HevyOAuth(Protocol):
    def consent_url(self, state: str) -> str: ...

    def exchange(self, code: str) -> Grant:
        """Raises only `HevyError` and `HevyUnavailable`, and neither carries a value."""
        ...


class TokenAnswer(BaseModel):
    # A validation error prints what it was given, and here that is a token.
    model_config = ConfigDict(hide_input_in_errors=True)

    access_token: SecretStr = Field(min_length=1)
    refresh_token: SecretStr = Field(min_length=1)
    # Bounded, because it is added to a date.
    expires_in: int = Field(gt=0, le=365 * 24 * 60 * 60)
    user_id: Identifier


def connect() -> http.client.HTTPConnection:
    # Not `urllib`: it would follow a redirect, and this request carries the client secret.
    return http.client.HTTPSConnection(HOST, timeout=TIMEOUT_SECONDS)


def read_grant(status: int, body: bytes) -> Grant:
    # Only the status goes into an error: the body is Hevy's text and can quote the request. For the
    # same reason an error is raised here outside `except`, which would keep the original in it.
    if status == 429 or status >= 500:
        raise HevyUnavailable(f"The token endpoint answered {status}")
    if status != 200:
        raise HevyError(f"The token endpoint answered {status}")
    try:
        answer = TokenAnswer.model_validate_json(body)
    except ValidationError:
        answer = None
    if answer is None:
        raise HevyError("The token endpoint answered 200 without usable tokens")
    return Grant(
        hevy_user_id=answer.user_id,
        tokens=HevyTokens(answer.access_token, answer.refresh_token),
        expires_in=timedelta(seconds=answer.expires_in),
    )


def send(form: str) -> tuple[int, bytes]:
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
        "User-Agent": "Ninety",
    }
    started = time.monotonic()
    late = threading.Event()
    timer = None
    failure = None
    connection = connect()
    try:
        connection.connect()
        # Taken now: `http.client` lets go of the socket before the body is read.
        timer = threading.Timer(
            max(0, started + DEADLINE_SECONDS - time.monotonic()), hang_up, (connection.sock, late)
        )
        timer.start()
        connection.request("POST", TOKEN_PATH, form, headers)
        response = connection.getresponse()
        status, body = response.status, response.read(MAX_ANSWER_BYTES)
    except (OSError, http.client.HTTPException) as error:
        failure = type(error).__name__
    finally:
        if timer is not None:
            timer.cancel()
        connection.close()
    # First, because an answer cut off at the deadline can look like a complete one.
    if late.is_set():
        raise HevyUnavailable("No answer from Hevy before the deadline")
    if failure is not None:
        raise HevyUnavailable(f"No answer from Hevy: {failure}")
    return status, body


def hang_up(connected: socket.socket, late: threading.Event) -> None:
    late.set()
    # The other thread is waiting in a read, which this ends. Hevy can have hung up already.
    with suppress(OSError):
        connected.shutdown(socket.SHUT_RDWR)


class HevyOAuthClient:
    def __init__(self, client_id: str, client_secret: SecretStr, redirect_uri: str) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._redirect_uri = redirect_uri

    def consent_url(self, state: str) -> str:
        query = {"client_id": self._client_id, "redirect_uri": self._redirect_uri, "state": state}
        return f"{CONSENT_URL}?{urlencode(query)}"

    def exchange(self, code: str) -> Grant:
        form = urlencode(
            {
                "grant_type": "authorization_code",
                "code": code,
                "client_id": self._client_id,
                "client_secret": self._client_secret.get_secret_value(),
            }
        )
        return read_grant(*send(form))
