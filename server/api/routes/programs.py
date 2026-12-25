from collections.abc import Callable, Coroutine, Mapping
from datetime import UTC, datetime
from typing import Annotated, Any, NoReturn

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from ninety_engine import prefs as engine_prefs
from ninety_engine import weights
from ninety_engine.codec import from_json, to_json
from ninety_engine.program import ProgramDefinition
from starlette.datastructures import MutableHeaders
from starlette.types import Message, Receive, Scope, Send

from server.api.rate_limit import RateLimit
from server.api.schemas import programs as schemas
from server.domain.programs.catalogue import PROGRAMS, first_weeks
from server.domain.programs.previewing import Entered, OneRepMax, Preview, Refused
from server.domain.programs.previewing import preview_program as preview

# Twelve plates and four estimated one-rep maxes, indented, are under 3 KB.
MAX_BODY_BYTES = 8 * 1024
# What a refusal says at most. The longest path of the contract has 57 characters.
MOST_PROBLEMS = 20
MOST_PATH_LENGTH = 80
MOST_MESSAGE_LENGTH = 200


def cut(text: str, length: int) -> str:
    return text if len(text) <= length else f"{text[: length - 3]}..."


def cut_problem(problem: dict[str, Any]) -> dict[str, Any]:
    part, *path = problem["loc"]
    return problem | {
        "loc": (part, cut(".".join(map(str, path)), MOST_PATH_LENGTH)),
        "msg": cut(problem["msg"], MOST_MESSAGE_LENGTH),
    }


class BoundedRoute(APIRoute):
    """Bounds what a stranger can make us read, and what a refusal repeats of it."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handle = super().get_route_handler()

        async def handle_within_bounds(request: Request) -> Response:
            read = 0

            # Not a dependency, which would run after FastAPI has read and parsed the body. Counted
            # as it arrives: `Content-Length` can be absent.
            async def receive() -> Message:
                nonlocal read
                message = await request.receive()
                read += len(message.get("body", b""))
                if read > MAX_BODY_BYTES:
                    raise HTTPException(413, "The request body is too large.")
                return message

            try:
                return await handle(Request(request.scope, receive))
            except RequestValidationError as error:
                problems = [cut_problem(problem) for problem in error.errors()[:MOST_PROBLEMS]]
                raise RequestValidationError(problems) from error

        return handle_within_bounds


class UnstoredRoute(BoundedRoute):
    """For what belongs to an account, which stays out of every cache: a `BoundedRoute` whose every
    answer says so, a refusal like a success. A dependency could not, because an exception replaces
    the response it has written to. An error of ours is answered outside every route, without it."""

    async def handle(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_unstored(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        await super().handle(scope, receive, send_unstored)


router = APIRouter(tags=["onboarding"], route_class=BoundedRoute)


def refuse(part: str, fields: Mapping[str, list[str]]) -> NoReturn:
    """The same 422 as for a request that does not have the shape of the contract."""
    raise RequestValidationError(
        [
            {"loc": (part, field), "msg": message, "type": "value_error"}
            for field, messages in fields.items()
            for message in messages
        ]
    )


def offered(program: ProgramDefinition) -> schemas.ProgramOffer:
    return schemas.ProgramOffer(
        program=program.slug,
        revision=program.revision,
        tracks=[
            schemas.TrackOffer(track=track.slug, lift=track.lift, name=track.name)
            for track in program.tracks
        ],
        sessions=[
            schemas.SessionOffer(
                session=session.slug, name=session.name, tracks=list(session.tracks)
            )
            for session in program.sessions
        ],
        weeks=[
            schemas.WeekOffer(week=number, judged=week.judged)
            for number, week in enumerate(first_weeks(program), start=1)
        ],
        tm_ratios=list(program.training_max.ratios),
        supplementals=list(program.supplementals),
        warmup=schemas.WarmupRule(program.warmup.value),
        roundings=[schemas.Rounding(rounding.value) for rounding in engine_prefs.Rounding],
        estimate_max_reps=program.training_max.estimate_max_reps,
        defaults=[
            written_preferences(engine_prefs.default_prefs(program, unit)) for unit in weights.Unit
        ],
    )


def written_preferences(prefs: engine_prefs.UserPrefs) -> schemas.Preferences:
    return schemas.Preferences.model_validate(to_json(prefs))


def read_preferences(preferences: schemas.Preferences) -> engine_prefs.UserPrefs:
    return from_json(engine_prefs.UserPrefs, preferences.model_dump(mode="json"))


def read_entered(
    entered: schemas.DirectTrainingMax | schemas.TestedOneRepMax | schemas.EstimatedOneRepMax,
) -> Entered:
    weight = weights.Weight(entered.weight.amount, weights.Unit(entered.weight.unit))
    match entered:
        case schemas.DirectTrainingMax():
            return weight
        case schemas.TestedOneRepMax():
            return OneRepMax(weight)
        case schemas.EstimatedOneRepMax():
            return OneRepMax(weight, entered.reps)


def read_training_maxes(asked: schemas.ProgramRequest) -> dict[str, Entered] | None:
    if asked.training_maxes is None:
        return None
    return {track: read_entered(entered) for track, entered in asked.training_maxes.items()}


def named_tracks(program: ProgramDefinition, state: Any) -> list[schemas.TrackPosition]:
    """From the engine's JSON form of a state, with the names that only the definition holds."""
    named = {track.slug: {"lift": track.lift, "name": track.name} for track in program.tracks}
    return [
        schemas.TrackPosition.model_validate(track | named[track["track"]])
        for track in state["tracks"]
    ]


def named_routine(program: ProgramDefinition, routine: Any) -> schemas.RoutinePlan:
    """The same for the engine's JSON form of a routine."""
    named = {track.slug: {"lift": track.lift, "name": track.name} for track in program.tracks}
    sessions = {session.slug: session.name for session in program.sessions}
    exercises = [each | named[each["track"]] for each in routine["exercises"]]
    return schemas.RoutinePlan.model_validate(
        {"session": routine["session"], "name": sessions[routine["session"]]}
        | {"exercises": exercises}
    )


def described(planned: Preview) -> schemas.ProgramPreview:
    program = planned.program
    return schemas.ProgramPreview(
        program=program.slug,
        revision=program.revision,
        preferences=written_preferences(planned.prefs),
        tracks=named_tracks(program, to_json(planned.state)),
        routines=[named_routine(program, to_json(routine)) for routine in planned.routines],
    )


@router.get("/api/v1/programs")
def list_programs(
    _: RateLimit,
    cursor: Annotated[
        str | None,
        Query(description="`next_cursor` of the page before; absent for the first page."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100, description="The most items to return.")] = 20,
) -> schemas.ProgramOfferPage:
    """List the programs on offer with the choices each one gives. Needs no session.

    Hevy: no call.
    Errors: 422 `invalid_request`, 429 `rate_limited`."""
    slugs = list(PROGRAMS)
    if cursor is not None and cursor not in slugs:
        refuse("query", {"cursor": ["is not the `next_cursor` of a page"]})
    start = 0 if cursor is None else slugs.index(cursor) + 1
    page = slugs[start : start + limit]
    return schemas.ProgramOfferPage(
        items=[offered(PROGRAMS[slug]) for slug in page],
        next_cursor=page[-1] if start + limit < len(slugs) else None,
    )


@router.post("/api/v1/preview")
def preview_program(_: RateLimit, asked: schemas.PreviewRequest) -> schemas.ProgramPreview:
    """Plan one week of a program from training maxes and preferences, with every
    explanation. Needs no session and no Hevy account. Nothing is stored and nothing is
    written anywhere.

    Hevy: no call.
    Errors: 413 `content_too_large`, 422 `invalid_request`, 429 `rate_limited`."""
    planned = preview(
        asked.program,
        read_preferences(asked.preferences),
        read_training_maxes(asked),
        asked.week,
        datetime.now(UTC),
    )
    if isinstance(planned, Refused):
        refuse("body", planned.fields)
    return described(planned)
