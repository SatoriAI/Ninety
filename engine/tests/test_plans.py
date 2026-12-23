from decimal import Decimal

import pytest

from ninety_engine import core
from ninety_engine.plans import Advance, Held, Replan, Verdict
from ninety_engine.prefs import Plate, Rounding, UserPrefs
from ninety_engine.program import TrackSlug
from ninety_engine.state import Outcome, ProgramState
from ninety_engine.weights import Unit, Weight

STATE = ProgramState("531", 1, ())
MOVED = Verdict(TrackSlug("squat"), Outcome.COMPLETE, None, None)
PARTIAL = Verdict(TrackSlug("bench_press"), None, Held.PARTIAL, "2 of 3 main sets logged")
STALE = Verdict(TrackSlug("deadlift"), None, Held.STALE, None)


def test_a_verdict_with_neither_an_outcome_nor_a_reason_is_refused() -> None:
    with pytest.raises(ValueError, match="either an outcome or a reason"):
        Verdict(TrackSlug("squat"), None, None, None)


def test_a_verdict_with_both_an_outcome_and_a_reason_is_refused() -> None:
    with pytest.raises(ValueError, match="either an outcome or a reason"):
        Verdict(TrackSlug("squat"), Outcome.COMPLETE, Held.PARTIAL, None)


def test_a_workout_advanced_when_any_of_its_tracks_moved() -> None:
    advance = Advance(STATE, (), (PARTIAL, MOVED))

    assert advance.advanced is True
    assert advance.reason is None


def test_a_workout_that_moved_nothing_gives_the_reason_of_its_first_track() -> None:
    advance = Advance(STATE, (), (PARTIAL, STALE))

    assert advance.advanced is False
    assert advance.reason is Held.PARTIAL


def test_a_workout_with_no_judged_track_is_not_ninety() -> None:
    advance = Advance(STATE, (), ())

    assert advance.advanced is False
    assert advance.reason is Held.NOT_NINETY


def test_a_change_that_moves_no_track_cannot_be_read_as_an_advance() -> None:
    assert not hasattr(Replan(STATE, ()), "advanced")
    assert not hasattr(Replan(STATE, ()), "reason")


def test_the_reasons_a_track_is_held_are_a_closed_set_of_slugs() -> None:
    assert {held.value for held in Held} == {
        "not_ninety",
        "stale",
        "partial",
        "off_plan",
        "missed_reps",
    }


def test_the_constants_of_the_rules_are_exact() -> None:
    assert core.KG_PER_LB == Decimal("0.45359237")
    assert core.HEVY_KG_PLACES == 3
    assert core.E1RM_PER_REP == Decimal("0.0333")


def test_rounding_is_to_the_nearest_loadable_weight_with_ties_down_unless_chosen() -> None:
    prefs = UserPrefs(
        bar=Weight(45, Unit.LB),
        plates=(Plate(Weight(45, Unit.LB)),),
        tm_ratio=90,
        supplemental="none",
        warmup=True,
    )

    assert prefs.rounding is Rounding.NEAREST_TIES_DOWN
    assert prefs.unit is Unit.LB
    assert prefs.plates[0].pairs is None
    assert {mode.value for mode in Rounding} == {"nearest_ties_down", "nearest_ties_up", "down"}
