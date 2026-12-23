from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ninety_engine.weights import parse_weight


def test_a_weight_written_with_a_fraction_stays_exact() -> None:
    assert parse_weight("82.5") == Decimal("82.5")


@given(st.decimals(min_value=0, max_value=1000, places=2))
def test_a_weight_survives_the_trip_through_a_string(weight: Decimal) -> None:
    assert parse_weight(str(weight)) == weight


@pytest.mark.parametrize("value", ["NaN", "sNaN", "Infinity", "-Infinity"])
def test_a_weight_that_is_not_a_finite_number_is_refused(value: str) -> None:
    with pytest.raises(ValueError, match="A weight is a finite number"):
        parse_weight(value)


@pytest.mark.parametrize("value", ["-0.5", -20])
def test_a_negative_weight_is_refused(value: str | int) -> None:
    with pytest.raises(ValueError, match="A weight is a finite number"):
        parse_weight(value)


def test_a_weight_of_zero_is_accepted() -> None:
    assert parse_weight(0) == Decimal(0)
