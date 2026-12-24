"""No setting of the caller's decimal context reaches a weight or its line."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from decimal import ROUND_FLOOR, ROUND_UP, Context, localcontext
from itertools import product

from ninety_engine.core import (
    advance,
    change_unit,
    direct_training_max,
    initial_state,
    plan,
    set_training_max,
    skip,
    to_hevy_kg,
    training_max_from_1rm,
)
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.plans import Advance
from ninety_engine.prefs import Rounding, UserPrefs, default_prefs
from ninety_engine.rounding import converted_training_max, quoted, round_load
from ninety_engine.state import LoggedExercise, LoggedSet, ProgramState, WorkoutResult
from ninety_engine.validating import validate_prefs
from ninety_engine.weights import Unit, Weight

NO_TRAPS = Context(traps=[])
EVERY_TRAP = list(NO_TRAPS.flags)


def contexts() -> Iterator[Context]:
    for prec, rounding, traps, (emin, emax) in product(
        (1, 28), (ROUND_UP, ROUND_FLOOR), ([], EVERY_TRAP), ((0, 0), (-1, 1), (-999, 999))
    ):
        yield Context(prec, rounding, emin, emax, traps=traps)


def a_missed_cycle(state: ProgramState, prefs: UserPrefs) -> list[Advance]:
    """The first week trained with a miss, the others skipped: a judgement and a drop."""
    first = plan(FIVE_THREE_ONE, state, prefs)[0]
    (exercise,) = first.exercises
    sets = tuple(LoggedSet(one.load.weight.in_kg(), 1) for one in exercise.sets)
    started = datetime(2026, 3, 3, tzinfo=UTC)
    done = WorkoutResult(first.session, started, (LoggedExercise(exercise.lift, sets),))
    results = [advance(FIVE_THREE_ONE, state, prefs, done)]
    for _ in range(3):
        results.append(skip(FIVE_THREE_ONE, results[-1].state, prefs, exercise.track, started))
    return results


def every_result() -> list[object]:
    """Each public function once per unit, down to the exponent of its amount."""
    results: list[object] = []
    for unit, other in ((Unit.KG, Unit.LB), (Unit.LB, Unit.KG)):
        weight, grid = Weight("142.55", unit), Weight("0.5", other)
        prefs = default_prefs(FIVE_THREE_ONE, unit)
        maxes = {track.slug: direct_training_max(weight) for track in FIVE_THREE_ONE.tracks}
        state = initial_state(FIVE_THREE_ONE, maxes, datetime(2026, 3, 2, tzinfo=UTC))
        results += [
            plan(FIVE_THREE_ONE, state, prefs),
            *a_missed_cycle(state, prefs),
            set_training_max(FIVE_THREE_ONE, state, prefs, state.tracks[0].track, weight),
            change_unit(FIVE_THREE_ONE, state, default_prefs(FIVE_THREE_ONE, other)),
            weight + weight,
            weight - Weight("0.05", unit),
            weight < Weight("142.56", unit),
            weight <= Weight("142.54", unit),
            weight.times("0.0333"),
            weight.percent(85),
            weight.in_kg(),
            weight.floored(Weight("0.5", unit)),
            weight.converted(grid),
            weight.digits,
            weight.decimal_places,
            str(weight),
            to_hevy_kg(weight),
            quoted(Weight("61.235", Unit.KG), unit),
            converted_training_max(weight, grid),
            direct_training_max(weight),
            training_max_from_1rm(FIVE_THREE_ONE, prefs, weight),
            training_max_from_1rm(FIVE_THREE_ONE, prefs, weight, 5),
            validate_prefs(FIVE_THREE_ONE, prefs),
            *(round_load(weight, replace(prefs, rounding=rounding)) for rounding in Rounding),
        ]
    return results


def test_no_decimal_context_changes_a_result_or_makes_it_fail() -> None:
    expected = repr(every_result())

    for context in contexts():
        with localcontext(context):
            assert repr(every_result()) == expected, context
