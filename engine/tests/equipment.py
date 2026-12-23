"""The default bars and plates of section 7.1, and preferences built on them."""

from ninety_engine.prefs import Plate, Rounding, UserPrefs
from ninety_engine.weights import Unit, Weight


def kg(amount: str | int) -> Weight:
    return Weight(amount, Unit.KG)


def lb(amount: str | int) -> Weight:
    return Weight(amount, Unit.LB)


def prefs_with(
    bar: Weight,
    *plates: str,
    rounding: Rounding = Rounding.NEAREST_TIES_DOWN,
    tm_ratio: int = 90,
) -> UserPrefs:
    return UserPrefs(
        bar=bar,
        plates=tuple(Plate(Weight(plate, bar.unit)) for plate in plates),
        tm_ratio=tm_ratio,
        supplemental="none",
        warmup=True,
        rounding=rounding,
    )


KG_PLATES = ("25", "20", "15", "10", "5", "2.5", "1.25")
LB_PLATES = ("45", "35", "25", "10", "5", "2.5")
KG_PREFS = prefs_with(kg(20), *KG_PLATES)
LB_PREFS = prefs_with(lb(45), *LB_PLATES)
