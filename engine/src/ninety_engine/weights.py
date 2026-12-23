"""Weights: exact decimals that always know their unit."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum


class Unit(Enum):
    KG = "kg"
    LB = "lb"


@dataclass(frozen=True)
class Weight:
    """A finite amount, zero or more, in one unit. Build it with `Weight.of`."""

    amount: Decimal
    unit: Unit

    def __post_init__(self) -> None:
        if not isinstance(self.amount, Decimal) or not isinstance(self.unit, Unit):
            raise TypeError("A weight is a Decimal amount with a Unit")
        if not self.amount.is_finite() or self.amount < 0:
            raise ValueError(f"A weight is a finite number, zero or more, not {self.amount}")

    @classmethod
    def of(cls, amount: str | int, unit: Unit) -> Weight:
        # Decimal(0.1) succeeds and carries the binary error with it, so a float is refused here.
        if isinstance(amount, bool) or not isinstance(amount, (str, int)):
            raise TypeError(f"A weight is built from a string or an integer, not {amount!r}")
        return cls(Decimal(amount), unit)


@dataclass(frozen=True)
class Explained:
    """A weight and the line that derives it (rules section 9), built in one step."""

    weight: Weight
    explanation: str

    def __post_init__(self) -> None:
        if not self.explanation.strip():
            raise ValueError("A weight in a plan or a state needs its explanation")
