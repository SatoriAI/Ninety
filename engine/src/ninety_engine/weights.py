"""Weights: exact decimals that always know their unit."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Context, Decimal, DecimalException, Inexact, InvalidOperation
from enum import Enum

# Plain digits with an optional fraction: no sign, exponent, underscore, NaN or infinity.
_PLAIN_DECIMAL = re.compile(r"[0-9]+(\.[0-9]+)?", re.ASCII)

KG_PER_LB = Decimal("0.45359237")

# Every operation runs here, never in the caller's context, and one that would have to round
# is an error instead. No real weight comes near the precision. An overflow is always inexact
# too, and a grid of zero is refused before it divides, so neither needs a trap of its own.
_EXACT = Context(prec=200, traps=[Inexact, InvalidOperation])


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
        if isinstance(amount, Decimal):
            raise TypeError(
                f"A weight is built from a string or an integer, not {amount!r}; "
                "`dataclasses.replace` works only with a new amount"
            )
        object.__setattr__(self, "amount", _plain_number(amount, "A weight"))
        object.__setattr__(self, "unit", unit)

    @classmethod
    def _of(cls, amount: Decimal, unit: Unit) -> Weight:
        """The one way from a computed amount to a weight."""
        if type(amount) is not Decimal:
            raise TypeError(f"A computed weight is a Decimal, not {amount!r}")
        if not amount.is_finite() or amount.is_signed():
            raise ValueError(f"A weight is finite and zero or more, not {amount}")
        weight = object.__new__(cls)
        object.__setattr__(weight, "amount", amount)
        object.__setattr__(weight, "unit", unit)
        return weight

    def __add__(self, other: Weight) -> Weight:
        return Weight._of(_exactly(_EXACT.add, self.amount, self._amount_of(other)), self.unit)

    def __sub__(self, other: Weight) -> Weight:
        """Raises `ValueError` when `other` is heavier: a weight is never negative."""
        return Weight._of(_exactly(_EXACT.subtract, self.amount, self._amount_of(other)), self.unit)

    # Python answers `>` and `>=` with these two, the operands swapped.
    def __lt__(self, other: Weight) -> bool:
        return self.amount < self._amount_of(other)

    def __le__(self, other: Weight) -> bool:
        return self.amount <= self._amount_of(other)

    def times(self, factor: str | int) -> Weight:
        """The exact product, in the same unit; `factor` is written like an amount."""
        number = _plain_number(factor, "A factor")
        return Weight._of(_exactly(_EXACT.multiply, self.amount, number), self.unit)

    def percent(self, percent: int) -> Weight:
        """`weight x percent / 100`, exact and in the same unit (section 1)."""
        if type(percent) is not int:
            raise TypeError(f"A percentage is an integer, not {percent!r}")
        return self.times(percent).times("0.01")

    def in_kg(self) -> Weight:
        """The exact weight in kilograms (section 7.4, before it is quantized)."""
        if self.unit is Unit.KG:
            return self
        return Weight._of(_exactly(_EXACT.multiply, self.amount, KG_PER_LB), Unit.KG)

    def floored(self, grid: Weight) -> Weight:
        """The largest multiple of `grid` that is not above this weight."""
        self._amount_of(grid)
        return self.converted(grid)

    def converted(self, grid: Weight) -> Weight:
        """The largest multiple of `grid` that is not above this weight, in the unit of `grid`.

        Pounds have no exact decimal for a weight in kilograms, so a conversion always names
        its grid. It counts whole grids in kilograms and never holds a quotient (section 3.2)."""
        if not grid.amount:
            raise ValueError("A grid is more than zero")
        count = _exactly(_EXACT.divide_int, self.in_kg().amount, grid.in_kg().amount)
        return grid.times(int(count))

    @property
    def digits(self) -> str:
        """The amount for a line of text: no exponent and no trailing zeros (section 9.1)."""
        text = f"{self.amount:f}"
        return text.rstrip("0").rstrip(".") if "." in text else text

    @property
    def decimal_places(self) -> int:
        """How many the value needs: trailing zeros do not count."""
        return len(self.digits.partition(".")[2])

    def __str__(self) -> str:
        return f"{self.digits} {self.unit.value}"

    def _amount_of(self, other: Weight) -> Decimal:
        if not isinstance(other, Weight):
            raise TypeError(f"A weight is combined with another weight, not {other!r}")
        if other.unit is not self.unit:
            raise ValueError(f"Units do not mix: {self} and {other}")
        return other.amount


def _exactly(
    operation: Callable[[Decimal, Decimal], Decimal], one: Decimal, other: Decimal
) -> Decimal:
    try:
        return operation(one, other)
    except DecimalException as error:
        raise ValueError("A weight has too many digits to be calculated exactly") from error


def _plain_number(value: str | int, name: str) -> Decimal:
    if type(value) is int and value >= 0:
        return Decimal(value)
    if type(value) is str and _PLAIN_DECIMAL.fullmatch(value):
        return Decimal(value)
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        raise ValueError(f"{name} is plain digits, zero or more, not {value!r}")
    raise TypeError(f"{name} is built from a string or an integer, not {value!r}")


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
