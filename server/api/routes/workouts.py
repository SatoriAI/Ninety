from datetime import UTC, datetime
from typing import Annotated, NoReturn

from fastapi import APIRouter, Depends, HTTPException, Query

from server.api.deps import (
    AccountRowsDep,
    CurrentCaller,
    CurrentSession,
    HevyDep,
    SealerDep,
    SessionDep,
    SessionFactoryDep,
    SettingsDep,
)
from server.api.errors import CodedError
from server.api.hevy_reads import hevy_reads_for
from server.api.routes.program import no_program
from server.api.routes.programs import BoundedRoute, refuse
from server.api.routes.proposals import described_effect, read_id
from server.api.routes.settings import forbid_storing
from server.api.schemas import proposals as proposal_schemas
from server.api.schemas import workouts as schemas
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.proposals.proposing import mark_stale
from server.domain.workouts.asking import NotAnswered
from server.domain.workouts.dry_running import dry_run as judge_only
from server.domain.workouts.models import Workout
from server.domain.workouts.viewing import WorkoutView, newest_workouts, view
from server.hevy.api import HevyApi

router = APIRouter(
    tags=["workouts"], route_class=BoundedRoute, dependencies=[Depends(forbid_storing)]
)


async def read_hevy_api(settings: SettingsDep) -> HevyApi:
    return hevy_reads_for(settings)


async def read_hevy_account(
    caller: CurrentCaller,
    sessions: SessionFactoryDep,
    oauth: HevyDep,
    sealer: SealerDep,
    reads: Annotated[HevyApi, Depends(read_hevy_api)],
) -> HevyAccount:
    """The account that is asking, never one that a request names."""
    return HevyAccount(caller.account_id, sessions, oauth, sealer, reads)


HevyAccountDep = Annotated[HevyAccount, Depends(read_hevy_account)]


def described(workout: WorkoutView) -> schemas.Workout:
    return schemas.Workout(
        id=str(workout.id),
        source=schemas.WorkoutSource(workout.source),
        started_at=workout.started_at,
        status=schemas.WorkoutStatus(workout.status),
        held=None if workout.held is None else schemas.WorkoutHeld(workout.held),
        verdicts=[proposal_schemas.Verdict.model_validate(each) for each in workout.verdicts],
        proposal_id=None if workout.proposal_id is None else str(workout.proposal_id),
        can_count=workout.can_count,
        can_recalculate=workout.can_recalculate,
    )


def refuse_reading(reason: NotAnswered) -> NoReturn:
    match reason:
        case NotAnswered.NO_PROGRAM:
            raise no_program()
        case NotAnswered.NOT_FOUND:
            raise HTTPException(404)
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
    """List what Ninety decided about each workout it was told of, newest first.

    Hevy: no call.
    Errors: 401 `unauthorized`, 422 `invalid_request`."""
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
    Errors: 401 `unauthorized`, 404 `not_found`."""
    mark_stale(session, current.account_id, datetime.now(UTC))
    workout = rows.one(Workout, Workout.id == read_id(workout_id))
    [answer] = view(session, current.account_id, [workout])
    return described(answer)


@router.post("/api/v1/dry-runs")
def dry_run(account: HevyAccountDep, asked: schemas.DryRunRequest) -> schemas.DryRun:
    """Judge a workout against the program as it stands and return what it would do, without
    storing or writing anything: no workout record, no proposal, no change. A workout that
    was already counted is judged like any other, so it is usually `stale`.

    Hevy: reads one workout.
    Errors: 401 `unauthorized`, 403 `hevy_not_connected`, 404 `no_program`, 404 `not_found`,
    404 `no_workout` (Hevy has none), 422 `invalid_request`, 503 `hevy_unavailable`."""
    newest = asked.workout_id is None
    workout_id = None if asked.workout_id is None else read_id(asked.workout_id)
    judged = judge_only(account, workout_id, newest, datetime.now(UTC))
    if isinstance(judged, NotAnswered):
        refuse_reading(judged)
    if judged.proposal is None:
        verdicts = [proposal_schemas.Verdict.model_validate(each) for each in judged.verdicts]
        effect = proposal_schemas.Effect(
            verdicts=verdicts, tracks=[], preferences=None, routines=[]
        )
    else:
        effect = described_effect(judged.proposal)
    return schemas.DryRun(
        started_at=judged.started_at,
        held=None if judged.held is None else schemas.WorkoutHeld(judged.held),
        effect=effect,
    )
