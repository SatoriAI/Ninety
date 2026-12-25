"""Ninety as the OAuth 2.1 authorization server of its assistants: its metadata, the authorization
endpoint and the token endpoint. They answer in the shapes of their RFCs and are not part of the
REST contract. None of them knows a user: consent is given in the app, through the REST API."""

import logging
import re
from collections.abc import Callable, Coroutine, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from starlette.datastructures import QueryParams
from starlette.exceptions import HTTPException

from server.api.client_documents import ClientDocuments, Unusable
from server.api.deps import SessionDep, SettingsDep
from server.api.rate_limit import RateLimit
from server.api.routes.programs import BoundedRoute
from server.domain.accounts.assistant_addresses import (
    NotStorable,
    carries_an_answer,
    host_of,
    read_address,
)
from server.domain.accounts.assistant_grants import Refused, redeem_code
from server.domain.accounts.assistant_requests import (
    GRANTED,
    STATE,
    Asked,
    store_request,
    with_answer,
)

logger = logging.getLogger(__name__)

METADATA_PATH = "/.well-known/oauth-authorization-server"
AUTHORIZE_PATH = "/oauth/authorize"
TOKEN_PATH = "/oauth/token"
CONSENT_PATH = "/connect"
# What a script of an assistant that runs in a browser reads, from whatever origin it has. Neither
# takes a cookie or a session, so no origin gets at anything of a user's. The authorization
# endpoint is where a browser is sent and never what a script reads, so it stays closed.
READ_BY_SCRIPTS = (METADATA_PATH, TOKEN_PATH)
NOT_KEPT = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
# The second is what OAuth 2.0 asks for beside the first, for a cache that knows only HTTP/1.0.
TOKEN_NOT_KEPT = {"Cache-Control": "no-store", "Pragma": "no-cache"}
AUTHORIZATION_PARAMETERS = (
    "response_type",
    "client_id",
    "redirect_uri",
    "code_challenge",
    "code_challenge_method",
    "state",
    "scope",
    "resource",
)
EXCHANGED = ("code", "code_verifier", "client_id", "redirect_uri")
EVERY_METHOD = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]
# The port of an address, which follows its host and nothing else.
PORT = re.compile(r"\A(https?://[^/?]*?):[0-9]+(?=[/?]|\Z)")

NOT_A_CLIENT = "Ninety cannot be connected to this assistant."
NO_DOCUMENT = "Ninety could not read what this assistant publishes about itself."
NOT_ITS_ADDRESS = "The address this assistant asked to be answered at is not one it publishes."
# What the gate refuses of a request whose client and redirect address are known, in OAuth's
# words. Whatever else it refuses is the client itself, and is answered with a page.
NOT_STORED = {
    "code_challenge": ("invalid_request", "A code_challenge of S256 is required."),
    "scopes": ("invalid_scope", "None of the scopes asked for exists."),
    "resource": ("invalid_target", "The resource is not one this server issues tokens for."),
}
TOKEN_REFUSALS = {
    Refused.INVALID_GRANT: "The code is unknown, spent, expired or another request's.",
    Refused.INVALID_TARGET: "The code was issued for another resource.",
}


class Answered(Exception):
    """An answer in OAuth's shape, decided before the route was reached or in it."""

    def __init__(self, response: Response) -> None:
        self.response = response


def token_error(
    status: int, error: str, description: str, headers: dict[str, str] | None = None
) -> JSONResponse:
    body = {"error": error, "error_description": description}
    return JSONResponse(body, status, {**TOKEN_NOT_KEPT, **(headers or {})})


class OAuthRoute(BoundedRoute):
    """Answers in the endpoint's own shape also where a limit shared with the REST API refuses:
    the rate limit, the wait for a place, the bound of the body.

    What is caught here has become an answer before the transaction of the request ends, so that
    transaction is committed. Every refusal here is raised before anything was written."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def handle_in_its_shape(request: Request) -> Response:
            try:
                response = await handle(request)
            except Answered as answered:
                response = answered.response
            except HTTPException as limit:
                headers = dict(limit.headers or {})
                if self.path == TOKEN_PATH:
                    busy = limit.status_code == 429
                    error = "temporarily_unavailable" if busy else "invalid_request"
                    response = token_error(limit.status_code, error, limit.detail, headers)
                else:
                    response = PlainTextResponse(limit.detail, limit.status_code, headers)
            if self.path in READ_BY_SCRIPTS:
                response.headers["Access-Control-Allow-Origin"] = "*"
            return response

        return handle_in_its_shape


router = APIRouter(route_class=OAuthRoute, include_in_schema=False)
# With a slash more the framework would redirect to the same path on whatever `Host` was sent,
# query and all, before anything is checked. These answer what any unknown machine path does.
slashed = APIRouter(include_in_schema=False)


def said_once(sent: QueryParams, known: Iterable[str]) -> tuple[dict[str, str], set[str]]:
    """The parameters OAuth defines here, and which of them came more than once. One without a
    value counts as not sent, and one OAuth does not define is ignored."""
    said: dict[str, str] = {}
    repeated = set()
    for name, value in sent.multi_items():
        if name in known and value:
            if name in said:
                repeated.add(name)
            said.setdefault(name, value)
    return said, repeated


def with_a_page(host: str, why: str, sentence: str) -> Answered:
    """For a person, and never a redirect: nothing says yet where one could safely go."""
    logger.warning("An authorization request of %s was refused: %s", host, why)
    return Answered(PlainTextResponse(sentence, 400, NOT_KEPT))


def at_the_client(asked: Asked, issuer: str, error: str, description: str) -> Answered:
    logger.warning(
        "An authorization request of %s was refused: %s", host_of(asked.client_id), error
    )
    answer = {"error": error, "error_description": description}
    address = with_answer(asked.redirect_uri, answer, asked.state, issuer)
    # Not a `RedirectResponse`, which escapes what it takes for unsafe: the address is sent as it
    # was stored and shown, character for character.
    return Answered(Response(status_code=303, headers={"Location": address, **NOT_KEPT}))


def names_a_document(client_id: str, host: str) -> bool:
    """Whether the address is the listed host on its default port, with a path of its own that
    every reader takes for the same one: a dot segment is resolved by a browser and sent as it
    is by the fetch, and the root of a host is whatever else is published there."""
    path = client_id.removeprefix(f"https://{host}").partition("?")[0]
    segments = {segment.lower().replace("%2e", ".") for segment in path.split("/")}
    return path.startswith("/") and path != "/" and not segments & {".", ".."}


def without_port(address: str) -> str:
    return PORT.sub(r"\1", address, count=1)


def published(redirect_uri: str, loopback: bool, addresses: tuple[str, ...]) -> bool:
    """As strings, character for character, and neither side made uniform first. The one exception
    is OAuth's own: a program on the user's device listens on a port it gets when it starts, so
    for a loopback address the port is not compared."""
    if redirect_uri in addresses:
        return True
    return loopback and without_port(redirect_uri) in map(without_port, addresses)


async def read_authorization_request(request: Request, settings: SettingsDep) -> Asked:
    """In OAuth's order: until the client and its redirect address are both known a refusal is a
    page, and from then on it goes to the client. The document is waited for here, before the
    request has a place or a connection."""
    sent, repeated = said_once(request.query_params, AUTHORIZATION_PARAMETERS)
    client_id, redirect_uri = sent.get("client_id"), sent.get("redirect_uri")
    try:
        if client_id is None or "client_id" in repeated:
            raise NotStorable("client_id")
        host = read_address(client_id, "client_id").host
        if not names_a_document(client_id, host):
            raise NotStorable("client_id")
    except NotStorable:
        raise with_a_page("a host that cannot be read", "the client ID", NOT_A_CLIENT) from None
    if host not in settings.mcp_client_hosts:
        raise with_a_page(host, "the host is not listed", NOT_A_CLIENT)
    documents: ClientDocuments = request.app.state.client_documents
    try:
        document = await documents.of(client_id, host)
    except Unusable as unusable:
        raise with_a_page(host, f"its document: {unusable}", NO_DOCUMENT) from None
    try:
        if redirect_uri is None or "redirect_uri" in repeated:
            raise NotStorable("redirect_uri")
        address = read_address(redirect_uri, "redirect_uri", loopback_http=True)
        known = published(redirect_uri, address.loopback, document.redirect_uris)
        if not known or carries_an_answer(address.query):
            raise NotStorable("redirect_uri")
    except NotStorable:
        raise with_a_page(host, "the redirect address", NOT_ITS_ADDRESS) from None
    # A state the gate would refuse is refused first and sent back with no answer, this one
    # included: what is not stored as it came is not put into an address either.
    state = sent.get("state")
    unstorable = state is not None and STATE.fullmatch(state) is None
    if unstorable:
        state = None
    # Without a `scope` the narrowest. One that does not exist, or is granted to nobody yet, is
    # dropped beside one that is; when none is left the gate refuses.
    scopes = tuple(
        scope for scope in sent.get("scope", "ninety:read").split(" ") if scope in GRANTED
    )
    asked = Asked(
        client_id=client_id,
        client_name=document.client_name,
        redirect_uri=redirect_uri,
        state=state,
        code_challenge=sent.get("code_challenge", ""),
        scopes=scopes,
        resource=sent.get("resource", settings.mcp_resource),
    )
    if unstorable:
        raise at_the_client(
            asked,
            settings.issuer,
            "invalid_request",
            "The state is over 512 characters or not ASCII.",
        )
    if repeated:
        raise at_the_client(
            asked, settings.issuer, "invalid_request", "A parameter was sent more than once."
        )
    if sent.get("response_type") != "code":
        raise at_the_client(
            asked, settings.issuer, "unsupported_response_type", "Only `code` is supported."
        )
    # A challenge that is missing, or is not one of S256, is the gate's to refuse.
    if sent.get("code_challenge_method") != "S256":
        raise at_the_client(
            asked, settings.issuer, "invalid_request", "code_challenge_method must be S256."
        )
    return asked


@router.get(METADATA_PATH)
async def read_authorization_server(_: RateLimit, settings: SettingsDep) -> dict[str, object]:
    return {
        "issuer": settings.issuer,
        "authorization_endpoint": f"{settings.public_url}{AUTHORIZE_PATH}",
        "token_endpoint": f"{settings.public_url}{TOKEN_PATH}",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none"],
        "scopes_supported": list(GRANTED),
        "client_id_metadata_document_supported": True,
        "authorization_response_iss_parameter_supported": True,
    }


@router.get(AUTHORIZE_PATH)
def authorize(
    _: RateLimit,
    asked: Annotated[Asked, Depends(read_authorization_request)],
    settings: SettingsDep,
    session: SessionDep,
) -> RedirectResponse:
    host = host_of(asked.client_id)
    try:
        handle = store_request(session, asked, datetime.now(UTC), resource=settings.mcp_resource)
    except NotStorable as refused:
        field = str(refused)
        if field not in NOT_STORED:
            raise with_a_page(host, f"its {field} cannot be stored", NOT_A_CLIENT) from None
        raise at_the_client(asked, settings.issuer, *NOT_STORED[field]) from None
    logger.warning("An assistant of %s asked to be connected", host)
    # In the fragment, which no server sees and no referrer carries.
    fragment = urlencode({"request": handle.get_secret_value()})
    return RedirectResponse(f"{settings.public_url}{CONSENT_PATH}#{fragment}", 303, NOT_KEPT)


@dataclass(frozen=True)
class Exchange:
    code: str
    verifier: str
    client_id: str
    redirect_uri: str
    resource: str | None


def refused_token(error: str, description: str) -> JSONResponse:
    logger.warning("A token request was refused: %s", error)
    return token_error(400, error, description)


async def read_token_request(request: Request) -> Exchange:
    """Read before the request has a place, and refused without one when it cannot be an
    exchange. Such a request spends no code: it has not presented one that can be tried."""
    kind = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if kind != "application/x-www-form-urlencoded":
        raise Answered(refused_token("invalid_request", "The body must be a form."))
    # Nothing of the form is stored, so what is not text of ours simply equals nothing.
    form = QueryParams((await request.body()).decode("latin-1"))
    sent, repeated = said_once(form, ("grant_type", "resource", *EXCHANGED))
    if repeated or "grant_type" not in sent:
        description = "A grant_type is required, and every parameter once."
        raise Answered(refused_token("invalid_request", description))
    if sent["grant_type"] != "authorization_code":
        description = "Only authorization_code is supported."
        raise Answered(refused_token("unsupported_grant_type", description))
    if not sent.keys() >= set(EXCHANGED):
        description = f"Required: {', '.join(EXCHANGED)}."
        raise Answered(refused_token("invalid_request", description))
    return Exchange(
        sent["code"],
        sent["code_verifier"],
        sent["client_id"],
        sent["redirect_uri"],
        sent.get("resource"),
    )


@router.post(TOKEN_PATH)
def issue_token(
    _: RateLimit, sent: Annotated[Exchange, Depends(read_token_request)], session: SessionDep
) -> JSONResponse:
    now = datetime.now(UTC)
    outcome = redeem_code(
        session,
        now,
        code=sent.code,
        verifier=sent.verifier,
        client_id=sent.client_id,
        redirect_uri=sent.redirect_uri,
        resource=sent.resource,
    )
    if isinstance(outcome, Refused):
        # The deletion that spent the code is committed before this is sent: one attempt.
        return refused_token(outcome.value, TOKEN_REFUSALS[outcome])
    access = outcome.access
    granted = {
        "access_token": outcome.token.get_secret_value(),
        "token_type": "Bearer",
        "expires_in": int((access.expires_at - now).total_seconds()),
        "scope": " ".join(access.scopes),
    }
    return JSONResponse(granted, headers=TOKEN_NOT_KEPT)


@slashed.api_route(f"{METADATA_PATH}/", methods=EVERY_METHOD)
@slashed.api_route(f"{AUTHORIZE_PATH}/", methods=EVERY_METHOD)
@slashed.api_route(f"{TOKEN_PATH}/", methods=EVERY_METHOD)
async def answer_no_such_path() -> None:
    raise HTTPException(404)
