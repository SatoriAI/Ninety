import logging
from collections.abc import Iterable, Mapping
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect

from server.api.schemas.errors import ErrorBody
from server.domain.accounts.locking import AccountGone

logger = logging.getLogger(__name__)

NEUTRAL_SENTENCE = "Something went wrong. Try again in a moment."


class CodedError(HTTPException):
    """A refusal whose code is not the name of its status."""

    def __init__(
        self,
        status: int,
        detail: str,
        code: str,
        headers: Mapping[str, str] | None = None,
        proposal_id: int | None = None,
    ) -> None:
        super().__init__(status, detail, headers)
        self.code = code
        self.proposal_id = None if proposal_id is None else str(proposal_id)


def error_response(
    status: int,
    detail: str,
    code: str,
    fields: dict[str, list[str]] | None = None,
    headers: Mapping[str, str] | None = None,
    proposal_id: str | None = None,
) -> JSONResponse:
    body = ErrorBody(detail=detail, codes=[code], fields=fields or {}, proposal_id=proposal_id)
    return JSONResponse(body.model_dump(exclude_none=True), status_code=status, headers=headers)


async def handle_http_error(_: Request, error: HTTPException) -> JSONResponse:
    status = error.status_code
    if isinstance(error, CodedError):
        return error_response(
            status,
            error.detail,
            error.code,
            headers=error.headers,
            proposal_id=error.proposal_id,
        )
    code = HTTPStatus(status).name.lower() if status in HTTPStatus else f"http_{status}"
    # FastAPI accepts any `detail`, and an unlisted status without one gets an empty string.
    written = isinstance(error.detail, str) and error.detail != ""
    detail = error.detail if written else NEUTRAL_SENTENCE
    return error_response(status, detail, code, headers=error.headers)


async def handle_invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
    fields = named_fields(error.errors())
    return error_response(422, "The request is not valid.", "invalid_request", fields)


def named_fields(problems: Iterable[Mapping[str, Any]]) -> dict[str, list[str]]:
    fields: dict[str, list[str]] = {}
    for problem in problems:
        # The first part of `loc` is where the value was sent. Malformed JSON has a character
        # offset after it, which is not a field.
        parts = [str(part) for part in problem["loc"][1:] if part != ""]
        if not parts and problem["type"] in ("union_tag_invalid", "union_tag_not_found"):
            # The body as a whole has no name, so the field that says which kind it is gives one.
            parts.append(problem["ctx"]["discriminator"].strip("'"))
        name = ".".join(parts)
        if name and problem["type"] != "json_invalid":
            fields.setdefault(name, []).append(problem["msg"])
    return fields


async def handle_account_gone(_: Request, __: Exception) -> JSONResponse:
    """The answer the next request with this session gets."""
    headers = {"WWW-Authenticate": "Bearer"}
    return error_response(401, "Sign in to continue.", "unauthorized", headers=headers)


async def handle_disconnect(_: Request, __: Exception) -> JSONResponse:
    # Nobody receives this answer. Unhandled, a caller who hangs up would log an error each time.
    return error_response(499, NEUTRAL_SENTENCE, "client_disconnected")


async def handle_unexpected_error(request: Request, _: Exception) -> JSONResponse:
    # The path can carry a token, so only the template is logged. Starlette re-raises after
    # this handler, and the server logs the traceback.
    template = getattr(request.scope.get("route"), "path", "an unmatched route")
    logger.error("Unhandled exception in %s %s", request.method, template)
    return error_response(500, NEUTRAL_SENTENCE, "internal_error")


def install_error_handlers(app: FastAPI) -> None:
    app.exception_handler(HTTPException)(handle_http_error)
    app.exception_handler(RequestValidationError)(handle_invalid_request)
    app.exception_handler(AccountGone)(handle_account_gone)
    app.exception_handler(ClientDisconnect)(handle_disconnect)
    app.exception_handler(Exception)(handle_unexpected_error)
