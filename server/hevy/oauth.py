"""Signing in with Hevy: the consent address and the exchange of its code for tokens."""

import http.client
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
TIMEOUT_SECONDS = 10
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
    # Only the status goes into an error: the body is Hevy's text and can quote the request.
    if status == 429 or status >= 500:
        raise HevyUnavailable(f"The token endpoint answered {status}")
    if status != 200:
        raise HevyError(f"The token endpoint answered {status}")
    try:
        answer = TokenAnswer.model_validate_json(body)
    except ValidationError:
        raise HevyError("The token endpoint answered 200 without usable tokens") from None
    return Grant(
        hevy_user_id=answer.user_id,
        tokens=HevyTokens(answer.access_token, answer.refresh_token),
        expires_in=timedelta(seconds=answer.expires_in),
    )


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
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "User-Agent": "Ninety",
        }
        connection = connect()
        try:
            connection.request("POST", TOKEN_PATH, form, headers)
            response = connection.getresponse()
            body = response.read(MAX_ANSWER_BYTES)
        except (OSError, http.client.HTTPException) as error:
            raise HevyUnavailable(f"No answer from Hevy: {type(error).__name__}") from None
        finally:
            connection.close()
        return read_grant(response.status, body)
