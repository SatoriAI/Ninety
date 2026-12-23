from decimal import Decimal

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
