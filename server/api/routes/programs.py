from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Annotated, Any, NoReturn

from fastapi import APIRouter, Query
from fastapi.exceptions import RequestValidationError
from ninety_engine import prefs as engine_prefs
from ninety_engine import weights
from ninety_engine.codec import from_json, to_json
from ninety_engine.program import ProgramDefinition

from server.api.rate_limit import RateLimit
from server.api.schemas import programs as schemas
from server.domain.programs.catalogue import PROGRAMS, first_weeks
from server.domain.programs.previewing import Entered, OneRepMax, Preview, Refused
from server.domain.programs.previewing import preview_program as preview

router = APIRouter(tags=["onboarding"])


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


def described(planned: Preview) -> schemas.ProgramPreview:
    """The engine's own JSON form, with the names that only the definition holds."""
    program = planned.program
    named = {track.slug: {"lift": track.lift, "name": track.name} for track in program.tracks}
    sessions = {session.slug: session.name for session in program.sessions}
    state: Any = to_json(planned.state)
    routines: list[Any] = [to_json(routine) for routine in planned.routines]
    for routine in routines:
        routine["name"] = sessions[routine["session"]]
        routine["exercises"] = [each | named[each["track"]] for each in routine["exercises"]]
    return schemas.ProgramPreview(
        program=program.slug,
        revision=program.revision,
        preferences=written_preferences(planned.prefs),
        tracks=[
            schemas.TrackPosition.model_validate(track | named[track["track"]])
            for track in state["tracks"]
        ],
        routines=[schemas.RoutinePlan.model_validate(routine) for routine in routines],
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
    Errors: 422 `invalid_request`, 429 `rate_limited`."""
    entered = asked.training_maxes
    planned = preview(
        asked.program,
        read_preferences(asked.preferences),
        None if entered is None else {slug: read_entered(each) for slug, each in entered.items()},
        asked.week,
        datetime.now(UTC),
    )
    if isinstance(planned, Refused):
        refuse("body", planned.fields)
    return described(planned)
