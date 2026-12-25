"""The local stand-in for Hevy, which a browser test can make refuse, fall silent or change."""

from dataclasses import dataclass, field
from time import sleep
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, SecretStr

from server.api.deps import CurrentSession
from server.domain.accounts.hevy_access import NotConnected
from server.hevy.api import Routine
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


@dataclass
class MovableReads(HevyApiStub):
    moods: Moods = field(default_factory=Moods)

    def routines(self, access: SecretStr) -> list[Routine]:
        if self.moods.reads != "fine":
            raise FAILURES[self.moods.reads]
        return super().routines(access)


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

    return router
