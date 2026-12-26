"""The tools an assistant calls at `/mcp`. Each is a REST operation of the contract: it calls that
operation's route function and returns the contract's model, or a part of it. No tool computes
anything, and none waits for Hevy."""

from collections.abc import Callable
from dataclasses import dataclass
from http import HTTPStatus
from typing import Annotated, Any, cast

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.shared.exceptions import MCPError
from mcp_types import (
    INVALID_PARAMS,
    INVALID_REQUEST,
    CallToolResult,
    InputRequiredResult,
    ToolAnnotations,
)
from pydantic import Field, ValidationError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException

from server.api.deps import AccountRows, read_session_factory
from server.api.errors import CodedError, named_fields
from server.api.paging import Cursor, Limit
from server.api.routes import changes as change_routes
from server.api.routes import program as program_routes
from server.api.routes import proposals as proposal_routes
from server.api.routes import settings as settings_routes
from server.api.routes import workouts as workout_routes
from server.api.routes.programs import MOST_PROBLEMS, cut_problem
from server.api.schemas.changes import Change, ChangePage
from server.api.schemas.program import Program, ProgramRoutine
from server.api.schemas.programs import (
    DirectTrainingMax,
    EstimatedOneRepMax,
    SetPlan,
    TestedOneRepMax,
)
from server.api.schemas.proposals import Proposal, ProposalPage, ProposalStatus
from server.api.schemas.settings import Settings
from server.api.schemas.workouts import Workout, WorkoutPage, WorkoutStatus
from server.domain.accounts.assistant_grants import hold_session
from server.domain.accounts.locking import AccountGone
from server.domain.accounts.models import AccountSession

READ = "ninety:read"
PROPOSE = "ninety:propose"
# Reads the account's own data in Ninety and nothing outside it.
READS = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)
# Not idempotent: the same call again makes a new proposal, and the one before it is stale.
PROPOSES = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False
)
# Of proposals and changes, which hold whole routines, before and after. An assistant has to read
# all it is sent. It can ask for as many as the REST API gives.
FEW = 5


@dataclass(frozen=True)
class Offered:
    function: Callable[..., Any]
    description: str
    annotations: ToolAnnotations
    # All that a call needs. The endpoint refuses one without them before the tool is reached, with
    # the status that lets a client ask for more.
    scopes: tuple[str, ...]


# By the name of its function, which is the only place a tool's name is written. In the order they
# are listed in.
TOOLS: dict[str, Offered] = {}


def offered[Tool: Callable[..., Any]](
    description: str,
    annotations: ToolAnnotations = READS,
    scopes: tuple[str, ...] = (READ,),
) -> Callable[[Tool], Tool]:
    def offer(function: Tool) -> Tool:
        TOOLS[function.__name__] = Offered(function, description, annotations, scopes)
        return function

    return offer


@dataclass(frozen=True)
class Caller:
    """Whose assistant is asking, as the endpoint found it. The token is not among it."""

    account_id: int
    session_id: int
    scopes: tuple[str, ...]


def answer[Answer](
    context: Context, operation: Callable[[AccountSession, Session], Answer]
) -> Answer:
    """Run a route function of the REST API for the assistant's session, in one transaction."""
    request = request_of(context)
    caller: Caller = request.state.assistant
    with read_session_factory(request).begin() as session:
        try:
            # What the endpoint found was true then. This holds until the transaction ends.
            current = hold_session(session, caller.account_id, caller.session_id)
            return operation(current, session)
        except AccountGone:
            # Ended since the endpoint looked: the next request is answered 401.
            raise MCPError(INVALID_REQUEST, "The assistant's access has ended.") from None
        except HTTPException as refused:
            # What the contract names, with its code first, so that the model can act on it.
            unnamed = HTTPStatus(refused.status_code).name.lower()
            code = refused.code if isinstance(refused, CodedError) else unnamed
            holder = refused.proposal_id if isinstance(refused, CodedError) else None
            which = "" if holder is None else f" It is proposal {holder}."
            raise ToolError(f"{code}: {refused.detail}{which}") from None
        except RequestValidationError as invalid:
            raise ToolError(not_valid(list(invalid.errors()))) from None


def request_of(context: Context) -> Request:
    # Over HTTP a request is always there; the type allows for transports that have none.
    return cast(Request, context.request_context.request)


def not_valid(problems: list[dict[str, Any]]) -> str:
    """The 422 of the REST API in a line, with its bounds on what is repeated."""
    fields = named_fields([cut_problem(problem) for problem in problems[:MOST_PROBLEMS]])
    named = [f"{field}: {', '.join(messages)}" for field, messages in fields.items()]
    return "; ".join(["invalid_request: The request is not valid.", *named])


class AssistantTools(MCPServer):
    """What the SDK does around a tool, with Ninety's own refusals. Each tool passes here, under
    the name it was called by, so none can be offered without its scope being checked."""

    async def call_tool(
        self, name: str, arguments: dict[str, Any], context: Context | None = None
    ) -> CallToolResult | InputRequiredResult:
        tool = TOOLS.get(name)
        if tool is None or context is None:
            # The SDK would write the name, which a stranger chose, to the log.
            raise MCPError(INVALID_PARAMS, "There is no such tool.")
        caller: Caller = request_of(context).state.assistant
        if missing(tool.scopes, caller.scopes):
            needed = " ".join(tool.scopes)
            raise ToolError(f"Error executing tool {name}: insufficient_scope: It needs {needed}.")
        try:
            return await super().call_tool(name, arguments, context)
        except UnexpectedToolError:
            # A fault of ours, which can hold values of a row. It stays the SDK's neutral sentence.
            raise
        except ToolError as refused:
            invalid = refused.__cause__
            if not isinstance(invalid, ValidationError):
                raise
            # Of the arguments. The first part of a place is where the value was sent.
            problems = [{**each, "loc": ("arguments", *each["loc"])} for each in invalid.errors()]
            # Its cause stays: with it the SDK logs the names of the fields and no value.
            raise ToolError(f"Error executing tool {name}: {not_valid(problems)}") from invalid


def missing(needed: tuple[str, ...], held: tuple[str, ...]) -> bool:
    return not set(needed) <= set(held)


@offered(
    "The user's 5/3/1 program in Ninety: where each lift stands, and every routine as planned for"
    " Hevy with each weight and the calculation behind it."
)
def get_program(context: Context) -> Program:
    return answer(context, program_routes.read_program)


def next_session(current: AccountSession, session: Session) -> ProgramRoutine:
    program = program_routes.read_program(current, session)
    [routine] = [each for each in program.routines if each.session == program.next_session]
    return routine


@offered(
    "The next session of the user's program, that of the lift furthest behind: its exercises with"
    " every set, each weight with the calculation behind it, and whether Hevy holds this plan."
    " It is one of the routines `get_program` returns. `demo` in `get_program` tells whether the"
    " program is a demo, made from sample training maxes: its weights may then not be the user's"
    " own."
)
def preview_next_session(context: Context) -> ProgramRoutine:
    return answer(context, next_session)


@offered(
    "One set of the next session with the calculation behind its weight, as `preview_next_session`"
    " lists it: the explanation, the percent of the training max and the reps."
    " `demo` in `get_program` tells whether the program is a demo, made from sample training maxes:"
    " the weight may then not be the user's own."
)
def explain_weight(
    context: Context,
    track: Annotated[
        str, Field(description="The `track` of an exercise of the next session, such as `squat`.")
    ],
    set_number: Annotated[
        int,
        Field(
            ge=1, description="Its place in the `sets` of the exercise, warm-ups included, from 1."
        ),
    ],
) -> SetPlan:
    def explained(current: AccountSession, session: Session) -> SetPlan:
        exercises = next_session(current, session).exercises
        sets = [each for one in exercises if one.track == track for each in one.sets]
        if set_number > len(sets):
            raise CodedError(404, "The next session has no such track or set.", "not_found")
        return sets[set_number - 1]

    return answer(context, explained)


@offered(
    "The change log, newest first: every change Ninety made to the program, with the program and"
    " the routines before and after, the calculation, and what became of each write to Hevy."
)
def list_changes(context: Context, cursor: Cursor = None, limit: Limit = FEW) -> ChangePage:
    return answer(
        context,
        lambda current, session: change_routes.list_changes(current, session, cursor, limit),
    )


@offered("One change of the change log, by its ID.")
def read_change(
    context: Context, change_id: Annotated[str, Field(description="As `list_changes` names it.")]
) -> Change:
    return answer(
        context,
        lambda current, session: change_routes.read_change(
            change_id, current, AccountRows(session, current), session
        ),
    )


@offered(
    "Prepare a new training max for one lift and return the proposal: the lift and its routine"
    " before and after, with the calculation. Nothing is written to Hevy and the program does not"
    " move: the proposal waits until the user accepts it in the Ninety app. A finished workout or a"
    " change of the user's for that lift can end it before the user decides. Another proposal of an"
    " assistant for the same lift becomes stale, also when this call is sent twice.",
    PROPOSES,
    (READ, PROPOSE),
)
def propose_training_max(
    context: Context,
    track: Annotated[str, Field(description="The `track` as `get_program` names it.")],
    training_max: Annotated[
        DirectTrainingMax | TestedOneRepMax | EstimatedOneRepMax,
        Field(
            discriminator="method",
            description="Entered directly, or derived by Ninety from a one-rep max that was lifted"
            " or estimated from a set. In the unit of the user's bar.",
        ),
    ],
) -> Proposal:
    return answer(
        context,
        lambda current, session: program_routes.propose_training_max(
            track, current, training_max, session
        ),
    )


@offered(
    "Proposals, newest first: each a calculated change of the program with what it does, and"
    " whether it waits for a decision, was applied, was rejected or is stale."
)
def list_proposals(
    context: Context,
    status: Annotated[
        ProposalStatus | None, Field(description="Only proposals in this status.")
    ] = None,
    cursor: Cursor = None,
    limit: Limit = FEW,
) -> ProposalPage:
    return answer(
        context,
        lambda current, session: proposal_routes.list_proposals(
            current, session, status, cursor, limit
        ),
    )


@offered("One proposal, by its ID, with its status and what it does.")
def read_proposal(
    context: Context,
    proposal_id: Annotated[str, Field(description="As `list_proposals` names it.")],
) -> Proposal:
    def read(current: AccountSession, session: Session) -> Proposal:
        rows = AccountRows(session, current)
        found = proposal_routes.current_proposal(proposal_id, current, rows, session)
        return proposal_routes.read_proposal(found, session)

    return answer(context, read)


@offered(
    "What Ninety decided about each finished workout it was told of, newest first: whether it was"
    " counted, and why not. Exercises and sets are not included; they stay in Hevy."
)
def list_workouts(
    context: Context,
    status: Annotated[
        WorkoutStatus | None, Field(description="Only workouts in this status.")
    ] = None,
    cursor: Cursor = None,
    limit: Limit = 20,
) -> WorkoutPage:
    return answer(
        context,
        lambda current, session: workout_routes.list_workouts(
            current, session, status, cursor, limit
        ),
    )


@offered("What Ninety decided about one finished workout, by Ninety's own ID of it.")
def read_workout(
    context: Context, workout_id: Annotated[str, Field(description="As `list_workouts` names it.")]
) -> Workout:
    return answer(
        context,
        lambda current, session: workout_routes.read_workout(
            workout_id, current, AccountRows(session, current), session
        ),
    )


@offered(
    "The switches of the user's Ninety account: whether changes are applied automatically, whether"
    " an assistant may apply them, and whether Ninety is paused."
)
def read_settings(context: Context) -> Settings:
    return answer(context, settings_routes.read_settings)


def assistant_tools() -> MCPServer:
    """The same list for every token, in one order. Nothing listens for changes: there are none."""
    server = AssistantTools("Ninety", version="1", log_level=None, subscriptions=False)
    for name, tool in TOOLS.items():
        server.add_tool(
            tool.function, name, description=tool.description, annotations=tool.annotations
        )
    return server
