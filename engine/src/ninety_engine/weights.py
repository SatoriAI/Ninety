"""Placeholder: the program core arrives with `docs/RULES-531.md`."""

from decimal import Decimal


def parse_weight(value: str | int) -> Decimal:
    weight = Decimal(value)
    if not weight.is_finite() or weight < 0:
        raise ValueError(f"A weight is a finite number, zero or more, not {value}")
    return weight
