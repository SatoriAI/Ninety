"""What the user chooses: equipment, rounding and the options a program offers."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from ninety_engine.weights import Unit, Weight


class Rounding(Enum):
    """How `round_load` picks a loadable weight (D13)."""

    NEAREST_TIES_DOWN = "nearest_ties_down"
    NEAREST_TIES_UP = "nearest_ties_up"
    DOWN = "down"


@dataclass(frozen=True)
class Plate:
    """A denomination. `pairs=None` is as many as needed (D12 option a)."""

    weight: Weight
    pairs: int | None = None


@dataclass(frozen=True)
class UserPrefs:
    """Shared by every track. The unit is the bar's; `tm_ratio` and `supplemental` are one of
    the program's `training_max.ratios` and `supplementals`."""

    bar: Weight
    plates: tuple[Plate, ...]
    tm_ratio: int
    supplemental: str
    warmup: bool
    rounding: Rounding = Rounding.NEAREST_TIES_DOWN

    @property
    def unit(self) -> Unit:
        return self.bar.unit
