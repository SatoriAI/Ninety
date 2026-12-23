"""Weights: exact decimals that always know their unit."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

# Plain digits with an optional fraction: no sign, exponent, underscore, NaN or infinity.
_PLAIN_DECIMAL = re.compile(r"[0-9]+(\.[0-9]+)?", re.ASCII)


class Unit(Enum):
    KG = "kg"
    LB = "lb"


@dataclass(frozen=True, init=False)
class Weight:
    """An amount, zero or more, in one unit: `Weight("82.5", Unit.KG)`.

    It is built from a string of plain digits or a non-negative integer and from nothing else.
    A `Decimal` is refused too, because `Decimal(0.1)` carries a float's error and cannot be
    told from an exact value afterwards. JSON is therefore read as strings, never as numbers."""

    amount: Decimal
    unit: Unit

    def __init__(self, amount: str | int, unit: Unit) -> None:
        if not isinstance(unit, Unit):
            raise TypeError(f"A weight needs a Unit, not {unit!r}")
        if type(amount) is int and amount >= 0:
            exact = Decimal(amount)
        elif type(amount) is str and _PLAIN_DECIMAL.fullmatch(amount):
            exact = Decimal(amount)
        elif isinstance(amount, (str, int)) and not isinstance(amount, bool):
            raise ValueError(f"A weight is plain digits, zero or more, not {amount!r}")
        else:
            raise TypeError(f"A weight is built from a string or an integer, not {amount!r}")
        object.__setattr__(self, "amount", exact)
        object.__setattr__(self, "unit", unit)


@dataclass(frozen=True)
class Explained:
    """A weight and the line that derives it (rules section 9), built in one step."""

    weight: Weight
    explanation: str

    def __post_init__(self) -> None:
        if not isinstance(self.weight, Weight) or not isinstance(self.explanation, str):
            raise TypeError("An explained weight is a Weight with its line of text")
        if not self.explanation.strip():
            raise ValueError("A weight in a plan or a state needs its explanation")
