from collections.abc import Callable
from dataclasses import replace
from decimal import ROUND_FLOOR, Decimal, localcontext

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ninety_engine.weights import Explained, Unit, Weight


def test_a_weight_written_with_a_fraction_stays_exact() -> None:
    assert Weight("82.5", Unit.KG).amount == Decimal("82.5")


@given(st.integers(min_value=0, max_value=100_000), st.sampled_from(Unit))
def test_a_weight_survives_the_trip_through_a_string(hundredths: int, unit: Unit) -> None:
    text = f"{hundredths // 100}.{hundredths % 100:02d}"

    assert str(Weight(text, unit).amount) == text
    assert Weight(str(Weight(text, unit).amount), unit) == Weight(text, unit)


def test_a_trailing_zero_does_not_make_another_weight() -> None:
    assert Weight("95.0", Unit.KG) == Weight(95, Unit.KG)
    assert hash(Weight("95.0", Unit.KG)) == hash(Weight(95, Unit.KG))


@given(st.floats())
def test_a_weight_cannot_be_built_from_a_float(amount: float) -> None:
    with pytest.raises(TypeError):
        Weight(amount, Unit.KG)  # type: ignore[arg-type]


def test_a_weight_cannot_be_built_from_a_decimal_that_may_hide_a_float() -> None:
    with pytest.raises(TypeError):
        Weight(Decimal.from_float(0.1), Unit.KG)  # type: ignore[arg-type]


def test_a_weight_cannot_be_built_from_a_boolean() -> None:
    with pytest.raises(TypeError):
        Weight(True, Unit.KG)


def test_a_weight_without_a_unit_is_refused() -> None:
    with pytest.raises(TypeError):
        Weight(20, "kg")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "amount",
    [
        "NaN",
        "Infinity",
        "-Infinity",
        "-0.5",
        "-0",
        "+5",
        "1E+400000",
        "1e2",
        "1_0",
        " 20",
        "20\n",
        "",
        ".5",
        "5.",
        "٣",
        -20,
    ],
)
def test_a_weight_that_is_not_plain_digits_zero_or_more_is_refused(amount: str | int) -> None:
    with pytest.raises(ValueError, match="A weight is plain digits"):
        Weight(amount, Unit.LB)


def test_the_same_amount_in_two_units_is_two_weights() -> None:
    assert Weight(45, Unit.KG) != Weight(45, Unit.LB)


def test_an_explained_weight_cannot_exist_without_its_explanation() -> None:
    with pytest.raises(ValueError, match="needs its explanation"):
        Explained(Weight(85, Unit.KG), " ")


@pytest.mark.parametrize(
    "amount", [85.5, Decimal("85.5"), 85, "85.5"], ids=["float", "decimal", "integer", "string"]
)
def test_an_explained_weight_holds_a_weight_and_nothing_else(amount: object) -> None:
    with pytest.raises(TypeError):
        Explained(amount, "TM 100 kg x 85% = 85 kg")  # type: ignore[arg-type]


def test_weights_in_one_unit_are_added_and_subtracted_exactly() -> None:
    assert Weight("0.1", Unit.KG) + Weight("0.2", Unit.KG) == Weight("0.3", Unit.KG)
    assert Weight(95, Unit.KG) - Weight("7.5", Unit.KG) == Weight("87.5", Unit.KG)


@pytest.mark.parametrize(
    "operation",
    [
        lambda one, other: one + other,
        lambda one, other: one - other,
        lambda one, other: one < other,
        lambda one, other: one <= other,
        lambda one, other: one > other,
        lambda one, other: one >= other,
        lambda one, other: one.floored(other),
    ],
    ids=["+", "-", "<", "<=", ">", ">=", "floored"],
)
@pytest.mark.parametrize(
    ("other", "error"), [(Weight(45, Unit.LB), ValueError), (Decimal(45), TypeError)]
)
def test_a_weight_is_combined_only_with_a_weight_in_its_own_unit(
    operation: Callable[[Weight, object], object], other: object, error: type[Exception]
) -> None:
    with pytest.raises(error):
        operation(Weight(100, Unit.KG), other)


def test_a_weight_cannot_become_negative() -> None:
    with pytest.raises(ValueError, match="zero or more, not -5"):
        Weight(20, Unit.KG) - Weight(25, Unit.KG)


@pytest.mark.parametrize("amount", ["NaN", "Infinity", "-1", "-0"])
def test_a_computed_amount_that_is_not_finite_and_zero_or_more_is_refused(amount: str) -> None:
    with pytest.raises(ValueError, match="finite and zero or more"):
        Weight._of(Decimal(amount), Unit.KG)


@pytest.mark.parametrize("amount", [85.5, 85, "85.5"], ids=["float", "integer", "string"])
def test_a_computed_amount_that_is_not_a_decimal_is_refused(amount: object) -> None:
    with pytest.raises(TypeError, match="is a Decimal"):
        Weight._of(amount, Unit.KG)  # type: ignore[arg-type]


@pytest.mark.parametrize("percent", [85.0, "85", Decimal(85), True])
def test_a_percentage_is_an_integer(percent: object) -> None:
    with pytest.raises(TypeError, match="A percentage is an integer"):
        Weight(100, Unit.KG).percent(percent)  # type: ignore[arg-type]


@pytest.mark.parametrize("factor", [0.0333, Decimal("0.0333"), None])
def test_a_factor_is_written_like_an_amount(factor: object) -> None:
    with pytest.raises(TypeError, match="A factor is built from"):
        Weight(100, Unit.KG).times(factor)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("amount", "floored"), [("94.4865", "94"), ("94.5", "94.5"), ("94.99", "94.5"), ("0.4", "0")]
)
def test_a_weight_is_floored_to_the_grid(amount: str, floored: str) -> None:
    grid = Weight("0.5", Unit.KG)

    assert Weight(amount, Unit.KG).floored(grid) == Weight(floored, Unit.KG)


def test_a_grid_of_zero_is_refused() -> None:
    with pytest.raises(ValueError, match="A grid is more than zero"):
        Weight(20, Unit.KG).floored(Weight(0, Unit.KG))


@given(st.integers(0, 10**60), st.integers(0, 100))
def test_the_callers_decimal_context_never_changes_a_result(amount: int, percent: int) -> None:
    with localcontext(prec=3, rounding=ROUND_FLOOR):
        weight = Weight(amount, Unit.LB)
        product, kilograms = weight.percent(percent), weight.in_kg()
        total, difference = weight + Weight(1, Unit.LB), weight + weight - weight

    assert product == Weight(str(amount * percent), Unit.LB).times("0.01")
    assert product.floored(Weight(1, Unit.LB)) == Weight(amount * percent // 100, Unit.LB)
    assert total == Weight(amount + 1, Unit.LB)
    assert difference == weight
    assert kilograms.times(100_000_000) == Weight(amount * 45359237, Unit.KG)


def test_a_result_is_exact_up_to_200_digits() -> None:
    assert Weight("9" * 200, Unit.KG).times(1) == Weight("9" * 200, Unit.KG)


@pytest.mark.parametrize(
    "operation",
    [lambda weight: weight.times(11), lambda weight: weight.floored(Weight("0.5", Unit.KG))],
    ids=["product", "quotient"],
)
def test_a_result_too_long_to_be_exact_is_a_value_error_and_never_rounded(
    operation: Callable[[Weight], Weight],
) -> None:
    with pytest.raises(ValueError, match="too many digits"):
        operation(Weight("9" * 200, Unit.KG))


@pytest.mark.parametrize(
    ("amount", "text"),
    [("94.4000", "94.4 kg"), ("95.00", "95 kg"), (100, "100 kg"), ("0.0000001", "0.0000001 kg")],
)
def test_a_weight_is_written_without_trailing_zeros_or_an_exponent(
    amount: str | int, text: str
) -> None:
    assert str(Weight(amount, Unit.KG)) == text


def test_replacing_the_amount_of_a_weight_works() -> None:
    replaced = replace(Weight(95, Unit.KG), amount=97)  # type: ignore[arg-type]

    assert replaced == Weight(97, Unit.KG)


def test_replacing_only_the_unit_of_a_weight_says_why_it_fails() -> None:
    with pytest.raises(TypeError, match=r"dataclasses\.replace.*only with a new amount"):
        replace(Weight(95, Unit.KG), unit=Unit.LB)
