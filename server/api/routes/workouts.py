from datetime import UTC, datetime
from typing import Annotated, NoReturn

from fastapi import APIRouter, Depends, HTTPException, Query
from ninety_engine.program import TrackSlug
from ninety_engine.state import Outcome

from server.api.deps import (
    AccountRowsDep,
    CurrentCaller,
    CurrentSession,
    HevyDoorDep,
    SessionDep,
    SessionFactoryDep,
    UserCaller,
)
from server.api.errors import CodedError
from server.api.routes.program import no_program
from server.api.routes.programs import BoundedRoute, refuse
from server.api.routes.proposals import described as described_proposal
from server.api.routes.proposals import described_effect, described_verdict, read_id
from server.api.routes.settings import forbid_storing
from server.api.schemas import proposals as proposal_schemas
from server.api.schemas import workouts as schemas
from server.domain.changes.automatic import ninety_accepts
from server.domain.changes.replacing import in_hevy
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.programs.previewing import Refused
from server.domain.proposals.calculating import Missing
from server.domain.proposals.models import Proposal
from server.domain.proposals.proposing import Conflict, mark_stale
from server.domain.workouts import simulating
from server.domain.workouts.asking import NotAnswered
from server.domain.workouts.counting import NotCounted, propose_count
from server.domain.workouts.dry_running import dry_run as judge_only
from server.domain.workouts.judging import Accept
from server.domain.workouts.models import Workout
from server.domain.workouts.recalculating import recalculate_new, recalculate_one
from server.domain.workouts.viewing import WorkoutView, newest_workouts, view

router = APIRouter(
    tags=["workouts"], route_class=BoundedRoute, dependencies=[Depends(forbid_storing)]
)


async def read_hevy_account(
    caller: CurrentCaller, sessions: SessionFactoryDep, door: HevyDoorDep
) -> HevyAccount:
    return door.account(sessions, caller.account_id)


HevyAccountDep = Annotated[HevyAccount, Depends(read_hevy_account)]


async def read_accept(caller: UserCaller, sessions: SessionFactoryDep, door: HevyDoorDep) -> Accept:
    """What automatic mode does with a workout the user has asked for."""
    return ninety_accepts(door.gate, lambda: datetime.now(UTC), sessions, caller.account_id)


AcceptDep = Annotated[Accept, Depends(read_accept)]


def described(workout: WorkoutView) -> schemas.Workout:
    return schemas.Workout(
        id=str(workout.id),
        source=schemas.WorkoutSource(workout.source),
        started_at=workout.started_at,
        status=schemas.WorkoutStatus(workout.status),
        held=None if workout.held is None else schemas.WorkoutHeld(workout.held),
        verdicts=[described_verdict(each) for each in workout.verdicts],
        proposal_id=None if workout.proposal_id is None else str(workout.proposal_id),
        can_count=workout.can_count,
        can_recalculate=workout.can_recalculate,
    )


def pending(proposal_id: int) -> CodedError:
    return CodedError(
        409,
        "A proposal for this lift or this workout waits for a decision. Accept or reject it first.",
        "proposal_pending",
        proposal_id=proposal_id,
    )


def closed() -> CodedError:
    return CodedError(409, "This cannot be done with the workout as it stands.", "workout_closed")


def refuse_reading(reason: NotAnswered) -> NoReturn:
    match reason:
        case NotAnswered.NO_PROGRAM:
            raise no_program()
        case NotAnswered.NOT_FOUND:
            raise HTTPException(404)
        case NotAnswered.CLOSED:
            raise closed()
        case NotAnswered.NO_WORKOUT:
            raise CodedError(404, "Hevy has no such workout.", "no_workout")
        case NotAnswered.HEVY_NOT_CONNECTED:
            raise CodedError(
                403, "Hevy no longer lets Ninety in. Sign in again.", "hevy_not_connected"
            )
        case NotAnswered.HEVY_UNAVAILABLE:
            raise CodedError(
                503,
                "Hevy cannot be reached. Nothing was changed. Try again later.",
                "hevy_unavailable",
            )


@router.get("/api/v1/workouts")
def list_workouts(
    current: CurrentSession,
    session: SessionDep,
    status: Annotated[
        schemas.WorkoutStatus | None, Query(description="Only workouts in this status.")
    ] = None,
    cursor: Annotated[
        str | None,
        Query(description="`next_cursor` of the page before; absent for the first page."),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100, description="The most items to return.")] = 20,
) -> schemas.WorkoutPage:
    """List what Ninety decided about each workout it was told of, newest first: by Ninety's
    own ID, the last one recorded first, and not by when the workout started.

    Hevy: no call.
    Errors: 401 `unauthorized`, 422 `invalid_request`, 429 `rate_limited`."""
    before = None if cursor is None else read_id(cursor)
    if cursor is not None and before is None:
        refuse("query", {"cursor": ["is not the `next_cursor` of a page"]})
    mark_stale(session, current.account_id, datetime.now(UTC))
    found = newest_workouts(
        session, current.account_id, limit + 1, None if status is None else status.value, before
    )
    page = found[:limit]
    return schemas.WorkoutPage(
        items=[described(one) for one in view(session, current.account_id, page)],
        next_cursor=str(page[-1].id) if len(found) > limit else None,
    )


@router.get("/api/v1/workouts/{workout_id}")
def read_workout(
    workout_id: str, current: CurrentSession, rows: AccountRowsDep, session: SessionDep
) -> schemas.Workout:
    """Read what Ninety decided about one workout.

    Hevy: no call.
    Errors: 401 `unauthorized`, 404 `not_found`, 429 `rate_limited`."""
    mark_stale(session, current.account_id, datetime.now(UTC))
    workout = rows.one(Workout, Workout.id == read_id(workout_id))
    [answer] = view(session, current.account_id, [workout])
    return described(answer)


@router.post("/api/v1/workouts/{workout_id}/count", status_code=201)
def propose_count_anyway(
    workout_id: str, current: CurrentSession, asked: schemas.CountRequest, session: SessionDep
) -> proposal_schemas.Proposal:
    """Prepare counting a held workout anyway, with the outcome the user chose. The week is
    then counted by hand: no logged set is stored or quoted. After such a count was undone,
    the workout can be counted by hand again while `can_count` is true.

    Hevy: no call.
    Errors: 401 `unauthorized`, 404 `no_program`, 404 `not_found`, 409 `proposal_pending` (a
    pending proposal of origin `workout` or `user` holds the track), 409 `workout_closed`
    (`can_count` is false for any other reason), 413 `content_too_large`, 422
    `invalid_request` (also for a `track` the workout cannot be counted for: one its routine
    does not hold), 429 `rate_limited`."""
    answer = propose_count(
        session,
        current.account_id,
        current.kind,
        read_id(workout_id),
        TrackSlug(asked.track),
        Outcome(asked.outcome),
        datetime.now(UTC),
    )
    match answer:
        case Proposal():
            return described_proposal(session, answer)
        case Refused(fields):
            refuse("body", fields)
        case Missing.PROGRAM:
            raise no_program()
        case NotCounted.CLOSED:
            raise closed()
        case Conflict(holder):
            raise pending(holder)
        case NotCounted.NOT_FOUND | Missing.TRACK:
            raise HTTPException(404)


@router.post("/api/v1/recalculations")
def recalculate(
    account: HevyAccountDep, accept: AcceptDep, asked: schemas.RecalculationRequest
) -> schemas.Recalculation:
    """Recalculate now: judge workouts without waiting for Hevy to announce them. With a
    workout it judges that one again, which Ninety never does by itself after a rejection or
    an undo. Without one it asks Hevy for the workouts it has not judged.

    Each workout is handled as if Hevy had just announced it: a workout that moves a track
    gets a proposal, and in automatic mode the server then accepts that proposal. Never the
    proposal of a workout that had one the user rejected, or whose change was undone: that
    one waits for the user, in automatic mode too.

    Hevy: reads workouts. In automatic mode the accepted proposals write routines.
    Errors: 401 `unauthorized`, 403 `assistant_not_allowed`, 403 `hevy_not_connected`, 404
    `no_program`, 404 `not_found`, 409 `workout_closed` (`can_recalculate` is false), 413
    `content_too_large`, 422 `invalid_request`, 429 `rate_limited`, 503 `hevy_unavailable`
    (also when Hevy refuses or answers in a form Ninety cannot read; a workout that was
    named is `failed` then instead)."""
    now = datetime.now(UTC)
    if asked.workout_id is None:
        judged = recalculate_new(account, now, accept)
    else:
        judged = recalculate_one(account, read_id(asked.workout_id), now, accept)
    if isinstance(judged, NotAnswered):
        refuse_reading(judged)
    return schemas.Recalculation(workouts=[described(one) for one in judged])


@router.post("/api/v1/dry-runs")
def dry_run(account: HevyAccountDep, asked: schemas.DryRunRequest) -> schemas.DryRun:
    """Judge a workout against the program as it stands and return what it would do, without
    storing or writing anything: no workout record, no proposal, no change. A workout that
    was already counted is judged like any other, so it is usually `stale`. For one whose
    change was undone it says what `recalculate` would do. Like a workout announced now, it
    can also be held as `paused` or `awaiting_decision`.

    Without a workout it takes the newest in Hevy, and passes over any it cannot read.

    Hevy: reads one workout.
    Errors: 401 `unauthorized`, 403 `hevy_not_connected`, 404 `no_program`, 404 `not_found`,
    404 `no_workout` (Hevy has none), 413 `content_too_large`, 422 `invalid_request`, 429
    `rate_limited`, 503 `hevy_unavailable` (also when Hevy refuses or answers in a form
    Ninety cannot read)."""
    newest = asked.workout_id is None
    workout_id = None if asked.workout_id is None else read_id(asked.workout_id)
    judged = judge_only(account, workout_id, newest, datetime.now(UTC))
    if isinstance(judged, NotAnswered):
        refuse_reading(judged)
    if judged.proposal is None:
        verdicts = [described_verdict(each) for each in judged.verdicts]
        effect = proposal_schemas.Effect(
            verdicts=verdicts, tracks=[], preferences=None, routines=[]
        )
    else:
        with account.sessions.begin() as session:
            replaced = in_hevy(session, account.account_id)
        effect = described_effect(judged.proposal, replaced)
    return schemas.DryRun(
        started_at=judged.started_at,
        held=None if judged.held is None else schemas.WorkoutHeld(judged.held),
        effect=effect,
    )


@router.post("/api/v1/demo/workouts", status_code=201)
def simulate_workout(
    caller: UserCaller,
    sessions: SessionFactoryDep,
    accept: AcceptDep,
    asked: schemas.SimulationRequest,
) -> schemas.Workout:
    """Demo mode: record a workout nobody trained, so that an account with no history can
    walk the whole path. Only a demo program takes one. The server makes the logged sets
    from the track's current plan and handles the workout as if Hevy had announced it, so
    the proposal, the acceptance, the change log and undo are the real ones. No workout is
    created in Hevy.

    Hevy: no call. In automatic mode the accepted proposal writes a routine.
    Errors: 401 `unauthorized`, 403 `assistant_not_allowed`, 404 `no_program`, 404
    `not_found` (no such track), 409 `not_demo`, 413 `content_too_large`, 422
    `invalid_request`, 429 `rate_limited`."""
    answer = simulating.simulate(
        sessions,
        caller.account_id,
        TrackSlug(asked.track),
        simulating.SimulatedResult(asked.result.value),
        datetime.now(UTC),
        accept,
    )
    match answer:
        case Missing.PROGRAM:
            raise no_program()
        case Missing.TRACK:
            raise HTTPException(404)
        case simulating.NotSimulated.NOT_DEMO:
            raise CodedError(409, "Only a demo program takes a simulated workout.", "not_demo")
        case workout:
            return described(workout)
