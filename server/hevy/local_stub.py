"""Hevy for a local run without Hevy: each account has routines of its own, in memory."""

from server.hevy.api import ExerciseTemplate
from server.hevy.api_stub import HevyApiStub
from server.hevy.lifts import TITLES
from server.hevy.writing_stub import HevyWritesStub


class LocalHevy:
    def __init__(self) -> None:
        self._sides: dict[int, HevyWritesStub] = {}

    def side_of(self, account_id: int) -> HevyWritesStub:
        # One step, so that two requests at once get the same one.
        return self._sides.setdefault(account_id, HevyWritesStub(HevyApiStub(own_exercises())))


def own_exercises() -> list[ExerciseTemplate]:
    return [
        ExerciseTemplate(id=f"stub-{lift}", title=title, type="weight_reps", is_custom=False)
        for lift, title in TITLES.items()
    ]
