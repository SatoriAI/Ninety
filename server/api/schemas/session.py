from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field


class ReturnTo(StrEnum):
    WEB = "web"


class SessionDelivery(StrEnum):
    TOKEN = "token"


class HevyConnection(StrEnum):
    CONNECTED = "connected"
    RECONNECT_REQUIRED = "reconnect_required"


class SignInRequest(BaseModel):
    challenge: Annotated[
        str,
        Field(
            pattern=r"^[A-Za-z0-9_-]{43}$",
            description="The SHA-256 digest of the verifier, in base64url without padding. The "
            "verifier is a random string the client makes for this sign-in and keeps to itself.",
        ),
    ]
    return_to: Annotated[
        ReturnTo,
        Field(
            description="Where the browser is sent after Hevy. A slug and never a URL: the server "
            "holds the address of each. `web` is the app's `/sign-in/return`."
        ),
    ]


class SignIn(BaseModel):
    authorize_url: Annotated[
        str,
        Field(
            description="Hevy's consent page for this sign-in. The client sends the browser there."
        ),
    ]
    expires_at: Annotated[
        datetime, Field(description="After this the sign-in cannot be completed.")
    ]


class SessionRequest(BaseModel):
    code: Annotated[
        str,
        Field(
            description="The `code` the browser came back with. One attempt spends it, whether or "
            "not the verifier matches."
        ),
    ]
    verifier: Annotated[
        str,
        Field(
            pattern=r"^[A-Za-z0-9._~-]{43,128}$",
            description="The string whose digest was sent to `start_sign_in`.",
        ),
    ]
    delivery: Annotated[
        SessionDelivery,
        Field(
            description="How the client receives the session. `token`: in the response body, for "
            "the client to keep and send as a bearer token. It is a slug so that a second way, a "
            "cookie a page's scripts cannot read, can be added for the web as a new value without "
            "changing any other operation."
        ),
    ]


class Session(BaseModel):
    """The signed-in account, as much as a client needs to choose its first screen."""

    expires_at: Annotated[
        datetime,
        Field(
            description="30 days after the session was created. It is fixed: using the session "
            "does not move it and nothing renews it. After it the user signs in again."
        ),
    ]
    hevy: Annotated[
        HevyConnection,
        Field(
            description="`reconnect_required` when Hevy no longer accepts the stored tokens. What "
            "Ninety holds can still be read; signing in again restores the connection."
        ),
    ]
    deletion_at: Annotated[
        datetime | None,
        Field(
            description="Set while `hevy` is `reconnect_required`: 30 days after access was lost, "
            "when the account and everything stored about the user is deleted unless they sign in "
            "again. `null` otherwise."
        ),
    ]
    program: Annotated[
        str | None, Field(description="The program the account runs; `null` before one.")
    ]


class NewSession(BaseModel):
    token: Annotated[
        str | None,
        Field(
            description="The session token, returned here and nowhere else. Never `null` for the "
            "delivery `token`."
        ),
    ]
    session: Session
