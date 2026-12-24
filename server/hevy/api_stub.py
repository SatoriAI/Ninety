"""One Hevy user's data, held in memory for tests and for a local run without Hevy."""

from dataclasses import dataclass, field

from pydantic import SecretStr

from server.hevy.api import (
    WORKOUTS_PER_PAGE,
    ExerciseTemplate,
    Routine,
    RoutineFolder,
    Workout,
)


@dataclass
class HevyApiStub:
    templates: list[ExerciseTemplate] = field(default_factory=list)
    folders: list[RoutineFolder] = field(default_factory=list)
    stored_routines: list[Routine] = field(default_factory=list)
    workouts: list[Workout] = field(default_factory=list)

    def exercise_templates(self, access: SecretStr) -> list[ExerciseTemplate]:
        return list(self.templates)

    def routine_folders(self, access: SecretStr) -> list[RoutineFolder]:
        return list(self.folders)

    def routine_folder(self, access: SecretStr, folder_id: str) -> RoutineFolder | None:
        return next((found for found in self.folders if found.id == folder_id), None)

    def routines(self, access: SecretStr) -> list[Routine]:
        return list(self.stored_routines)

    def workout(self, access: SecretStr, workout_id: str) -> Workout | None:
        return next((found for found in self.workouts if found.id == workout_id), None)

    def newest_workouts(self, access: SecretStr) -> list[Workout]:
        newest_first = sorted(self.workouts, key=lambda one: one.start_time, reverse=True)
        return newest_first[:WORKOUTS_PER_PAGE]
