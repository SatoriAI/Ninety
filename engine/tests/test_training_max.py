"""Training maxes against `docs/RULES-531.md`: sections 3, 6, 9.2, 10.1 and 11.1."""

from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ninety_engine.core import direct_training_max, training_max_from_1rm
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.prefs import UserPrefs, default_prefs
from ninety_engine.program import TrainingMaxRule
from ninety_engine.rounding import converted_training_max, round_load
from ninety_engine.weights import Explained, Unit, Weight


def kg(amount: str | int) -> Weight:
    return Weight(amount, Unit.KG)


def lb(amount: str | int) -> Weight:
    return Weight(amount, Unit.LB)


KG_PREFS = default_prefs(FIVE_THREE_ONE, Unit.KG)
LB_PREFS = default_prefs(FIVE_THREE_ONE, Unit.LB)
HALF_KILO = kg("0.5")
ONE_POUND = lb(1)


def prefs_for(weight: Weight) -> UserPrefs:
    return KG_PREFS if weight.unit is Unit.KG else LB_PREFS


def estimated(weight: Weight, reps: int | None = None, ratio: int = 90) -> Explained:
    prefs = replace(prefs_for(weight), tm_ratio=ratio)
    return training_max_from_1rm(FIVE_THREE_ONE, prefs, weight, reps)


@pytest.mark.parametrize(
    ("weight", "reps", "tm", "line"),
    [
        (kg(90), 5, "94", "90 kg x 5 reps: e1RM 104.985 kg x 90% = 94.4865 -> TM 94 kg"),
        (lb(317), None, "285", "1RM 317 lb x 90% = 285.3 -> TM 285 lb"),
        (lb(275), 5, "288", "275 lb x 5 reps: e1RM 320.7875 lb x 90% = 288.70875 -> TM 288 lb"),
        # The re-estimates of section 11.1 under D10 option (a).
        (kg(85), 2, "81.5", "85 kg x 2 reps: e1RM 90.661 kg x 90% = 81.5949 -> TM 81.5 kg"),
    ],
)
def test_the_estimates_of_the_rules_are_reproduced_with_their_lines(
    weight: Weight, reps: int | None, tm: str, line: str
) -> None:
    assert estimated(weight, reps) == Explained(Weight(tm, weight.unit), line)


def test_a_product_already_on_the_grid_is_written_once() -> None:
    assert estimated(kg(100)).explanation == "1RM 100 kg x 90% = TM 90 kg"


def test_the_85_percent_ratio_is_used_when_it_is_chosen() -> None:
    assert estimated(kg(100), ratio=85) == Explained(kg(85), "1RM 100 kg x 85% = TM 85 kg")


def test_one_rep_counts_as_a_tested_1rm() -> None:
    assert estimated(lb(317), 1) == estimated(lb(317))


def test_ten_reps_are_estimated_and_eleven_are_refused() -> None:
    # 100 x 10 x 0.0333 + 100 = 133.3; x 90% = 119.97.
    assert estimated(kg(100), 10).weight == kg("119.5")
    with pytest.raises(ValueError, match="cannot be estimated from 11 reps"):
        estimated(kg(100), 11)


@pytest.mark.parametrize("reps", [0, -1])
def test_a_1rm_is_not_estimated_from_fewer_than_one_rep(reps: int) -> None:
    with pytest.raises(ValueError, match=f"cannot be estimated from {reps} reps"):
        estimated(kg(100), reps)


@pytest.mark.parametrize("reps", [True, 1.0, "5"])
def test_reps_are_a_whole_number(reps: object) -> None:
    with pytest.raises(TypeError, match="Reps are a whole number"):
        estimated(kg(100), reps)  # type: ignore[arg-type]


def test_a_1rm_has_at_most_two_decimals_and_trailing_zeros_do_not_count() -> None:
    assert estimated(kg("100.500")).weight == kg(90)
    with pytest.raises(ValueError, match="A 1RM has at most 2 decimal places"):
        estimated(kg("100.125"))


def test_a_1rm_with_too_many_digits_is_a_value_error() -> None:
    with pytest.raises(ValueError, match="too many digits"):
        estimated(kg("9" * 200), 5)


def test_the_limits_and_the_grid_are_the_programs_own() -> None:
    rule = TrainingMaxRule(
        ratios=(90,), grid=(), estimate_max_reps=None, single_rep_is_tested=False
    )
    program = replace(FIVE_THREE_ONE, training_max=rule)

    exact = training_max_from_1rm(program, KG_PREFS, kg(90), 5)
    single = training_max_from_1rm(program, KG_PREFS, kg(100), 1)
    many = training_max_from_1rm(program, KG_PREFS, kg(100), 20)

    assert exact.explanation == "90 kg x 5 reps: e1RM 104.985 kg x 90% = TM 94.4865 kg"
    assert single.weight == kg("92.997")
    assert many.weight == kg("149.94")


def test_a_1rm_in_another_unit_than_the_users_is_refused() -> None:
    with pytest.raises(ValueError, match="The 1RM is in lb"):
        training_max_from_1rm(FIVE_THREE_ONE, KG_PREFS, lb(317))


def test_a_1rm_too_light_for_any_training_max_is_refused() -> None:
    with pytest.raises(ValueError, match="too light"):
        estimated(kg("0.5"))


def test_a_ratio_the_program_does_not_offer_is_refused() -> None:
    with pytest.raises(ValueError, match="tm_ratio"):
        estimated(kg(100), ratio=80)


def test_a_definition_with_a_problem_is_refused() -> None:
    with pytest.raises(ValueError, match="revision"):
        training_max_from_1rm(replace(FIVE_THREE_ONE, revision=0), KG_PREFS, kg(100))


@given(st.integers(200, 100_000), st.integers(1, 10), st.sampled_from(Unit))
def test_an_estimate_is_on_the_grid_and_less_than_one_step_below_the_product(
    hundredths: int, reps: int, unit: Unit
) -> None:
    weight = Weight(hundredths, unit).times("0.01")
    grid = HALF_KILO if unit is Unit.KG else ONE_POUND
    product = weight if reps == 1 else weight.times(reps).times("0.0333") + weight

    tm = estimated(weight, reps).weight

    assert tm.floored(grid) == tm
    assert tm <= product.percent(90) < tm + grid


@pytest.mark.parametrize(
    ("entered", "line"),
    [
        (kg(95), "TM 95 kg, entered directly"),
        (kg("94.37"), "TM 94.37 kg, entered directly"),
        (lb("285.500"), "TM 285.5 lb, entered directly"),
    ],
)
def test_a_direct_training_max_is_kept_as_entered(entered: Weight, line: str) -> None:
    assert direct_training_max(entered) == Explained(entered, line)


def test_a_direct_training_max_of_zero_is_refused() -> None:
    with pytest.raises(ValueError, match="greater than 0"):
        direct_training_max(kg(0))


def test_a_direct_training_max_with_three_decimals_is_refused() -> None:
    with pytest.raises(ValueError, match="at most 2 decimal places"):
        direct_training_max(kg("94.375"))


@pytest.mark.parametrize(
    ("tm", "grid", "converted", "line"),
    [
        (kg(95), ONE_POUND, lb(209), "Unit change: TM 95 kg = 209.43 -> 209 lb"),
        # 285 x 0.45359237 = 129.27382545, cut and not rounded.
        (lb(285), HALF_KILO, kg(129), "Unit change: TM 285 lb = 129.27 -> 129 kg"),
        # 209 lb is 94.80080533 kg, between these two.
        (kg("94.80"), ONE_POUND, lb(208), "Unit change: TM 94.8 kg = 208.99 -> 208 lb"),
        (kg("94.81"), ONE_POUND, lb(209), "Unit change: TM 94.81 kg = 209.02 -> 209 lb"),
        (lb(100_000_000), HALF_KILO, kg(45_359_237), None),
    ],
)
def test_a_change_of_unit_floors_the_training_max_in_the_new_unit(
    tm: Weight, grid: Weight, converted: Weight, line: str | None
) -> None:
    line = line or f"Unit change: TM {tm} = {converted}"
    assert converted_training_max(tm, grid) == Explained(converted, line)


def test_a_change_to_the_unit_the_training_max_already_has_is_refused() -> None:
    with pytest.raises(ValueError, match="already in kg"):
        converted_training_max(kg(95), HALF_KILO)


def test_a_training_max_too_light_for_the_new_unit_is_refused() -> None:
    with pytest.raises(ValueError, match="too light to convert"):
        converted_training_max(kg("0.45"), ONE_POUND)


@given(st.integers(1, 100_000))
def test_a_training_max_in_pounds_is_the_largest_whole_number_not_above_the_kilograms(
    hundredths: int,
) -> None:
    tm = kg(hundredths).times("0.01")
    pounds = tm.converted(ONE_POUND)

    assert pounds.in_kg() <= tm < (pounds + ONE_POUND).in_kg()


# Section 11.1: the new training max, and week 1, set 1 of the next cycle at 65%.
@pytest.mark.parametrize(
    ("new_tm", "expected", "exact", "rounded"),
    [
        (kg(95) + kg("2.5"), kg("97.5"), "63.375", "62.5"),
        (lb(285) + lb(10), lb(295), "191.75", "190"),
        (kg(95).percent(90).floored(HALF_KILO), kg("85.5"), "55.575", "55"),
        (lb(285).percent(90).floored(ONE_POUND), lb(256), "166.4", "165"),
        (kg(95), kg(95), "61.75", "62.5"),
    ],
    ids=["kg complete", "lb complete", "kg missed", "lb missed", "kg skipped"],
)
def test_the_training_max_after_a_cycle_and_its_first_set_match_the_rules(
    new_tm: Weight, expected: Weight, exact: str, rounded: str
) -> None:
    first_set = new_tm.percent(65)

    assert new_tm == expected
    assert first_set == Weight(exact, new_tm.unit)
    assert round_load(first_set, prefs_for(new_tm)) == Weight(rounded, new_tm.unit)
