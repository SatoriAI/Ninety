"""The local stand-in for Hevy, which a browser test can make refuse, fall silent or change."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from time import sleep
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, SecretStr

from server.api.deps import CurrentSession
from server.domain.accounts.hevy_access import NotConnected
from server.hevy.api import Routine, Workout
from server.hevy.api_stub import HevyApiStub
from server.hevy.contents import RoutineContent
from server.hevy.errors import HevyError, HevyUnavailable
from server.hevy.local_stub import LocalHevy, own_exercises
from server.hevy.writing_stub import HevyWritesStub

type Mood = Literal["fine", "silent", "refuses", "signed_out"]

FAILURES: dict[Mood, Exception] = {
    "silent": HevyUnavailable("The test keeps Hevy silent"),
    "refuses": HevyError("The test makes Hevy refuse"),
    "signed_out": NotConnected("The test ended the access"),
}


class Moods(BaseModel):
    """`reads` and `writes` are what Hevy does with each; `spares` routines are written first."""

    reads: Mood = "fine"
    writes: Mood = "fine"
    spares: int = 0
    most_routines: int = 4
    # How long Hevy takes over each write.
    seconds: float = 0
    # The user renames the first routine in Hevy.
    renames: bool = False


class Trained(BaseModel):
    """A workout the user finishes now, from the routine whose title begins with `lift`."""

    lift: str
    logged: Literal["as_planned", "missed_reps", "one_set", "too_light"] = "as_planned"
    # Started from no routine.
    freely: bool = False
    # Started long before the user had a program.
    before_program: bool = False


def log_workout(routine: Routine, trained: Trained, number: int) -> Workout:
    # Decimals, because no answer of Hevy is read into a float.
    weight = Decimal("0.5") if trained.logged == "too_light" else Decimal(1)
    exercises = [
        {
            "index": exercise.index,
            "exercise_template_id": exercise.exercise_template_id,
            "sets": [
                {
                    "index": one.index,
                    "type": one.type,
                    "weight_kg": (one.weight_kg or 0) * weight,
                    "reps": 1 if trained.logged == "missed_reps" else one.reps,
                }
                for one in exercise.sets
            ],
        }
        for exercise in routine.exercises
    ]
    if trained.logged == "one_set":
        for exercise in exercises:
            normal = [one for one in exercise["sets"] if one["type"] == "normal"]
            exercise["sets"] = normal[:1]
    started = datetime(2020, 1, 1, tzinfo=UTC) if trained.before_program else datetime.now(UTC)
    return Workout.model_validate(
        {
            "id": f"workout-{number}",
            "routine_id": None if trained.freely else routine.id,
            "start_time": started.isoformat(),
            "exercises": exercises,
        }
    )


@dataclass
class MovableReads(HevyApiStub):
    moods: Moods = field(default_factory=Moods)

    def routines(self, access: SecretStr) -> list[Routine]:
        if self.moods.reads != "fine":
            raise FAILURES[self.moods.reads]
        return super().routines(access)

    def newest_workouts(self, access: SecretStr) -> list[Workout]:
        if self.moods.reads != "fine":
            raise FAILURES[self.moods.reads]
        return super().newest_workouts(access)

    def workout(self, access: SecretStr, workout_id: str) -> Workout | None:
        if self.moods.reads != "fine":
            raise FAILURES[self.moods.reads]
        return super().workout(access, workout_id)


@dataclass
class MovableWrites(HevyWritesStub):
    def create_routine(self, access: SecretStr, content: RoutineContent) -> str:
        # Not when silent: the server waits before it creates again what may have been created.
        moods = self.moods
        fails = moods.writes not in ("fine", "silent")
        if fails and len(self.account.stored_routines) >= moods.spares:
            raise FAILURES[moods.writes]
        return super().create_routine(access, content)

    def update_routine(self, access: SecretStr, routine_id: str, content: RoutineContent) -> None:
        moods = self.moods
        sleep(moods.seconds)
        places = [routine.id for routine in self.account.stored_routines]
        if moods.writes != "fine" and places.index(routine_id) >= moods.spares:
            raise FAILURES[moods.writes]
        super().update_routine(access, routine_id, content)

    @property
    def moods(self) -> Moods:
        assert isinstance(self.account, MovableReads)
        return self.account.moods

    def move(self, moods: Moods) -> None:
        assert isinstance(self.account, MovableReads)
        self.account.moods, self.most_routines = moods, moods.most_routines
        if moods.renames:
            first, *others = self.account.stored_routines
            self.account.stored_routines[:] = [
                first.model_copy(update={"title": "Renamed by hand"}),
                *others,
            ]


class MovableHevy(LocalHevy):
    def side_of(self, account_id: int) -> MovableWrites:
        side = self._sides.setdefault(account_id, MovableWrites(MovableReads(own_exercises())))
        assert isinstance(side, MovableWrites)
        return side


def controls(hevy: MovableHevy) -> APIRouter:
    router = APIRouter(include_in_schema=False)

    @router.post("/stub/hevy/moods", status_code=204)
    def move_hevy(current: CurrentSession, moods: Moods) -> None:
        """For the account that asks, and for no other."""
        hevy.side_of(current.account_id).move(moods)

    @router.get("/stub/hevy/routines")
    def read_routines(current: CurrentSession) -> dict[str, list[str]]:
        routines = hevy.side_of(current.account_id).account.stored_routines
        return {
            routine.title: [
                f"{one.weight_kg} kg x {one.reps}"
                for exercise in routine.exercises
                for one in exercise.sets
            ]
            for routine in routines
        }

    @router.post("/stub/hevy/workouts", status_code=204)
    def train(current: CurrentSession, trained: Trained) -> None:
        account = hevy.side_of(current.account_id).account
        [routine] = [
            one for one in account.stored_routines if one.title.startswith(trained.lift)
        ]
        account.workouts.append(log_workout(routine, trained, len(account.workouts) + 1))

    return router
