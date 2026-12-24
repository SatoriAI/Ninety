"""Sections 8.2, 8.3 and 12: what a workout makes of the week of a track."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from itertools import combinations
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_plan_tables import BENCH, DAYS, OPENED, SQUAT, at, with_track
from workouts import (
    BENCH_AT_95,
    KG_PREFS,
    LB_PREFS,
    complete,
    day,
    logged,
    new_state,
    quote,
    with_completion,
    workout,
)

from ninety_engine.core import advance
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.plans import Advance, Held
from ninety_engine.prefs import UserPrefs
from ninety_engine.program import LiftSlug, Lighter, ProgramDefinition, SessionSlug
from ninety_engine.state import (
    LoggedExercise,
    LoggedSet,
    Outcome,
    ProgramState,
    SetKind,
    WeekResult,
    WorkoutResult,
)
from ninety_engine.validating import validate_state
from ninety_engine.weights import Unit, Weight

# Copied from section 12 row by row.
SECTION_12 = """
| 62.5x5, 70x5, 80x8 | as written | 1, 2, 3 | `complete` | 80x8 | week 2 |
| 62.5x5, 70x5, 80x8 (failure) | AMRAP marked as failure | 1, 2, 3 | `complete` | 80x8 | week 2 |
| 40x5 (warmup), 62.5x5, 70x5, 80x6, 60x9 (dropset) | warm-up and drop set | 2, 3, 4 | `complete` \
| 80x6 | week 2 |
| 62.5x5, 70x5 | stopped early | none | `partial` | - | week 1 |
| 62.5x5, 70x5, 80x3 | missed minimum | 1, 2, 3 | `complete_missed` | 80x3 | week 2 |
| 62.5x5, 70x5, 80x0 | failed attempt, 0 reps | 1, 2, 3 | `complete_missed` | 80x0 | week 2 |
| 62.5x5, 70x5, 85x1, 80x7 | extra heavy single | 1, 2, 4 | `complete` | 80x7 | week 2 |
| 65x5, 70x5, 80x6, 62.5x5, 62.5x5 | first set heavier, then FSL | 1, 2, 3 | `complete` | 80x6 \
| week 2 |
| 62.5x5, 70x5, 77.5x9 | last set too light | none | `off_plan` | - | week 1 |
| 62.5x5, 70x5, 80x3, 80x5 | second attempt | 1, 2, 3 | `complete_missed` | 80x3 | week 2 |
| 70x5, 80x5, 47.5x10, 47.5x10 | first set skipped, then BBB | none | `off_plan` | - | week 1 |
| 62.5x5, 70x5, 82.5x6 | last set heavier | 1, 2, 3 | `complete` | 82.5x6 | week 2 |
| 80x5, 70x5, 62.5x5 | descending order | none | `off_plan` | - | week 1 |
"""
ROWS = [[cell.strip(" `") for cell in row.split("|")[1:-1]] for row in SECTION_12.split("\n")[1:-1]]


def judged(
    sets: str,
    program: ProgramDefinition = FIVE_THREE_ONE,
    prefs: UserPrefs = KG_PREFS,
    state: ProgramState = BENCH_AT_95,
) -> Advance:
    return advance(program, state, prefs, workout(sets))


def bench_results(advanced: Advance) -> tuple[WeekResult, ...]:
    return advanced.state.track(BENCH).results


@pytest.mark.parametrize(
    ("sets", "outcome", "amrap", "then"),
    [(row[0], row[3], row[4], row[5]) for row in ROWS],
    ids=[row[1] for row in ROWS],
)
def test_every_row_of_section_12_has_its_verdict_and_result(
    sets: str, outcome: str, amrap: str, then: str
) -> None:
    advanced = judged(sets)

    (verdict,) = advanced.verdicts
    assert verdict.track == BENCH
    assert f"week {advanced.state.track(BENCH).week}" == then
    if amrap == "-":
        assert verdict.outcome is None
        assert verdict.held is Held(outcome)
        line = "2 of 3 main sets logged: bench press stays in week 1"
        assert verdict.explanation == (line if outcome == "partial" else None)
        assert advanced.state is BENCH_AT_95
        assert advanced.plans == ()
        return
    assert (verdict.outcome, verdict.held, verdict.explanation) == (Outcome(outcome), None, None)
    weight, reps = amrap.split("x")
    last = quote(3, weight, int(reps), 5)
    missed = last if outcome == "complete_missed" else None
    assert bench_results(advanced) == (WeekResult(1, Outcome(outcome), last, missed),)
    others = [track for track in advanced.state.tracks if track.track != BENCH]
    assert others == [track for track in BENCH_AT_95.tracks if track.track != BENCH]
    assert [str(routine.session) for routine in advanced.plans] == [BENCH]


def test_the_extra_sets_of_a_match_are_told_apart_by_their_reps() -> None:
    """The matched positions of section 12, seen through reps that differ in every set."""
    advanced = judged("62.5x4, 62.5x9, 70x8, 85x1, 80x7")

    assert bench_results(advanced)[0].missed == quote(1, "62.5", 4, 5)
    assert bench_results(advanced)[0].amrap == quote(3, "80", 7, 5)


# Which workouts are considered.


@pytest.mark.parametrize("session", [None, "arms"])
def test_a_workout_from_no_ninety_routine_judges_nothing(session: str | None) -> None:
    casual = replace(
        workout("62.5x5, 70x5, 80x8"), session=SessionSlug(session) if session else None
    )

    advanced = advance(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, casual)

    assert (advanced.advanced, advanced.reason) == (False, Held.NOT_NINETY)
    assert (advanced.verdicts, advanced.plans) == ((), ())
    assert advanced.state is BENCH_AT_95


@pytest.mark.parametrize(("seconds", "held"), [(-1, Held.STALE), (0, Held.STALE), (1, None)])
def test_a_workout_counts_only_when_it_started_after_the_track_was_opened(
    seconds: int, held: Held | None
) -> None:
    done = replace(
        workout("62.5x5, 70x5, 80x8"),
        started_at=(OPENED + timedelta(seconds=seconds)).astimezone(timezone(timedelta(hours=9))),
    )

    assert advance(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, done).reason is held


def test_a_workout_in_the_hour_a_clock_repeats_is_later_than_the_first_pass() -> None:
    warsaw = ZoneInfo("Europe/Warsaw")
    first = datetime(2026, 10, 25, 2, 30, tzinfo=warsaw)
    bench = replace(BENCH_AT_95.track(BENCH), opened_at=first)
    done = replace(workout("62.5x5, 70x5, 80x8"), started_at=first.replace(fold=1))

    advanced = advance(FIVE_THREE_ONE, with_track(BENCH_AT_95, bench), KG_PREFS, done)

    assert advanced.advanced
    assert advanced.state.track(BENCH).opened_at.fold == 1


def test_an_early_workout_with_too_few_sets_is_stale_before_it_is_partial() -> None:
    early = replace(workout("62.5x5"), started_at=OPENED)

    assert advance(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, early).reason is Held.STALE


def test_another_lift_in_the_workout_is_not_the_main_lift() -> None:
    """Swapping the bench for a squat leaves no bench sets."""
    advanced = advance(
        FIVE_THREE_ONE,
        BENCH_AT_95,
        KG_PREFS,
        workout("62.5x5, 70x5, 80x8", lift=SQUAT, session=BENCH),
    )

    (verdict,) = advanced.verdicts
    assert verdict.held is Held.PARTIAL
    assert verdict.explanation == "0 of 3 main sets logged: bench press stays in week 1"


# The sets that count and how they are matched.


@pytest.mark.parametrize(
    "unrecorded", [LoggedSet(None, 5), LoggedSet(Weight(80, Unit.KG), None)], ids=["weight", "reps"]
)
def test_a_set_without_a_weight_or_without_reps_is_left_out(unrecorded: LoggedSet) -> None:
    done = replace(
        workout(""),
        exercises=(LoggedExercise(LiftSlug(BENCH), (*logged("62.5x5, 70x5"), unrecorded)),),
    )

    assert advance(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, done).reason is Held.PARTIAL


def test_the_sets_of_two_entries_of_the_main_lift_are_judged_together() -> None:
    entries = tuple(
        LoggedExercise(LiftSlug(BENCH), logged(sets)) for sets in ("62.5x5, 70x5", "80x8")
    )
    done = replace(workout(""), exercises=entries)

    advanced = advance(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, done)

    assert bench_results(advanced) == (complete(1, "80", 8, 5),)


@pytest.mark.parametrize(
    ("last", "held"), [("79.9x5", None), ("79.89x5", Held.OFF_PLAN), ("79.899x5", Held.OFF_PLAN)]
)
def test_a_weight_may_be_a_tenth_of_a_kilogram_below_its_prescription(
    last: str, held: Held | None
) -> None:
    assert judged(f"62.5x5, 70x5, {last}").reason is held


@pytest.mark.parametrize(("extra", "amrap"), [("80.1x4", "80.1"), ("80.11x4", "80")])
def test_a_weight_up_to_a_tenth_above_is_still_the_prescribed_one(extra: str, amrap: str) -> None:
    """The first attempt at the prescribed weight is taken, a heavier one is not."""
    (result,) = bench_results(judged(f"62.5x5, 70x5, {extra}, 80x6"))

    assert result.amrap is not None
    assert result.amrap.weight == Weight(amrap, Unit.KG)


def test_a_tie_between_heavier_sets_goes_to_the_earliest() -> None:
    (result,) = bench_results(judged("65x5, 67.5x5, 75x5, 77.5x5, 85x6, 90x5"))

    assert result.amrap == quote(3, "85", 6, 5)


def test_pounds_are_compared_as_the_kilograms_hevy_returns() -> None:
    state = new_state(dict.fromkeys(DAYS, 285), Unit.LB)
    done = workout("83.915x5, 97.522x5, 108.86x9", SQUAT)

    advanced = advance(FIVE_THREE_ONE, state, LB_PREFS, done)

    assert advanced.state.track(SQUAT).results == (complete(1, "108.86", 9, 5),)


def test_a_deload_is_complete_with_any_reps_and_leaves_no_result() -> None:
    state = at(BENCH_AT_95, BENCH, 1, 4)

    advanced = judged("37.5x5, 47.5x5, 57.5x1", state=state)

    assert [verdict.outcome for verdict in advanced.verdicts] == [Outcome.COMPLETE]
    assert (advanced.state.track(BENCH).cycle, bench_results(advanced)) == (2, ())


@pytest.mark.parametrize(
    ("reps", "result"),
    [
        (5, WeekResult(1, Outcome.COMPLETE)),
        (4, WeekResult(1, Outcome.COMPLETE_MISSED, missed=quote(3, "80", 4, 5))),
    ],
)
def test_a_judged_week_that_does_not_end_with_an_amrap_set_stores_none(
    reps: int, result: WeekResult
) -> None:
    (cycle,) = FIVE_THREE_ONE.tracks[0].stages
    first, *others = cycle.weeks
    fixed = replace(first, main=tuple(replace(one, amrap=False) for one in first.main))
    stages = (replace(cycle, weeks=(fixed, *others)),)
    tracks = tuple(replace(track, stages=stages) for track in FIVE_THREE_ONE.tracks)
    program = replace(FIVE_THREE_ONE, tracks=tracks)

    advanced = judged(f"62.5x5, 70x5, 80x{reps}", program)

    assert bench_results(advanced) == (result,)
    assert validate_state(program, advanced.state) == ()


# The other options of D17, D18 and D19.


def test_missed_reps_hold_the_track_where_the_program_says_so() -> None:
    program = with_completion(missed_reps_advance=False)

    advanced = judged("62.5x5, 70x5, 80x4", program)

    (verdict,) = advanced.verdicts
    assert (verdict.held, verdict.explanation) == (Held.MISSED_REPS, None)
    assert advanced.state is BENCH_AT_95
    assert judged("62.5x5, 70x5, 80x5", program).advanced


@pytest.mark.parametrize(
    ("lighter", "outcome"),
    [(Lighter.MISSED, Outcome.COMPLETE_MISSED), (Lighter.COMPLETE, Outcome.COMPLETE)],
)
def test_lighter_sets_can_advance_without_a_logged_set(lighter: Lighter, outcome: Outcome) -> None:
    program = with_completion(lighter=lighter)

    assert bench_results(judged("62.5x5, 70x5, 77.5x9", program)) == (WeekResult(1, outcome),)
    assert judged("62.5x5, 70x5", program).reason is Held.PARTIAL


def test_lighter_sets_that_are_a_miss_are_held_where_a_miss_repeats_the_session() -> None:
    program = with_completion(lighter=Lighter.MISSED, missed_reps_advance=False)

    advanced = judged("62.5x5, 70x5, 77.5x9", program)

    assert [verdict.held for verdict in advanced.verdicts] == [Held.MISSED_REPS]
    assert advanced.state is BENCH_AT_95
    deload = judged("20x5, 20x5, 20x5", program, state=at(BENCH_AT_95, BENCH, 1, 4))
    assert [verdict.outcome for verdict in deload.verdicts] == [Outcome.COMPLETE]


def test_a_deload_lighter_than_prescribed_is_complete_where_lighter_sets_advance() -> None:
    state = at(BENCH_AT_95, BENCH, 1, 4)

    for lighter in (Lighter.MISSED, Lighter.COMPLETE):
        advanced = judged("20x5, 20x5, 20x5", with_completion(lighter=lighter), state=state)
        assert [verdict.outcome for verdict in advanced.verdicts] == [Outcome.COMPLETE]
    assert judged("20x5, 20x5, 20x5", state=state).reason is Held.OFF_PLAN


@pytest.mark.parametrize(
    ("extra", "moves"),
    [
        ("", False),
        (", 47.5x10, 47.5x10, 47.5x10, 47.5x10", False),
        (", 47.5x10, 47.5x10, 47.5x10, 47.5x10, 45x10", False),
        (", 47.5x10, 47.5x10, 47.5x10, 47.5x10, 47.5x6", True),
    ],
    ids=["none", "one short", "one too light", "all"],
)
def test_supplemental_work_holds_the_track_only_where_the_program_requires_it(
    extra: str, moves: bool
) -> None:
    prefs = replace(KG_PREFS, supplemental="bbb_50")
    sets = f"62.5x5, 70x5, 80x8{extra}"

    required = judged(sets, with_completion(supplemental_required=True), prefs)

    assert required.advanced is moves
    assert required.reason is (None if moves else Held.PARTIAL)
    assert judged(sets, prefs=prefs).advanced


# Refusals.


def test_a_workout_without_a_time_zone_is_refused() -> None:
    naive = replace(workout("62.5x5, 70x5, 80x8"), started_at=datetime(2026, 3, 3, 18, 0))

    with pytest.raises(ValueError, match="started_at: needs a timezone"):
        advance(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, naive)


@pytest.mark.parametrize(
    ("wrong", "message"),
    [
        (
            LoggedSet(Weight(135, Unit.LB), 5),
            r"exercises.curl.sets.1.weight: is in kilograms, not 135 lb",
        ),
        (LoggedSet(Weight(60, Unit.KG), -1), r"exercises.curl.sets.1.reps: is zero or more"),
        (LoggedSet(80, 5), r"weight: is Weight, not int"),  # type: ignore[arg-type]
    ],
    ids=["pounds", "negative reps", "bare number"],
)
def test_a_workout_with_a_wrong_set_is_refused_whatever_routine_it_came_from(
    wrong: LoggedSet, message: str
) -> None:
    done = WorkoutResult(None, day(1), (LoggedExercise(LiftSlug("curl"), (wrong,)),))

    with pytest.raises(ValueError, match=message):
        advance(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, done)


@pytest.mark.parametrize(
    ("position", "value", "message"),
    [
        (0, replace(FIVE_THREE_ONE, tracks=()), "tracks: needs at least one"),
        (1, replace(BENCH_AT_95, revision=2), "revision: is not 1"),
        (1, replace(BENCH_AT_95, tracks=()), "tracks: needs exactly one entry"),
        (2, replace(KG_PREFS, tm_ratio=70), "tm_ratio: is not a ratio"),
        (2, LB_PREFS, "training maxes are in kg"),
        (3, None, "is WorkoutResult, not NoneType"),
    ],
    ids=["program", "revision", "state", "preferences", "unit", "no workout"],
)
def test_an_argument_with_a_problem_is_refused(position: int, value: Any, message: str) -> None:
    arguments: list[Any] = [FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, workout("62.5x5, 70x5, 80x8")]
    arguments[position] = value

    with pytest.raises(ValueError, match=message):
        advance(*arguments)


def test_a_line_that_would_not_be_ascii_is_refused() -> None:
    named = tuple(replace(track, name="Développé couché") for track in FIVE_THREE_ONE.tracks)

    with pytest.raises(ValueError, match="not plain ASCII"):
        judged("62.5x5", replace(FIVE_THREE_ONE, tracks=named))


# The matching rule against a second implementation that tries every choice.

WEIGHTS = st.sampled_from(["60", "62.5", "65", "70", "72.5", "77.5", "80", "82.5"])
SETS = st.lists(st.tuples(WEIGHTS, st.integers(0, 9)), max_size=8)


@settings(max_examples=100)
@given(SETS)
def test_the_match_is_the_best_of_every_choice_in_workout_order(
    sets: list[tuple[str, int]],
) -> None:
    prescribed = [Weight(amount, Unit.KG) for amount in ("62.5", "70", "80")]
    weights = [Weight(amount, Unit.KG) for amount, _ in sets]
    choices = [
        (-sum(weights[i] == one for i, one in zip(choice, prescribed, strict=True)), choice)
        for choice in combinations(range(len(sets)), 3)
        if all(weights[i] >= one for i, one in zip(choice, prescribed, strict=True))
    ]

    advanced = judged(", ".join(f"{amount}x{reps}" for amount, reps in sets))

    if not choices:
        assert advanced.reason is (Held.PARTIAL if len(sets) < 3 else Held.OFF_PLAN)
        return
    _, matched = min(choices)
    quotes = [quote(n, *sets[index], 5) for n, index in enumerate(matched, start=1)]
    missed = next((one for one in quotes if one.reps < 5), None)
    outcome = Outcome.COMPLETE_MISSED if missed else Outcome.COMPLETE
    assert bench_results(advanced) == (WeekResult(1, outcome, quotes[-1], missed),)


def test_only_normal_and_failure_sets_count() -> None:
    for kind in SetKind:
        done = workout(f"62.5x5, 70x5, 80x5 ({kind.value})")
        counts = kind in (SetKind.NORMAL, SetKind.FAILURE)
        assert advance(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, done).advanced is counts
