from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class AssistantScope(StrEnum):
    """What a user allows an assistant. A broader scope includes the narrower ones. The scope
    is the user's answer for one assistant; `Settings.mcp_writes` stays the account's
    switch. A write needs both and is not promised by them: an assistant also accepts and
    undoes nothing before the user's own first write to Hevy, as `accept_proposal` and
    `undo_last_change` say.

    - `ninety:read`: read the program, the proposals, the workouts and the change log.
    - `ninety:propose`: also prepare proposals, and reject the assistant's own. Nothing
      reaches Hevy by it.
    - `ninety:write`: also accept proposals and undo the last change, while `mcp_writes` is
      on. Named for later: no request is granted it yet, so no answer carries it today."""

    READ = "ninety:read"
    PROPOSE = "ninety:propose"
    WRITE = "ninety:write"


ONE_FORM = " Lower case and in ASCII form, an internationalised name in its `xn--` form."

Handle = Annotated[
    str,
    Field(
        pattern=r"^[A-Za-z0-9_-]{43}$", description="The handle from the fragment of `/connect`."
    ),
]


class AssistantRequestHandle(BaseModel):
    request: Handle


class AssistantRequest(BaseModel):
    # Not a docstring, which would put its line break into the contract's one sentence.
    model_config = ConfigDict(
        json_schema_extra={
            "description": "What an assistant asks for, as much as a consent screen shows. "
            "Consent is asked every time, also for an assistant that was approved before."
        }
    )

    client_name: Annotated[
        str,
        Field(
            max_length=60,
            description="The name the assistant gives itself. One line, without control or "
            "direction characters. Plain text that Ninety did not write and cannot vouch for; a "
            "consent screen shows it beside `client_host`, never alone.",
        ),
    ]
    client_host: Annotated[
        str,
        Field(
            max_length=253,
            description="The host the assistant identifies itself from. Always shown." + ONE_FORM,
        ),
    ]
    redirect_host: Annotated[
        str,
        Field(
            max_length=253,
            description="The host the browser is sent to with the answer. Always shown." + ONE_FORM,
        ),
    ]
    redirect_uri: Annotated[
        str,
        Field(
            max_length=512,
            description="The address the browser will be sent to with the answer for this request, "
            "port included: for a hosted client the address it registered, and for a client on the "
            "user's own device whose document registers an address without a port, that address "
            "with the port this request named. Plain text that Ninety did not write; shown as "
            "text, never as a link. `redirect_host` is its host, for the line a person reads "
            "first.",
        ),
    ]
    loopback: Annotated[
        bool,
        Field(
            description="True when the answer goes to a program on the user's own device. Nothing "
            "can prove which program receives it, so a consent screen warns."
        ),
    ]
    scopes: Annotated[
        list[AssistantScope],
        Field(
            description="Every scope the request asks for and an approval grants, each named: a "
            "broader one does not stand for the narrower in this list."
        ),
    ]
    expires_at: Annotated[
        datetime,
        Field(
            description="After this the request cannot be decided. 10 minutes after the assistant "
            "asked."
        ),
    ]


class AssistantDecision(BaseModel):
    request: Handle
    approve: Annotated[
        bool,
        Field(
            strict=True,
            description="True to connect the assistant with the scopes "
            "`look_up_assistant_request` showed; false to refuse. A string or a number in its "
            "place is refused.",
        ),
    ]


class AssistantRedirect(BaseModel):
    redirect_to: Annotated[
        str,
        Field(
            description="Where the client sends the browser now: the assistant's redirect "
            "address, carrying `code`, `state` and `iss` after an approval, or "
            "`error=access_denied`, `state` and `iss` after a refusal. Built by the server; the "
            "client follows it unchanged and keeps nothing of it."
        ),
    ]


class Assistant(BaseModel):
    """One assistant the user connected. Nothing else about the assistant is stored."""

    id: str
    client_name: Annotated[
        str,
        Field(
            max_length=60,
            description="The name the assistant gave itself, as it was shown when the user "
            "approved. One line, without control or direction characters. Plain text that Ninety "
            "did not write; shown beside `client_host`, never alone.",
        ),
    ]
    client_host: Annotated[
        str,
        Field(
            max_length=253,
            description="The host the assistant identified itself from." + ONE_FORM,
        ),
    ]
    scopes: Annotated[
        list[AssistantScope],
        Field(
            description="What the user allowed this assistant: every scope, each named. A broader "
            "one does not stand for the narrower in this list."
        ),
    ]
    created_at: Annotated[datetime, Field(description="When the assistant was connected.")]
    expires_at: Annotated[
        datetime,
        Field(
            description="30 days after the user approved. It is fixed: nothing renews it. After "
            "it the assistant asks again and the user decides again."
        ),
    ]


class AssistantPage(BaseModel):
    items: Annotated[list[Assistant], Field(description="Newest first, by Ninety's own ID.")]
    next_cursor: Annotated[str | None, Field(description="`null` on the last page.")]
