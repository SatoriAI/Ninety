"""The one-rep max behind a rep set (section 3.1)."""

from decimal import Decimal

from ninety_engine.weights import Weight

# `e1RM = weight x reps x E1RM_PER_REP + weight`; exactly this, not 1/30 (section 3.1).
E1RM_PER_REP = Decimal("0.0333")


def estimated_1rm(weight: Weight, reps: int) -> Weight:
    """The exact estimate, not rounded. The limits of D3 are the caller's to apply."""
    return weight.times(reps).times(str(E1RM_PER_REP)) + weight
