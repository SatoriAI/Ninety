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
    folder_id: int
    exercises: tuple[ExerciseContent, ...]
