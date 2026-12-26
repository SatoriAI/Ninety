"""How a list is asked for, in the REST API and in the tools of an assistant alike."""

from typing import Annotated

from fastapi import Query

Cursor = Annotated[
    str | None,
    Query(description="`next_cursor` of the page before; absent for the first page."),
]
Limit = Annotated[int, Query(ge=1, le=100, description="The most items to return.")]
