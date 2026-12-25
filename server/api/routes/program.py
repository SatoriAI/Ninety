from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Body, Depends, HTTPException
from ninety_engine.codec import to_json
from ninety_engine.core import plan
from ninety_engine.program import TrackSlug
from sqlalchemy import select

from server.api.deps import CurrentSession, SessionDep
from server.api.errors import CodedError
from server.api.routes.programs import (
    BoundedRoute,
    named_routine,
    named_tracks,
    read_entered,
    read_preferences,
    read_training_maxes,
    refuse,
    written_preferences,
)
from server.api.routes.proposals import described as described_proposal
from server.api.routes.settings import forbid_storing
from server.api.schemas import program as schemas
from server.api.schemas import proposals as proposal_schemas
from server.api.schemas.programs import (
    DirectTrainingMax,
    EstimatedOneRepMax,
    Preferences,
    ProgramRequest,
    TestedOneRepMax,
)
from server.domain.programs.models import ProgramRoutine
from server.domain.programs.previewing import Refused
from server.domain.programs.reading import read_current_program
from server.domain.programs.standing import standing
from server.domain.proposals import calculating
from server.domain.proposals.calculating import Missing
from server.domain.proposals.listing import holders
from server.domain.proposals.proposing import Conflict, mark_stale, propose

router = APIRouter(
    tags=["program"], route_class=BoundedRoute, dependencies=[Depends(forbid_storing)]
)


def no_program() -> CodedError:
    return CodedError(404, "There is no program yet.", "no_program")


def proposed(
    session: SessionDep, current: CurrentSession, asked: calculating.Asked
) -> proposal_schemas.Proposal:
    """The one way from a request to a proposal, for a user and an assistant alike."""
    answer = propose(session, current.account_id, current.kind, asked, datetime.now(UTC))
    match answer:
        case Refused(fields):
            refuse("body", fields)
        case Missing.PROGRAM:
            raise no_program()
        case Missing.TRACK:
            raise HTTPException(404)
        case Conflict(holder):
            raise CodedError(
                409,
                "Another proposal for this lift waits for a decision. Accept or reject it first.",
                "proposal_pending",
                proposal_id=holder,
            )
        case proposal:
            return described_proposal(session, proposal)


@router.get("/api/v1/program")
def read_program(current: CurrentSession, session: SessionDep) -> schemas.Program:
    """Read the user's program: where each track stands, every routine as planned with each
    weight and its explanation, and whether Hevy holds that plan.

    Hevy: no call.
    Errors: 401 `unauthorized`, 404 `no_program`, 429 `rate_limited`."""
    mark_stale(session, current.account_id, datetime.now(UTC))
    program = read_current_program(session, current.account_id)
    if program is None:
        raise no_program()
    held_by = holders(session, current.account_id)
    written = {
        row.session: row
        for row in session.scalars(
            select(ProgramRoutine).where(ProgramRoutine.account_id == current.account_id)
        )
    }
    routines = []
    for planned in plan(program.definition, program.state, program.prefs):
        row = written[planned.session]
        routines.append(
            schemas.ProgramRoutine(
                **dict(named_routine(program.definition, to_json(planned))),
                hevy=schemas.HevyWrite(row.hevy),
                failure=None if row.failure is None else schemas.RoutineFailure(row.failure),
                written_at=row.written_at,
                change_id=str(row.change_id),
            )
        )
    stands = standing(program.definition, program.state)
    return schemas.Program(
        program=program.definition.slug,
        revision=program.definition.revision,
        demo=program.demo,
        preferences=written_preferences(program.prefs),
        standing=schemas.ProgramStanding(
            cycle=stands.cycle,
            week=stands.week,
            tracks_ahead=stands.tracks_ahead,
            tracks=stands.tracks,
        ),
        next_session=stands.next_session,
        tracks=[
            schemas.ProgramTrack(
                **dict(track),
                pending_proposal_id=str(held_by[track.track]) if track.track in held_by else None,
            )
            for track in named_tracks(program.definition, to_json(program.state))
        ],
        routines=routines,
    )


@router.post("/api/v1/program", status_code=201)
def propose_program(
    current: CurrentSession, asked: ProgramRequest, session: SessionDep
) -> proposal_schemas.Proposal:
    """Prepare a program for the user: every track in week 1 of cycle 1, with training maxes
    entered directly or derived by the server from a one-rep max. Without training maxes the
    program is a demo program, made from sample ones.

    Nothing exists until the proposal is accepted: accepting creates the Ninety folder and
    the routines in Hevy. An account that already has a program gets it replaced, in the same
    routines. It touches every track.

    Hevy: no call.
    Errors: 401 `unauthorized`, 409 `proposal_pending`, 413 `content_too_large`, 422
    `invalid_request`, 429 `rate_limited`."""
    prefs, training_maxes = read_preferences(asked.preferences), read_training_maxes(asked)
    return proposed(session, current, calculating.NewProgram(asked.program, prefs, training_maxes))


@router.post("/api/v1/program/preferences", status_code=201)
def propose_preferences(
    current: CurrentSession, asked: Preferences, session: SessionDep
) -> proposal_schemas.Proposal:
    """Prepare a change of preferences. Every routine is planned again for its track's
    current week; no position changes. It touches every track.

    A bar in another unit changes the unit: every training max is converted, with its line,
    and the plates are sent in the new unit, chosen again and not converted. A change that
    alters no routine is still a proposal, with no routine in its effect.

    Hevy: no call.
    Errors: 401 `unauthorized`, 404 `no_program`, 409 `proposal_pending`, 413
    `content_too_large`, 422 `invalid_request`, 429 `rate_limited`."""
    return proposed(session, current, calculating.NewPreferences(read_preferences(asked)))


@router.post("/api/v1/program/tracks/{track}/training-max", status_code=201)
def propose_training_max(
    track: str,
    current: CurrentSession,
    asked: Annotated[
        DirectTrainingMax | TestedOneRepMax | EstimatedOneRepMax, Body(discriminator="method")
    ],
    session: SessionDep,
) -> proposal_schemas.Proposal:
    """Prepare a new training max for one track, entered directly or derived from a one-rep
    max. The track keeps its position and only its routine is planned again.

    Hevy: no call.
    Errors: 401 `unauthorized`, 404 `no_program`, 404 `not_found` (no such track), 409
    `proposal_pending`, 413 `content_too_large`, 422 `invalid_request`, 429 `rate_limited`."""
    entered = read_entered(asked)
    return proposed(session, current, calculating.NewTrainingMax(TrackSlug(track), entered))


@router.post("/api/v1/program/tracks/{track}/skip", status_code=201)
def propose_skip(
    track: str, current: CurrentSession, session: SessionDep
) -> proposal_schemas.Proposal:
    """Prepare moving one track to its next week without a workout, recorded as skipped.

    Hevy: no call.
    Errors: 401 `unauthorized`, 404 `no_program`, 404 `not_found` (no such track), 409
    `proposal_pending`, 429 `rate_limited`."""
    return proposed(session, current, calculating.Skip(TrackSlug(track)))
