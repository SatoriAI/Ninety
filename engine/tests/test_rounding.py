"""Rounding, conversion and the weight tables of `docs/RULES-531.md`, sections 7 and 10."""

from collections.abc import Iterator
from dataclasses import replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ninety_engine.core import to_hevy_kg
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.prefs import Plate, Rounding, UserPrefs, default_prefs
from ninety_engine.rounding import _lightest_loads, quoted, round_load
from ninety_engine.validating import validate_prefs
from ninety_engine.weights import Unit, Weight

KG_PREFS = default_prefs(FIVE_THREE_ONE, Unit.KG)
LB_PREFS = default_prefs(FIVE_THREE_ONE, Unit.LB)


def kg(amount: str | int) -> Weight:
    return Weight(amount, Unit.KG)


def lb(amount: str | int) -> Weight:
    return Weight(amount, Unit.LB)


def prefs_with(
    bar: Weight, *plates: str, rounding: Rounding = Rounding.NEAREST_TIES_DOWN
) -> UserPrefs:
    sizes = tuple(Plate(Weight(plate, bar.unit)) for plate in plates)
    return replace(KG_PREFS, bar=bar, plates=sizes, rounding=rounding)


# Copied from the rules row by row: percent of TM, exact product, rounded weight.
BENCH_95_KG = [
    ("weeks 1-3 warm-up", "40 / 50 / 60", "38 / 47.5 / 57", "37.5 / 47.5 / 57.5"),
    ("week 1 main", "65 / 75 / 85", "61.75 / 71.25 / 80.75", "62.5 / 70 / 80"),
    ("week 2 main", "70 / 80 / 90", "66.5 / 76 / 85.5", "67.5 / 75 / 85"),
    ("week 3 main", "75 / 85 / 95", "71.25 / 80.75 / 90.25", "70 / 80 / 90"),
    ("week 4 deload", "40 / 50 / 60", "38 / 47.5 / 57", "37.5 / 47.5 / 57.5"),
    ("FSL", "65 / 70 / 75", "61.75 / 66.5 / 71.25", "62.5 / 67.5 / 70"),
    ("BBB 50", "50", "47.5", "47.5"),
    ("BBB 60", "60", "57", "57.5"),
    ("BBB 70", "70", "66.5", "67.5"),
]

# The same, and the kilograms sent to Hevy.
SQUAT_285_LB = [
    (
        "weeks 1-3 warm-up",
        "40 / 50 / 60",
        "114 / 142.5 / 171",
        "115 / 140 / 170",
        "52.163 / 63.503 / 77.111",
    ),
    (
        "week 1 main",
        "65 / 75 / 85",
        "185.25 / 213.75 / 242.25",
        "185 / 215 / 240",
        "83.915 / 97.522 / 108.862",
    ),
    (
        "week 2 main",
        "70 / 80 / 90",
        "199.5 / 228 / 256.5",
        "200 / 230 / 255",
        "90.718 / 104.326 / 115.666",
    ),
    (
        "week 3 main",
        "75 / 85 / 95",
        "213.75 / 242.25 / 270.75",
        "215 / 240 / 270",
        "97.522 / 108.862 / 122.470",
    ),
    (
        "week 4 deload",
        "40 / 50 / 60",
        "114 / 142.5 / 171",
        "115 / 140 / 170",
        "52.163 / 63.503 / 77.111",
    ),
    (
        "FSL",
        "65 / 70 / 75",
        "185.25 / 199.5 / 213.75",
        "185 / 200 / 215",
        "83.915 / 90.718 / 97.522",
    ),
    ("BBB 50", "50", "142.5", "140", "63.503"),
    ("BBB 60", "60", "171", "170", "77.111"),
    ("BBB 70", "70", "199.5", "200", "90.718"),
]


def cells(*columns: str) -> Iterator[tuple[str, ...]]:
    return zip(*(column.split(" / ") for column in columns), strict=True)


@pytest.mark.parametrize("row", BENCH_95_KG, ids=lambda row: row[0])
def test_the_bench_press_table_for_95_kg_is_reproduced(row: tuple[str, ...]) -> None:
    for percent, exact, rounded in cells(*row[1:]):
        product = kg(95).percent(int(percent))

        assert product == kg(exact)
        assert round_load(product, KG_PREFS) == kg(rounded)
        assert to_hevy_kg(kg(rounded)) == kg(rounded)


@pytest.mark.parametrize("row", SQUAT_285_LB, ids=lambda row: row[0])
def test_the_squat_table_for_285_lb_is_reproduced(row: tuple[str, ...]) -> None:
    for percent, exact, rounded, sent in cells(*row[1:]):
        product = lb(285).percent(int(percent))

        assert product == lb(exact)
        assert round_load(product, LB_PREFS) == lb(rounded)
        assert to_hevy_kg(lb(rounded)) == kg(sent)


@pytest.mark.parametrize(
    ("rounding", "tie", "above_the_middle"),
    [
        (Rounding.NEAREST_TIES_DOWN, "70", "72.5"),
        (Rounding.NEAREST_TIES_UP, "72.5", "72.5"),
        (Rounding.DOWN, "70", "70"),
    ],
)
def test_each_rounding_mode_picks_its_own_side(
    rounding: Rounding, tie: str, above_the_middle: str
) -> None:
    prefs = replace(KG_PREFS, rounding=rounding)

    assert round_load(kg("71.25"), prefs) == kg(tie)
    assert round_load(kg("71.26"), prefs) == kg(above_the_middle)
    assert round_load(kg("70"), prefs) == kg(70)


@pytest.mark.parametrize("rounding", Rounding)
def test_a_weight_below_the_bar_becomes_the_bar(rounding: Rounding) -> None:
    prefs = replace(KG_PREFS, rounding=rounding)

    assert round_load(kg(40).percent(40), prefs) == kg(20)
    assert round_load(kg(0), prefs) == kg(20)


def test_a_44_lb_bar_gives_44_49_and_54() -> None:
    prefs = prefs_with(lb(44), "45", "35", "25", "10", "5", "2.5")

    assert [round_load(lb(near), prefs) for near in (45, 50, 55)] == [lb(44), lb(49), lb(54)]


def test_plates_that_are_not_multiples_of_the_smallest_load_what_they_can() -> None:
    prefs = prefs_with(kg(20), "1.25", "0.5")

    # Loads above the bar: 0, 1, 2, 2.5, 3, 3.5, 4, ...; there is no 0.5 or 1.5.
    assert round_load(kg("20.5"), prefs) == kg(20)
    assert round_load(kg("21.6"), prefs) == kg(22)
    assert round_load(kg("22.4"), prefs) == kg("22.5")
    assert round_load(kg("23.6"), prefs) == kg("23.5")


def test_a_plate_with_a_limited_number_of_pairs_is_refused_and_not_treated_as_unlimited() -> None:
    prefs = replace(KG_PREFS, plates=(Plate(kg(20), pairs=1),))

    with pytest.raises(ValueError, match="limited number of plates"):
        round_load(kg(100), prefs)


@pytest.mark.parametrize(
    ("bar", "plates", "message"),
    [
        ("0", ["20"], "bar: weighs more than zero"),
        ("20.125", ["20"], "bar: has at most 2 decimal places"),
        ("20", [], "plates: needs at least one plate"),
        ("20", ["0"], "plates: each weighs more than zero"),
        ("20", ["1.000000000001", "1"], "plates: each has at most 2 decimal places"),
        ("20", ["1000.01", "1000"], "plates: each weighs at most 100"),
        ("20", [str(size) for size in range(1, 14)], "plates: has at most 12 sizes"),
    ],
)
def test_equipment_that_was_not_validated_is_refused_before_it_is_searched(
    bar: str, plates: list[str], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        round_load(kg(100), prefs_with(kg(bar), *plates))


def test_the_longest_search_the_limits_allow_goes_through_ten_thousand_loads() -> None:
    plates = [hundredths(10_000 - size) for size in range(12)]
    prefs = prefs_with(kg(20), *plates)
    pairs = tuple(sorted(2 * (10_000 - size) for size in range(12)))

    assert validate_prefs(FIVE_THREE_ONE, prefs) == ()
    assert len(_lightest_loads(pairs)) == 9_989
    # Two pairs hold at most 400 above the bar and three at least 599.34.
    assert round_load(kg(470), prefs) == kg(420)
    assert round_load(kg(550), prefs) == kg("619.34")


def test_a_rounding_mode_that_is_not_one_of_the_three_is_refused() -> None:
    prefs = replace(KG_PREFS, rounding="down")  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="Not a rounding mode: 'down'"):
        round_load(kg(10), prefs)


def test_a_weight_in_another_unit_than_the_bar_is_refused() -> None:
    with pytest.raises(ValueError, match="Units do not mix"):
        round_load(lb(135), KG_PREFS)


def loads_up_to(limit: int, pairs: list[int]) -> set[int]:
    """Every sum of `pairs` up to `limit`, by trying them all."""
    loads = {0}
    for load in range(1, limit + 1):
        if any(load - pair in loads for pair in pairs):
            loads.add(load)
    return loads


def hundredths(amount: int) -> str:
    return f"{amount // 100}.{amount % 100:02d}"


@given(
    st.lists(st.integers(1, 40), min_size=1, max_size=4, unique=True),
    st.integers(0, 300),
    st.sampled_from(Rounding),
    st.sampled_from(Unit),
)
def test_a_rounded_weight_is_the_one_a_search_through_all_loads_finds(
    plates: list[int], room: int, rounding: Rounding, unit: Unit
) -> None:
    prefs = prefs_with(Weight(20, unit), *map(hundredths, plates), rounding=rounding)
    pairs = [2 * plate for plate in plates]
    loads = loads_up_to(room + min(pairs), pairs)
    lower = max(load for load in loads if load <= room)
    upper = min(load for load in loads if load >= room)
    down, up = room - lower, upper - room
    takes_upper = up < down or (up == down and rounding is Rounding.NEAREST_TIES_UP)
    expected = upper if takes_upper and rounding is not Rounding.DOWN else lower

    rounded = round_load(Weight(hundredths(2000 + room), unit), prefs)

    assert rounded == Weight(hundredths(2000 + expected), unit)


amounts = st.integers(0, 100_000).map(hundredths)


@given(amounts, st.sampled_from([(KG_PREFS, kg("2.5")), (LB_PREFS, lb(5))]))
def test_a_rounded_weight_is_the_bar_and_a_whole_number_of_steps(
    amount: str, equipment: tuple[UserPrefs, Weight]
) -> None:
    prefs, step = equipment
    load = round_load(Weight(amount, prefs.unit), prefs) - prefs.bar

    assert load.floored(step) == load


@given(
    amounts,
    amounts,
    st.integers(1, 100),
    st.sampled_from(Rounding),
    st.sampled_from([("25", "10", "1.25"), ("1.25", "0.5"), ("7", "3", "1.1")]),
)
def test_a_higher_training_max_never_gives_a_lower_weight(
    one: str, other: str, percent: int, rounding: Rounding, plates: tuple[str, ...]
) -> None:
    prefs = prefs_with(kg(20), *plates, rounding=rounding)
    lighter, heavier = sorted([kg(one), kg(other)])

    assert round_load(lighter.percent(percent), prefs) <= round_load(
        heavier.percent(percent), prefs
    )


@pytest.mark.parametrize(
    ("pounds", "sent"), [(135, "61.235"), ("0.5", "0.227"), (125, "56.699"), (1000, "453.592")]
)
def test_pounds_are_sent_as_kilograms_with_three_decimals(pounds: str | int, sent: str) -> None:
    assert to_hevy_kg(lb(pounds)) == kg(sent)


def test_135_lb_is_61_23496995_kg_before_it_is_quantized() -> None:
    assert lb(135).in_kg() == kg("61.23496995")


def test_exactly_half_a_gram_is_rounded_up() -> None:
    assert lb(50_000).in_kg() == kg("22679.6185")
    assert to_hevy_kg(lb(50_000)) == kg("22679.619")


def test_kilograms_are_sent_as_they_are() -> None:
    assert to_hevy_kg(kg("61.2345")) == kg("61.2345")


def test_every_half_pound_up_to_1000_lb_is_quoted_back_from_what_was_sent() -> None:
    for halves in range(2001):
        pounds = lb(halves).times("0.5")
        sent = to_hevy_kg(pounds)

        assert quoted(sent, Unit.LB) == pounds
        assert quoted(sent.floored(kg("0.01")), Unit.LB) == pounds
        assert quoted(quoted(sent, Unit.KG), Unit.LB) == pounds


@pytest.mark.parametrize(
    ("logged", "unit", "shown"),
    [
        ("122.47", Unit.LB, "270 lb"),
        ("85", Unit.KG, "85 kg"),
        ("61.235", Unit.KG, "61.23 kg"),
        ("61.2351", Unit.KG, "61.24 kg"),
        # Exactly 0.25 lb and 0.75 lb: ties between two halves of a pound.
        ("0.1133980925", Unit.LB, "0 lb"),
        ("0.3401942775", Unit.LB, "0.5 lb"),
    ],
)
def test_a_logged_weight_is_quoted_at_the_closest_step_the_lower_on_a_tie(
    logged: str, unit: Unit, shown: str
) -> None:
    assert str(quoted(kg(logged), unit)) == shown


@given(amounts, st.sampled_from(Unit), st.sampled_from(Unit))
def test_every_operation_returns_the_unit_it_documents(amount: str, unit: Unit, to: Unit) -> None:
    weight = Weight(amount, unit)
    prefs = KG_PREFS if unit is Unit.KG else LB_PREFS
    same = (
        weight + weight,
        weight - weight,
        weight.times(3),
        weight.percent(85),
        weight.floored(Weight("0.5", unit)),
        round_load(weight, prefs),
    )

    assert {each.unit for each in same} == {unit}
    assert weight.converted(Weight("0.5", to)).unit is to
    assert quoted(weight, to).unit is to
    assert weight.in_kg().unit is to_hevy_kg(weight).unit is Unit.KG
