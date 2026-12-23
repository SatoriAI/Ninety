"""What the user chooses: equipment, rounding and the options a program offers."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from ninety_engine.program import ProgramDefinition, WarmupRule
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


# The bar and the plates a commercial gym has (section 7.1).
_GYMS = {
    Unit.KG: ("20", ("25", "20", "15", "10", "5", "2.5", "1.25")),
    Unit.LB: ("45", ("45", "35", "25", "10", "5", "2.5")),
}


def default_prefs(program: ProgramDefinition, unit: Unit) -> UserPrefs:
    """What a new user of `program` starts from: a gym's bar and plates in `unit`, as many
    as needed, and the program's first ratio, first supplemental variant and warm-up rule."""
    bar, plates = _GYMS[unit]
    return UserPrefs(
        bar=Weight(bar, unit),
        plates=tuple(Plate(Weight(plate, unit)) for plate in plates),
        tm_ratio=program.training_max.ratios[0],
        supplemental=program.supplementals[0],
        warmup=program.warmup is not WarmupRule.DEFAULT_OFF,
    )
