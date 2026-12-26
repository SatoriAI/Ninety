"""Where an assistant reaches the tools: `/mcp`, and what that address says about itself.

The MCP SDK serves the protocol. What comes before it is here: whose token it is, a place for the
request, and the scope of the tool that is called. None of it is part of the REST contract."""

import logging
from contextlib import AsyncExitStack
from datetime import UTC, datetime

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.security.utils import get_authorization_scheme_param
from mcp.server.transport_security import TransportSecurityMiddleware, TransportSecuritySettings
from pydantic_core import from_json
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from server.api.admission import current_admission
from server.api.deps import SettingsDep, read_session_factory
from server.api.rate_limit import RateLimit
from server.api.routes.oauth import EVERY_METHOD
from server.config.settings import Settings
from server.domain.accounts.assistant_grants import Access, find_access
from server.domain.accounts.assistant_requests import GRANTED
from server.mcp.tools import READ, TOOLS, Caller, missing

logger = logging.getLogger(__name__)

MCP_PATH = "/mcp"
METADATA_PATH = "/.well-known/oauth-protected-resource/mcp"
# The largest call of a tool is a few hundred bytes. This bounds what a stranger makes us read.
MAX_BODY_BYTES = 64 * 1024

router = APIRouter(include_in_schema=False)


@router.get(METADATA_PATH)
async def read_protected_resource(_: RateLimit, settings: SettingsDep) -> dict[str, object]:
    """RFC 9728. The same two strings as in the authorization server's metadata and in `iss`."""
    return {
        "resource": settings.mcp_resource,
        "authorization_servers": [settings.issuer],
        "scopes_supported": list(GRANTED),
        "bearer_methods_supported": ["header"],
    }


# With a slash more the framework would redirect to whatever `Host` was sent, as for the OAuth
# paths: these answer what any unknown machine path does.
@router.api_route(f"{MCP_PATH}/", methods=EVERY_METHOD)
@router.api_route(f"{METADATA_PATH}/", methods=EVERY_METHOD)
async def answer_no_such_path() -> None:
    raise HTTPException(404)


def transport_security(settings: Settings) -> TransportSecuritySettings:
    """Only the host browsers and assistants reach Ninety by, and no origin at all: no client that
    runs in a page is supported, so a request that names an origin is somebody else's page."""
    host = settings.public_url.partition("://")[2]
    # A local run is reached at the port of the API or through the app's own server.
    names = ("localhost", "127.0.0.1", "[::1]") if settings.environment == "local" else ()
    local = [f"{name}{port}" for name in names for port in ("", ":*")]
    return TransportSecuritySettings(allowed_hosts=[host, *local], allowed_origins=[])


class McpRoute(Route):
    """Says in the scope which route was taken, as the routes of the API do: an error of ours is
    logged with it."""

    async def handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        scope["route"] = self
        await super().handle(scope, receive, send)


class McpEndpoint:
    """The door in front of the SDK's endpoint, in the order that costs least first: the host and
    the origin, a token at all, the size of the body, a place, whose token it is, the scope."""

    def __init__(self, tools: ASGIApp, settings: Settings) -> None:
        self._tools = tools
        self._security = TransportSecurityMiddleware(transport_security(settings))
        self._metadata = f"{settings.public_url}{METADATA_PATH}"
        self._resource = settings.mcp_resource

    def refusal(self, status: int, error: str | None, description: str, scope: str) -> Response:
        """RFC 6750: a challenge that says where the authorization server is found and which
        scope to ask for. Without a token it names no error."""
        said = [f'error="{error}"', f'error_description="{description}"'] if error else []
        challenge = [*said, f'resource_metadata="{self._metadata}"', f'scope="{scope}"']
        body = {"error": error or "invalid_token", "error_description": description}
        return JSONResponse(body, status, {"WWW-Authenticate": f"Bearer {', '.join(challenge)}"})

    def look_up(self, request: Request, token: str) -> Access | None:
        """In a thread, in a transaction of its own that ends before a tool begins one."""
        with read_session_factory(request).begin() as session:
            return find_access(session, token, self._resource, datetime.now(UTC))

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_unstored(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        try:
            await self.answer(Request(scope, receive), send_unstored)
        except HTTPException as refused:
            # Answered in the API's own shape and outside this function, by its error handler.
            refused.headers = {**(refused.headers or {}), "Cache-Control": "no-store"}
            raise

    async def answer(self, request: Request, send: Send) -> None:
        refused = await self._security.validate_request(request)
        scheme, token = get_authorization_scheme_param(request.headers.get("authorization"))
        if refused is None and (scheme.lower() != "bearer" or not token):
            # Before anything is read or looked up: a stranger costs no place and no query.
            refused = self.refusal(401, None, "A token of Ninety is required.", READ)
        if refused is not None:
            await refused(request.scope, request.receive, send)
            return
        body = await read_bounded(request)
        admission = current_admission()
        async with AsyncExitStack() as place:
            await place.enter_async_context(
                admission.admit(admission.transactions, request, admission.assistants)
            )

            async def send_without_a_place(message: Message) -> None:
                # Given back as the answer begins, so that a client that reads slowly does not
                # keep it. By then nothing uses the database any more.
                await place.aclose()
                await send(message)

            access = await run_in_threadpool(self.look_up, request, token)
            # For the admission of the next requests with this token.
            request.state.account_id = access.account_id if access else None
            if access is None:
                logger.warning("A request to the MCP endpoint was refused: no such access")
                refused = self.refusal(401, "invalid_token", "The token is not valid here.", READ)
            elif (needed := scopes_to_ask_for(body, access.scopes)) is not None:
                logger.warning("Account %s: an assistant lacks %s", access.account_id, needed)
                refused = self.refusal(403, "insufficient_scope", "The tool needs it.", needed)
            else:
                request.state.assistant = Caller(
                    access.account_id, access.session_id, access.scopes
                )
            answering = self._tools if refused is None else refused
            await answering(request.scope, replayed(body, request.receive), send_without_a_place)


async def read_bounded(request: Request) -> bytes:
    """Counted as it arrives: `Content-Length` can be absent."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY_BYTES:
            raise HTTPException(413, "The request body is too large.")
    return bytes(body)


def replayed(body: bytes, receive: Receive) -> Receive:
    """The body once more for whoever comes next, then what the client still sends."""
    messages = [{"type": "http.request", "body": body, "more_body": False}]

    async def receive_again() -> Message:
        return messages.pop() if messages else await receive()

    return receive_again


def scopes_to_ask_for(body: bytes, held: tuple[str, ...]) -> str | None:
    """All that the call in this body needs, when the token lacks any of it. A body that is no call,
    or names no tool there is, needs none here. The SDK takes one message, never a list."""
    try:
        # As the SDK reads it, so that both see the same call. `json` also gives up on a deeply
        # nested body with an error of another kind.
        asked = from_json(body)
    except ValueError:
        return None
    if not isinstance(asked, dict) or asked.get("method") != "tools/call":
        return None
    params = asked.get("params")
    name = params.get("name") if isinstance(params, dict) else None
    tool = TOOLS.get(name) if isinstance(name, str) else None
    if tool is None or not missing(tool.scopes, held):
        return None
    # All of them and not only the missing one: a client can ask again for exactly what it reads
    # here, and would lose the rest.
    return " ".join(tool.scopes)
