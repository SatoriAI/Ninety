"""What Ninety puts into a routine, before it takes the shape Hevy wants."""

from dataclasses import dataclass
from typing import Literal

from ninety_engine.weights import Unit, Weight


@dataclass(frozen=True)
class SetContent:
    type: Literal["warmup", "normal"]
    weight: Weight
    reps: int

    def __post_init__(self) -> None:
        if self.weight.unit is not Unit.KG:
            raise ValueError("Hevy takes kilograms")


@dataclass(frozen=True)
class ExerciseContent:
    template_id: str
    note: str
    sets: tuple[SetContent, ...]


@dataclass(frozen=True)
class RoutineContent:
    title: str
    # Digits, because it is written into the body as the number it is for Hevy.
    folder_id: str
    exercises: tuple[ExerciseContent, ...]

    def __post_init__(self) -> None:
        if not (self.folder_id.isascii() and self.folder_id.isdigit()):
            raise ValueError("The ID of a folder is digits")
