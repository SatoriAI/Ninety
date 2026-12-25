from typing import Annotated

from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    """Every error the API returns."""

    detail: str
    codes: list[str]
    fields: dict[str, list[str]]
    proposal_id: Annotated[
        str | None,
        Field(
            description="The pending proposal that holds the track, the oldest one when several "
            "hold tracks the request touches. Only sent with the code "
            "`proposal_pending`."
        ),
    ] = None
