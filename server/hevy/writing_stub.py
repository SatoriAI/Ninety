"""Hevy's side of a write, played on the data of the read stub."""

import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime

from pydantic import SecretStr

from server.hevy.api import (
    PinnedNote,
    RepRange,
    Routine,
    RoutineExercise,
    RoutineFolder,
    RoutineSet,
)
from server.hevy.api_stub import HevyApiStub
from server.hevy.contents import RoutineContent
from server.hevy.errors import HevyError, HevyGone, HevyRoutineLimit


def now() -> datetime:
    return datetime.now(UTC)


@dataclass
class HevyWritesStub:
    account: HevyApiStub
    # A free account holds 4.
    most_routines: int = 4
    folder_ids: list[int] = field(default_factory=lambda: list(range(9000, 9100)))

    def create_folder(self, access: SecretStr, title: str) -> str:
        folder_id = self.folder_ids.pop(0)
        folder = RoutineFolder(
            id=folder_id, index=0, title=title, created_at=now(), updated_at=now()
        )
        self.account.folders.insert(0, folder)
        return folder.id

    def create_routine(self, access: SecretStr, content: RoutineContent) -> str:
        if len(self.account.stored_routines) >= self.most_routines:
            raise HevyRoutineLimit("The stub is full")
        self._require_folder(content)
        routine = as_stored(f"routine-{secrets.token_hex(4)}", now(), content)
        self.account.stored_routines.append(routine)
        return routine.id

    def update_routine(self, access: SecretStr, routine_id: str, content: RoutineContent) -> None:
        routines = self.account.stored_routines
        for index, stored in enumerate(routines):
            if stored.id == routine_id:
                self._require_folder(content)
                routines[index] = as_stored(routine_id, stored.created_at, content)
                return
        raise HevyGone("The stub has no such routine")

    def _require_folder(self, content: RoutineContent) -> None:
        if all(folder.id != content.folder_id for folder in self.account.folders):
            raise HevyError("The stub has no such folder")


def as_stored(routine_id: str, created_at: datetime, content: RoutineContent) -> Routine:
    return Routine(
        id=routine_id,
        title=content.title,
        folder_id=int(content.folder_id),  # As Hevy writes it.
        created_at=created_at,
        updated_at=now(),
        exercises=tuple(
            RoutineExercise(
                index=index,
                title=exercise.template_id,
                exercise_template_id=exercise.template_id,
                pinned_notes=tuple(PinnedNote(content=note) for note in exercise.notes),
                sets=tuple(
                    RoutineSet(
                        index=place,
                        type=one.type,
                        weight_kg=one.weight_kg,
                        reps=one.reps,
                        rep_range=one.rep_range
                        and RepRange(start=one.rep_range.start, end=one.rep_range.end),
                        distance_meters=one.distance_meters,
                        duration_seconds=one.duration_seconds,
                        custom_metric=one.custom_metric,
                    )
                    for place, one in enumerate(exercise.sets)
                ),
            )
            for index, exercise in enumerate(content.exercises)
        ),
    )
