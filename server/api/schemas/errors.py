from pydantic import BaseModel


class ErrorBody(BaseModel):
    """Every error the API returns."""

    detail: str
    codes: list[str]
    fields: dict[str, list[str]]
