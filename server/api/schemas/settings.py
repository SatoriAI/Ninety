from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class Settings(BaseModel):
    """Switches of the account. None of them is a change to Hevy, so none is a proposal."""

    # `"off"` and `0` are not read as an answer to whether something may write without asking.
    model_config = ConfigDict(strict=True)

    automatic: Annotated[
        bool,
        Field(
            description="When true the server accepts the proposal a workout gives, without "
            "asking. Each such write is in the change log with its calculation and can be undone. "
            "What the user or an assistant proposes always waits for an acceptance. False for a "
            "new account."
        ),
    ]
    mcp_writes: Annotated[
        bool,
        Field(
            description="When true an assistant may accept any proposal that exists, whatever its "
            "origin, except the first change of the account, and undo the last change, both once "
            "a change the user accepted has written to Hevy. When false it may do neither. Either "
            "way it can read, prepare proposals, and reject or replace its own and no other. False "
            "for a new account."
        ),
    ]
    paused: Annotated[
        bool,
        Field(
            description="When true no workout is judged: it is recorded as held with `paused`, and "
            "can be recalculated afterwards."
        ),
    ]
