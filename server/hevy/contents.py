"""What Ninety puts into a routine, before it takes the shape Hevy wants."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from ninety_engine.weights import Unit, Weight


@dataclass(frozen=True)
class RepRangeContent:
    start: Decimal | None
    end: Decimal | None


@dataclass(frozen=True)
class SetContent:
    """Everything Hevy lets a set say. `None` says nothing. Most of it only the user writes, and
    Ninety puts it back. Whole numbers where Hevy documents that it takes no other."""

    type: str
    weight_kg: Decimal | None = None
    reps: int | None = None
    rep_range: RepRangeContent | None = None
    distance_meters: int | None = None
    duration_seconds: int | None = None
    custom_metric: Decimal | None = None

    @classmethod
    def planned(cls, kind: Literal["warmup", "normal"], weight: Weight, reps: int) -> "SetContent":
        if weight.unit is not Unit.KG:
            raise ValueError("Hevy takes kilograms")
        return cls(kind, Decimal(weight.digits), reps)


@dataclass(frozen=True)
class ExerciseContent:
    template_id: str
    notes: tuple[str, ...]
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
