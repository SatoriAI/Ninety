"""The tools an assistant calls at `/mcp`. Each is the REST operation of the contract: it calls
that operation's route function and returns the contract's model. No tool computes anything."""

from collections.abc import Callable
from dataclasses import dataclass
from http import HTTPStatus
from typing import cast

from fastapi import Request
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_REQUEST, ToolAnnotations
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException

from server.api.deps import read_session_factory
from server.api.errors import CodedError
from server.api.routes import program as program_routes
from server.api.routes import settings as settings_routes
from server.api.schemas.program import Program
from server.api.schemas.settings import Settings
from server.domain.accounts.locking import AccountGone
from server.domain.accounts.models import AccountSession

READ = "ninety:read"
# The scope each tool needs, in the order the tools are listed in. The endpoint refuses a call
# without it before the tool is reached, with the status that lets a client ask for more.
SCOPES = {"get_program": READ, "read_settings": READ}
# Reads the account's own data in Ninety and nothing outside it.
READS = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)


@dataclass(frozen=True)
class Caller:
    """Whose assistant is asking, as the endpoint found it. The token is not among it."""

    session_id: int
    scopes: tuple[str, ...]


def answer[Answer](
    context: Context, tool: str, operation: Callable[[AccountSession, Session], Answer]
) -> Answer:
    """Run a route function of the REST API for the assistant's session, in one transaction."""
    # Over HTTP a request is always there; the type allows for transports that have none.
    request = cast(Request, context.request_context.request)
    caller: Caller = request.state.assistant
    if SCOPES[tool] not in caller.scopes:
        raise ToolError(f"insufficient_scope: This needs the scope {SCOPES[tool]}.")
    with read_session_factory(request).begin() as session:
        try:
            current = session.get(AccountSession, caller.session_id)
            if current is None:
                raise AccountGone
            return operation(current, session)
        except AccountGone:
            # Ended since the endpoint looked: the next request is answered 401.
            raise MCPError(INVALID_REQUEST, "The assistant's access has ended.") from None
        except HTTPException as refused:
            # What the contract names, with its code first, so that the model can act on it.
            unnamed = HTTPStatus(refused.status_code).name.lower()
            code = refused.code if isinstance(refused, CodedError) else unnamed
            raise ToolError(f"{code}: {refused.detail}") from None


def assistant_tools() -> MCPServer:
    """The same list for every token, in this order. Nothing listens for changes: there are none."""
    tools = MCPServer("Ninety", version="1", log_level=None, subscriptions=False)

    @tools.tool(
        description="The user's 5/3/1 program in Ninety: where each lift stands, and every routine"
        " as planned for Hevy with each weight and the calculation behind it.",
        annotations=READS,
    )
    def get_program(context: Context) -> Program:
        return answer(context, "get_program", program_routes.read_program)

    @tools.tool(
        description="The switches of the user's Ninety account: whether changes are applied"
        " automatically, whether an assistant may apply them, and whether Ninety is paused.",
        annotations=READS,
    )
    def read_settings(context: Context) -> Settings:
        return answer(context, "read_settings", settings_routes.read_settings)

    return tools
