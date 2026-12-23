from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.validating import validate_program
from ninety_engine.weights import Explained, Unit, Weight


def test_a_weight_written_with_a_fraction_stays_exact() -> None:
    assert Weight.of("82.5", Unit.KG).amount == Decimal("82.5")


@given(st.decimals(min_value=0, max_value=1000, places=2), st.sampled_from(Unit))
def test_a_weight_survives_the_trip_through_a_string(amount: Decimal, unit: Unit) -> None:
    assert Weight.of(str(amount), unit) == Weight(amount, unit)


@given(st.floats())
def test_a_weight_cannot_be_built_from_a_float(amount: float) -> None:
    with pytest.raises(TypeError):
        Weight.of(amount, Unit.KG)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Weight(amount, Unit.KG)  # type: ignore[arg-type]


def test_a_weight_without_a_unit_is_refused() -> None:
    with pytest.raises(TypeError):
        Weight(Decimal(20), "kg")  # type: ignore[arg-type]


@pytest.mark.parametrize("amount", ["NaN", "Infinity", "-Infinity", "-0.5", -20])
def test_a_weight_that_is_not_finite_or_is_negative_is_refused(amount: str | int) -> None:
    with pytest.raises(ValueError, match="A weight is a finite number"):
        Weight.of(amount, Unit.LB)


def test_the_same_amount_in_two_units_is_two_weights() -> None:
    assert Weight.of(45, Unit.KG) != Weight.of(45, Unit.LB)


def test_an_explained_weight_cannot_exist_without_its_explanation() -> None:
    with pytest.raises(ValueError, match="needs its explanation"):
        Explained(Weight.of(85, Unit.KG), " ")


def test_the_five_three_one_definition_has_no_problems() -> None:
    assert validate_program(FIVE_THREE_ONE) == ()
