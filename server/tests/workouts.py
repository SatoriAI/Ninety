"""A connected account with a program and its routines, and workouts as Hevy sends them."""

import json
from collections.abc import Mapping
from datetime import datetime, timedelta
from functools import partial
from typing import Any

from ninety_engine.codec import from_json
from ninety_engine.core import plan
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.plans import RoutinePlan, SetRole
from ninety_engine.prefs import UserPrefs, default_prefs
from ninety_engine.state import ProgramState
from ninety_engine.weights import Unit, Weight
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from server.domain.changes.automatic import ninety_accepts
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.hevy_routines.gate import WriteGate
from server.domain.hevy_routines.models import HevyExercise, HevyRoutine
from server.domain.hevy_routines.opening import HevyDoor
from server.domain.programs.models import Program
from server.domain.programs.previewing import Entered
from server.domain.proposals.calculating import NewProgram
from server.domain.proposals.models import Proposal
from server.domain.proposals.proposing import propose
from server.domain.webhooks.models import WebhookRecording
from server.domain.workouts.draining import drain
from server.domain.workouts.models import Workout
from server.hevy import api
from server.hevy.api_stub import HevyApiStub
from server.hevy.writing_stub import HevyWritesStub
from server.tests.accounts import NOW, adopt
from server.tests.test_hevy_access import SEALER, ScriptedHevy, attach

LIFTS = [track.slug for track in FIVE_THREE_ONE.tracks]
KG = default_prefs(FIVE_THREE_ONE, Unit.KG)
MAXES = {"overhead_press": 60, "deadlift": 160, "bench_press": 95, "squat": 125}


def day(number: int) -> datetime:
    """Counted from the one the program was opened on."""
    return NOW + timedelta(days=number)


def connect(
    sessions: sessionmaker[Session], hevy: api.HevyApi | None = None, user: str = "user-1"
) -> HevyAccount:
    """An account with tokens, and with the routines and exercises Ninety knows for it."""
    with sessions.begin() as session:
        account_id = attach(session, "old", day(400), user)
        for lift in LIFTS:
            names = {"account_id": account_id, "session": lift, "code": "22222222"}
            session.add(HevyRoutine(hevy_id=f"{user}-{lift}", named_at=NOW, **names))
            session.add(HevyExercise(account_id=account_id, lift=lift, template_id=f"T-{lift}"))
    return HevyAccount(account_id, sessions, ScriptedHevy(), SEALER, hevy or HevyApiStub())


def start_program(
    account: HevyAccount, prefs: UserPrefs = KG, maxes: Mapping[str, int] = MAXES
) -> None:
    entered: dict[str, Entered] = {lift: Weight(tm, prefs.unit) for lift, tm in maxes.items()}
    with account.sessions.begin() as session:
        asked = NewProgram("531", prefs, entered)
        proposal = propose(session, account.account_id, "user", asked, NOW)
        assert isinstance(proposal, Proposal)
        assert adopt(session, proposal)


def hevy_set(written: str) -> dict[str, Any]:
    """`80x8 (failure)`, as `docs/RULES-531.md` writes it."""
    figures, _, kind = written.partition(" ")
    weight, reps = figures.split("x")
    return {"type": kind.strip("()") or "normal", "weight_kg": weight, "reps": int(reps)}


def hevy_workout(
    workout_id: str,
    started_at: datetime,
    sets: str,
    lift: str = "bench_press",
    routine: str | None = "user-1-bench_press",
) -> api.Workout:
    """Read by the client's own parser from the JSON of an answer, weights written as numbers."""
    logged = [hevy_set(one) for one in filter(None, sets.split(", "))]
    answer = json.dumps(
        {
            "id": workout_id,
            "title": "Bench press",
            "routine_id": routine,
            "start_time": started_at.isoformat(),
            "exercises": [
                {"index": 0, "title": "Curl", "exercise_template_id": "T-curl", "sets": logged},
                {"index": 1, "title": lift, "exercise_template_id": f"T-{lift}", "sets": logged},
            ],
        }
    )
    for one in logged:
        answer = answer.replace(
            f'"weight_kg": "{one["weight_kg"]}"', f'"weight_kg": {one["weight_kg"]}'
        )
    return api.exactly(api.Workout)(answer.encode())


def announce(sessions: sessionmaker[Session], workout_id: str, user: str = "user-1") -> None:
    with sessions.begin() as session:
        session.add(
            WebhookRecording(body=b"", headers=[], hevy_workout_id=workout_id, hevy_user_id=user)
        )


def door_of(account: HevyAccount) -> HevyDoor:
    """Whoever asks gets the Hevy of this account, which can hold the workouts of all."""
    assert isinstance(account.reads, HevyApiStub)
    writes = HevyWritesStub(account.reads)
    return HevyDoor(
        account.oauth,
        account.sealer,
        reads=lambda _: account.reads,
        gate_for=lambda of: WriteGate(of, writes),
    )


def drain_for(account: HevyAccount, now: datetime) -> None:
    door = door_of(account)
    accept_for = partial(ninety_accepts, door.gate, lambda: now)
    drain(account.sessions, door.account, accept_for, now)


def deliver(account: HevyAccount, workout: api.Workout, now: datetime | None = None) -> Workout:
    """Hevy has the workout, announces it, and the worker comes round an hour after its start."""
    assert isinstance(account.reads, HevyApiStub)
    account.reads.workouts.append(workout)
    announce(account.sessions, workout.id)
    drain_for(account, now or workout.start_time + timedelta(hours=1))
    return record(account, workout.id)


def record(account: HevyAccount, workout_id: str) -> Workout:
    with account.sessions() as session:
        return session.scalars(
            select(Workout).where(
                Workout.account_id == account.account_id, Workout.hevy_id == workout_id
            )
        ).one()


def proposals_of(account: HevyAccount, workout: Workout) -> list[Proposal]:
    with account.sessions() as session:
        found = select(Proposal).where(Proposal.workout_id == workout.id).order_by(Proposal.id)
        return list(session.scalars(found))


def accept(account: HevyAccount, proposal: Proposal, now: datetime) -> bool:
    with account.sessions.begin() as session:
        return adopt(session, session.get_one(Proposal, proposal.id), now)


def program_state(account: HevyAccount) -> ProgramState:
    with account.sessions() as session:
        return from_json(ProgramState, session.get_one(Program, account.account_id).state)


def main_sets(planned: RoutinePlan) -> list[tuple[str, int]]:
    sets = planned.exercises[0].sets
    return [(one.load.weight.digits, one.reps) for one in sets if one.role is SetRole.MAIN]


def sets_as_planned(account: HevyAccount, lift: str) -> list[str]:
    planned = plan(FIVE_THREE_ONE, program_state(account), KG)
    [routine] = [one for one in planned if one.session == lift]
    return [f"{weight}x{reps}" for weight, reps in main_sets(routine)]
