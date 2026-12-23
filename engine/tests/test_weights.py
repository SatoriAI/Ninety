from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from ninety_engine.weights import parse_weight


def test_a_weight_written_with_a_fraction_stays_exact() -> None:
    assert parse_weight("82.5") == Decimal("82.5")


@given(st.decimals(min_value=0, max_value=1000, places=2))
def test_a_weight_survives_the_trip_through_a_string(weight: Decimal) -> None:
    assert parse_weight(str(weight)) == weight
