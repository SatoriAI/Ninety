"""Picking a weight from a grid or from what a bar can hold (rules sections 3.2 and 7)."""

from collections.abc import Collection
from heapq import heappop, heappush

from ninety_engine.prefs import Rounding, UserPrefs
from ninety_engine.weights import Explained, Unit, Weight

# How finely a logged weight is quoted (section 7.5).
QUOTE_GRID = {Unit.KG: Weight("0.01", Unit.KG), Unit.LB: Weight("0.5", Unit.LB)}


def round_load(weight: Weight, prefs: UserPrefs) -> Weight:
    """The loadable weight `prefs.rounding` picks for `weight`; the bar when it is below the
    bar (sections 7.1 and 7.2). Every plate is available as often as needed (D12), so a plate
    with a number of pairs is refused rather than used without its limit."""
    if any(plate.pairs is not None for plate in prefs.plates):
        raise ValueError("Rounding with a limited number of plates is not supported")
    if weight < prefs.bar:
        return prefs.bar
    room = weight - prefs.bar
    lower, upper = _loads_around(room, [plate.weight.times(2) for plate in prefs.plates])
    if prefs.rounding is Rounding.DOWN:
        return prefs.bar + lower
    ties_up = prefs.rounding is Rounding.NEAREST_TIES_UP
    return prefs.bar + nearer(room, lower, upper, ties_up=ties_up)


def _loads_around(room: Weight, pairs: Collection[Weight]) -> tuple[Weight, Weight]:
    """The heaviest load of pairs that is not above `room` and the lightest above it.

    Adding the lightest pair to a load gives another load, so all loads are known from the
    lightest one for each remainder of a division by that pair. When every plate is a multiple
    of the smallest there is one remainder, 0, and the loads are `k x step`."""
    step = min(pairs)
    lightest: dict[Weight, Weight] = {}
    # Loads leave the heap in ascending order, so the first with a remainder is its lightest.
    waiting = [step.times(0)]
    while waiting:
        load = heappop(waiting)
        remainder = load - load.floored(step)
        if remainder not in lightest:
            lightest[remainder] = load
            for pair in pairs:
                heappush(waiting, load + pair)
    below = [load + (room - load).floored(step) for load in lightest.values() if load <= room]
    above = [load + step for load in below] + [load for load in lightest.values() if room < load]
    return max(below), min(above)


def nearer(target: Weight, lower: Weight, upper: Weight, *, ties_up: bool) -> Weight:
    """Whichever of two weights around `target` is closer to it. The distances are taken in
    kilograms, because the two may be in another unit than `target`."""
    down = target.in_kg() - lower.in_kg()
    up = upper.in_kg() - target.in_kg()
    return upper if up < down or (ties_up and up == down) else lower


def quoted(logged: Weight, unit: Unit) -> Weight:
    """A logged weight as a text shows it to a user of `unit`: the closest multiple of 0.5 lb
    or 0.01 kg, the lower one on a tie (section 7.5)."""
    grid = QUOTE_GRID[unit]
    lower = logged.converted(grid)
    return nearer(logged, lower, lower + grid, ties_up=False)


def converted_training_max(tm: Weight, grid: Weight) -> Explained:
    """A training max in the unit of `grid`, floored to it, with the unit-change line
    (sections 3.2 and 9.2). The line cuts the converted value to 2 decimals."""
    result = tm.converted(grid)
    if not result.amount:
        raise ValueError(f"A training max of {tm} is too light to convert")
    cut = tm.converted(Weight("0.01", grid.unit))
    step = "" if cut == result else f"{cut.digits} -> "
    return Explained(result, f"Unit change: TM {tm} = {step}{result}")
