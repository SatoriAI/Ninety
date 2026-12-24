"""Sections 6, 8.4, 8.5 and 9.2: leaving a week and the training max that follows."""

from dataclasses import replace
from datetime import datetime
from typing import Any

import pytest
from test_plan_tables import BENCH, DAYS, OPENED, PRESS, SQUAT, at, exercises, with_track
from test_program_format import GZCLP
from workouts import (
    BENCH_AT_95,
    KG_PREFS,
    LB_PREFS,
    complete,
    day,
    new_state,
    quote,
    with_completion,
    with_progression,
    workout,
)

from ninety_engine.core import advance, count_anyway, plan, skip
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.plans import Verdict
from ninety_engine.prefs import default_prefs
from ninety_engine.program import (
    AddIncrements,
    FromFirstStage,
    Keep,
    Lighter,
    ProgramDefinition,
    Reestimate,
    ScaleTo,
    Stage,
    StageMove,
    Step,
    TmChange,
    Track,
    TrackSlug,
    TrainingMaxRule,
)
from ninety_engine.state import Outcome, ProgramState, QuotedSet, TrackState, WeekResult
from ninety_engine.validating import validate_state
from ninety_engine.weights import Explained, Unit, Weight

BY_HAND = Outcome.COMPLETE_MISSED


def missed(week: int, one: QuotedSet, amrap: QuotedSet | None = None) -> WeekResult:
    return WeekResult(week, Outcome.COMPLETE_MISSED, amrap=amrap or one, missed=one)


def in_deload(
    *results: WeekResult, tm: str | int = 95, unit: Unit = Unit.KG, track: TrackSlug = BENCH
) -> ProgramState:
    """A lift in week 4 with the results of its weeks 1 to 3."""
    weight = Weight(tm, unit)
    state = new_state(dict.fromkeys(DAYS, 95), unit)
    done = replace(
        state.track(track),
        training_max=Explained(weight, f"TM {weight}, entered directly"),
        first_stage_tm=weight,
        week=4,
        results=results,
    )
    return with_track(state, done)


def after_deload(
    state: ProgramState, program: ProgramDefinition = FIVE_THREE_ONE, track: TrackSlug = BENCH
) -> TrackState:
    """Skips week 4, which has no say in the progression."""
    unit = state.track(track).training_max.weight.unit
    advanced = skip(program, state, KG_PREFS if unit is Unit.KG else LB_PREFS, track, day(30))
    moved = advanced.state.track(track)
    assert (moved.cycle, moved.week, moved.results) == (2, 1, ())
    assert moved.first_stage_tm == moved.training_max.weight
    return moved


W1, W2, W3 = complete(1, "80", 8, 5), complete(2, "85", 5, 3), complete(3, "90", 3, 1)
BENCH_MISS = missed(2, quote(3, "85", 2, 3))
SQUAT_WEEKS = (complete(1, "108.862", 9, 5), complete(2, "115.666", 6, 3))
SQUAT_MISS = missed(3, quote(3, "122.47", 0, 1))
SKIPPED = WeekResult(2, Outcome.SKIPPED)


@pytest.mark.parametrize(
    ("results", "unit", "tm", "line", "first_set"),
    [
        (
            (W1, W2, W3),
            Unit.KG,
            "97.5",
            "AMRAP 3 reps at 90 kg; cycle complete: TM 95 -> 97.5 kg",
            "TM 97.5 kg x 65% = 63.375 -> 62.5 kg",
        ),
        (
            (*SQUAT_WEEKS, complete(3, "122.47", 2, 1)),
            Unit.LB,
            "295",
            "AMRAP 2 reps at 270 lb; cycle complete: TM 285 -> 295 lb",
            "TM 295 lb x 65% = 191.75 -> 190 lb",
        ),
        (
            (W1, BENCH_MISS, W3),
            Unit.KG,
            "85.5",
            "Missed: 2 of 3 reps at 85 kg; TM 95 x 90% = 85.5 kg",
            "TM 85.5 kg x 65% = 55.575 -> 55 kg",
        ),
        (
            (*SQUAT_WEEKS, SQUAT_MISS),
            Unit.LB,
            "256",
            "Missed: 0 of 1 reps at 270 lb; TM 285 x 90% = 256.5 -> 256 lb",
            "TM 256 lb x 65% = 166.4 -> 165 lb",
        ),
        (
            (W1, SKIPPED, W3),
            Unit.KG,
            "95",
            "Week 2 skipped: TM stays 95 kg",
            "TM 95 kg x 65% = 61.75 -> 62.5 kg",
        ),
    ],
    ids=["kg complete", "lb complete", "kg missed", "lb missed", "kg skipped"],
)
def test_the_cycles_of_section_11_1_give_their_training_max_and_line(
    results: tuple[WeekResult, ...], unit: Unit, tm: str, line: str, first_set: str
) -> None:
    track, before = (BENCH, 95) if unit is Unit.KG else (SQUAT, 285)
    state = in_deload(*results, tm=before, unit=unit, track=track)
    prefs = replace(KG_PREFS if unit is Unit.KG else LB_PREFS, warmup=False)

    advanced = skip(FIVE_THREE_ONE, state, prefs, track, day(30))

    assert advanced.state.track(track).training_max == Explained(Weight(tm, unit), line)
    assert advanced.verdicts == (Verdict(track, Outcome.SKIPPED, None, None),)
    ((exercise,),) = [routine.exercises for routine in advanced.plans]
    assert exercise.note[:3] == ("Cycle 2, week 1", line, first_set)


# D10: what a miss does.


@pytest.mark.parametrize(
    ("change", "bench", "bench_line", "squat", "squat_line"),
    [
        (
            Reestimate(90),
            "81.5",
            "e1RM 90.661 x 90% = 81.5949 -> TM 81.5 kg",
            "256",
            "TM 285 x 90% = 256.5 -> 256 lb",
        ),
        (
            ScaleTo(90),
            "85.5",
            "TM 95 x 90% = 85.5 kg",
            "256",
            "TM 285 x 90% = 256.5 -> 256 lb",
        ),
        (Keep(), "95", "TM stays 95 kg", "285", "TM stays 285 lb"),
        (
            AddIncrements(-3),
            "87.5",
            "TM 95 - 3 x 2.5 = 87.5 kg",
            "255",
            "TM 285 - 3 x 10 = 255 lb",
        ),
    ],
    ids=["a", "b", "c", "d"],
)
def test_the_two_misses_of_section_11_1_under_every_option(
    change: TmChange, bench: str, bench_line: str, squat: str, squat_line: str
) -> None:
    program = with_progression(missed=Step(change))
    squat_state = in_deload(*SQUAT_WEEKS, SQUAT_MISS, tm=285, unit=Unit.LB, track=SQUAT)

    assert after_deload(in_deload(W1, BENCH_MISS, W3), program).training_max == Explained(
        Weight(bench, Unit.KG), f"Missed: 2 of 3 reps at 85 kg; {bench_line}"
    )
    assert after_deload(squat_state, program, SQUAT).training_max == Explained(
        Weight(squat, Unit.LB), f"Missed: 0 of 1 reps at 270 lb; {squat_line}"
    )


FIRST_SET_MISSED = missed(1, quote(1, "62.5", 4, 5), quote(3, "80", 6, 5))
TWO_SETS_MISSED = missed(1, quote(1, "62.5", 4, 5), quote(3, "80", 3, 5))


@pytest.mark.parametrize(
    ("result", "cause"),
    [
        (FIRST_SET_MISSED, "Missed: 4 of 5 reps at 62.5 kg"),
        (TWO_SETS_MISSED, "Missed: 4 of 5 reps at 62.5 kg"),
        (missed(1, quote(3, "80", 0, 5)), "Missed: 0 of 5 reps at 80 kg"),
        (WeekResult(1, BY_HAND), "Missed in week 1 (counted by hand)"),
    ],
    ids=["first set", "first and last set", "no reps", "by hand"],
)
def test_a_re_estimate_falls_back_to_a_drop_where_it_is_undefined(
    result: WeekResult, cause: str
) -> None:
    program = with_progression(missed=Step(Reestimate(80)))

    # The later miss could be estimated, but only the first one of the cycle counts.
    tm = after_deload(in_deload(result, BENCH_MISS, W3), program).training_max

    assert tm == Explained(Weight(76, Unit.KG), f"{cause}; TM 95 x 80% = 76 kg")


@pytest.mark.parametrize(
    ("track", "unit", "tm", "one", "expected", "line"),
    [
        (
            BENCH,
            Unit.KG,
            95,
            quote(3, "84.998", 2, 5),
            "81.5",
            "Missed: 2 of 5 reps at 85 kg; e1RM 90.661 x 90% = 81.5949 -> TM 81.5 kg",
        ),
        (
            SQUAT,
            Unit.LB,
            285,
            quote(3, "108.862", 3, 5),
            "237",
            "Missed: 3 of 5 reps at 240 lb; e1RM 263.976 x 90% = 237.5784 -> TM 237 lb",
        ),
    ],
    ids=["kg with three decimals", "lb"],
)
def test_a_re_estimate_is_made_from_the_weight_its_line_quotes(
    track: TrackSlug, unit: Unit, tm: int, one: QuotedSet, expected: str, line: str
) -> None:
    program = with_progression(missed=Step(Reestimate(90)))
    state = in_deload(missed(1, one), W2, W3, tm=tm, unit=unit, track=track)

    after = after_deload(state, program, track).training_max

    assert after == Explained(Weight(expected, unit), line)


def test_a_re_estimate_uses_the_ratio_the_user_chose() -> None:
    program = with_progression(missed=Step(Reestimate(90)))
    prefs = replace(KG_PREFS, tm_ratio=85)
    state = in_deload(W1, BENCH_MISS, W3)

    for advanced in (
        skip(program, state, prefs, BENCH, day(30)),
        advance(program, state, prefs, workout("37.5x5, 47.5x5, 57.5x5", on=30)),
    ):
        assert advanced.state.track(BENCH).training_max == Explained(
            Weight(77, Unit.KG),
            "Missed: 2 of 3 reps at 85 kg; e1RM 90.661 x 85% = 77.06185 -> TM 77 kg",
        )


def test_a_cycle_can_add_more_than_one_increment() -> None:
    program = with_progression(complete=Step(AddIncrements(2)))

    assert after_deload(in_deload(W1, W2, W3), program).training_max == Explained(
        Weight(100, Unit.KG), "AMRAP 3 reps at 90 kg; cycle complete: TM 95 -> 100 kg"
    )


def test_a_re_estimate_never_raises_the_training_max() -> None:
    program = with_progression(missed=Step(Reestimate(90)))
    heavy = missed(1, quote(3, "100", 4, 5))

    assert after_deload(in_deload(heavy, W2, W3), program).training_max == Explained(
        Weight(95, Unit.KG), "Missed: 4 of 5 reps at 100 kg; re-estimate -> 101.5: TM stays 95 kg"
    )


def test_a_re_estimate_from_one_rep_follows_the_programs_rule_for_a_single() -> None:
    program = with_progression(missed=Step(Reestimate(90)))
    single = in_deload(W1, missed(2, quote(3, "85", 1, 3)), W3)
    formula = replace(
        program, training_max=replace(program.training_max, single_rep_is_tested=False)
    )

    tested = after_deload(single, program).training_max
    estimated = after_deload(single, formula).training_max

    assert (
        tested.explanation
        == "Missed: 1 of 3 reps at 85 kg; 1RM 85 x 90% = 76.5 -> TM 76.5 kg".replace("76.5 -> ", "")
    )
    assert estimated.explanation == (
        "Missed: 1 of 3 reps at 85 kg; e1RM 87.8305 x 90% = 79.04745 -> TM 79 kg"
    )


def test_a_re_estimate_from_more_reps_than_an_estimate_accepts_is_a_drop() -> None:
    program = with_progression(missed=Step(Reestimate(90)))
    limited = replace(program, training_max=replace(program.training_max, estimate_max_reps=3))
    state = in_deload(missed(1, quote(3, "80", 4, 5)), W2, W3)

    assert "e1RM 90.656" in after_deload(state, program).training_max.explanation
    assert after_deload(state, limited).training_max.weight == Weight("85.5", Unit.KG)


@pytest.mark.parametrize(
    ("change", "tm", "weight", "line"),
    [
        (
            ScaleTo(90),
            "0.5",
            "20",
            "Missed: 2 of 3 reps at 20 kg; TM 0.5 x 90% = 0.45 -> 0: TM stays 0.5 kg",
        ),
        (
            Reestimate(90),
            "0.5",
            "0.5",
            "Missed: 2 of 3 reps at 0.5 kg; re-estimate -> 0: TM stays 0.5 kg",
        ),
        (
            AddIncrements(-3),
            "7.5",
            "20",
            "Missed: 2 of 3 reps at 20 kg; TM 7.5 - 3 x 2.5 -> 0: TM stays 7.5 kg",
        ),
        (
            AddIncrements(-3),
            "5",
            "20",
            "Missed: 2 of 3 reps at 20 kg; TM 5 - 3 x 2.5 -> 0: TM stays 5 kg",
        ),
    ],
    ids=["drop", "re-estimate", "to zero", "below zero"],
)
def test_a_reduction_that_would_leave_nothing_leaves_the_training_max(
    change: TmChange, tm: str, weight: str, line: str
) -> None:
    state = in_deload(W1, missed(2, quote(3, weight, 2, 3)), W3, tm=tm)

    after = after_deload(state, with_progression(missed=Step(change))).training_max

    assert after == Explained(Weight(tm, Unit.KG), line)


def test_a_program_without_a_grid_drops_to_the_exact_product() -> None:
    program = replace(FIVE_THREE_ONE, training_max=TrainingMaxRule(ratios=(90,), grid=()))

    after = after_deload(in_deload(W1, BENCH_MISS, W3, tm="94.85"), program).training_max

    assert after.explanation == "Missed: 2 of 3 reps at 85 kg; TM 94.85 x 90% = 85.365 kg"


# Which result counts, and which set is quoted.


def test_a_miss_comes_before_a_skip_and_several_misses_are_one_drop() -> None:
    state = in_deload(missed(1, quote(2, "70", 4, 5), quote(3, "80", 5, 5)), SKIPPED, SQUAT_MISS)

    assert after_deload(state).training_max == Explained(
        Weight("85.5", Unit.KG), "Missed: 4 of 5 reps at 70 kg; TM 95 x 90% = 85.5 kg"
    )


def test_the_first_skipped_week_is_named() -> None:
    state = in_deload(W1, SKIPPED, WeekResult(3, Outcome.SKIPPED))

    assert after_deload(state).training_max.explanation == "Week 2 skipped: TM stays 95 kg"


@pytest.mark.parametrize(
    ("outcome", "lighter", "line"),
    [
        (Outcome.COMPLETE, Lighter.HOLD, "Cycle complete: TM 95 -> 97.5 kg"),
        (BY_HAND, Lighter.HOLD, "Missed in week 3 (counted by hand); TM 95 x 90% = 85.5 kg"),
        (BY_HAND, Lighter.MISSED, "Missed in week 3 (too light or by hand); TM 95 x 90% = 85.5 kg"),
    ],
)
def test_a_week_without_logged_sets_has_a_line_of_its_own(
    outcome: Outcome, lighter: Lighter, line: str
) -> None:
    state = in_deload(W1, W2, WeekResult(3, outcome))

    after = after_deload(state, with_completion(lighter=lighter))

    assert after.training_max.explanation == line


def test_a_skip_can_leave_the_increment_in_force() -> None:
    """D20 option (b)."""
    program = with_progression(skipped=Step(AddIncrements(1)))

    after = after_deload(in_deload(W1, SKIPPED, W3), program).training_max

    assert after == Explained(Weight("97.5", Unit.KG), "Week 2 skipped: TM 95 -> 97.5 kg")


# D11 option (b): the drop at the miss.

AT_ONCE = with_progression(missed_applies_at_once=True)
DROPPED = Explained(Weight("85.5", Unit.KG), "Missed: 4 of 5 reps at 80 kg; TM 95 x 90% = 85.5 kg")


def test_a_drop_at_once_plans_the_rest_of_the_cycle_and_happens_once() -> None:
    advanced = advance(AT_ONCE, BENCH_AT_95, KG_PREFS, workout("62.5x5, 70x5, 80x4"))
    bench = advanced.state.track(BENCH)

    assert (bench.week, bench.training_max, bench.first_stage_tm) == (2, DROPPED, DROPPED.weight)
    ((exercise,),) = [routine.exercises for routine in advanced.plans]
    assert exercise.note[-2] == "TM 85.5 kg x 90% = 76.95 -> 77.5 kg"

    state = count_anyway(AT_ONCE, advanced.state, KG_PREFS, BENCH, BY_HAND, day(2)).state
    for number in (3, 4):
        state = skip(AT_ONCE, state, KG_PREFS, BENCH, day(number)).state

    bench = state.track(BENCH)
    assert (bench.cycle, bench.week, bench.training_max) == (2, 1, DROPPED)


def test_without_a_miss_a_cycle_ends_the_same_way_when_drops_apply_at_once() -> None:
    for results in ((W1, W2, W3), (W1, SKIPPED, W3)):
        state = in_deload(*results)
        assert after_deload(state, AT_ONCE) == after_deload(state)


# A skip and a week counted by hand.


def test_a_skip_moves_one_lift_and_plans_only_its_routine() -> None:
    advanced = skip(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, BENCH, day(3))

    bench = advanced.state.track(BENCH)
    assert (bench.cycle, bench.week, bench.opened_at) == (1, 2, day(3))
    assert bench.results == (WeekResult(1, Outcome.SKIPPED),)
    assert bench.training_max == BENCH_AT_95.track(BENCH).training_max
    assert advanced.verdicts == (Verdict(BENCH, Outcome.SKIPPED, None, None),)
    assert [str(routine.session) for routine in advanced.plans] == [BENCH]
    assert [t for t in advanced.state.tracks if t.track != BENCH] == [
        t for t in BENCH_AT_95.tracks if t.track != BENCH
    ]


@pytest.mark.parametrize("outcome", [Outcome.COMPLETE, Outcome.COMPLETE_MISSED])
def test_a_week_counted_by_hand_stores_its_outcome_alone(outcome: Outcome) -> None:
    advanced = count_anyway(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, BENCH, outcome, day(1))

    bench = advanced.state.track(BENCH)
    assert (bench.week, bench.results, bench.opened_at) == (2, (WeekResult(1, outcome),), day(1))
    assert advanced.verdicts == (Verdict(BENCH, outcome, None, None),)
    late = advance(FIVE_THREE_ONE, advanced.state, KG_PREFS, workout("67.5x3, 75x3, 85x3"))
    assert late.state is advanced.state


def test_a_deload_counted_by_hand_cannot_be_missed() -> None:
    state = in_deload(W1, W2, W3)

    advanced = count_anyway(FIVE_THREE_ONE, state, KG_PREFS, BENCH, BY_HAND, day(30))

    assert advanced.verdicts == (Verdict(BENCH, Outcome.COMPLETE, None, None),)
    assert advanced.state.track(BENCH).training_max.weight == Weight("97.5", Unit.KG)


def test_a_skip_at_an_earlier_time_moves_the_track_and_does_not_open_it_earlier() -> None:
    done = workout("62.5x5, 70x5, 80x8", on=5)
    counted = advance(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, done).state

    bench = skip(FIVE_THREE_ONE, counted, KG_PREFS, BENCH, day(2)).state.track(BENCH)

    assert (bench.week, bench.opened_at) == (3, day(5))


def test_one_held_workout_is_counted_by_hand_once() -> None:
    held = advance(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, workout("62.5x5, 70x5"))
    arguments = (KG_PREFS, BENCH, Outcome.COMPLETE, day(1))

    counted = count_anyway(FIVE_THREE_ONE, held.state, *arguments).state

    assert (counted.track(BENCH).week, counted.track(BENCH).opened_at) == (2, day(1))
    for _ in range(3):
        with pytest.raises(ValueError, match="is stale and cannot be counted: bench_press"):
            count_anyway(FIVE_THREE_ONE, counted, *arguments)


def test_a_workout_older_than_one_already_counted_is_not_counted_by_hand() -> None:
    later = workout("62.5x5, 70x5, 80x8", on=3)
    state = advance(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, later).state

    for outcome in (Outcome.COMPLETE, Outcome.COMPLETE_MISSED):
        with pytest.raises(ValueError, match="is stale"):
            count_anyway(FIVE_THREE_ONE, state, KG_PREFS, BENCH, outcome, day(1))


@pytest.mark.parametrize("outcome", [Outcome.SKIPPED, "complete", None])
def test_only_a_complete_or_a_missed_week_can_be_counted_by_hand(outcome: Any) -> None:
    with pytest.raises(ValueError, match="complete or complete_missed"):
        count_anyway(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, BENCH, outcome, day(1))


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({0: replace(FIVE_THREE_ONE, sessions=())}, "sessions: needs"),
        ({1: replace(BENCH_AT_95, revision=2)}, "revision: is not 1"),
        # Leaving week 4 clears the results, so the state after it would look valid.
        ({1: in_deload(W1, W2)}, "results: needs one per judged week"),
        ({2: LB_PREFS}, "training maxes are in kg"),
        ({3: "front_squat"}, "has no track 'front_squat'"),
        ({4: datetime(2026, 3, 3)}, "at: needs a timezone"),
        ({4: "2026-03-03"}, "at: is datetime, not str"),
    ],
    ids=["program", "revision", "results", "unit", "track", "naive time", "text time"],
)
def test_a_move_by_hand_refuses_an_argument_with_a_problem(
    changes: dict[int, Any], message: str
) -> None:
    arguments: list[Any] = [FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, BENCH, day(1)]
    for position, value in changes.items():
        arguments[position] = value

    with pytest.raises(ValueError, match=message):
        skip(*arguments)
    arguments.insert(4, Outcome.COMPLETE)
    with pytest.raises(ValueError, match=message):
        count_anyway(*arguments)


# A program with stages.

A1_SQUAT, A1_BENCH = TrackSlug("a1_squat"), TrackSlug("a1_bench_press")
GZCLP_PREFS = default_prefs(GZCLP, Unit.KG)


def gzclp_at(tm: int) -> ProgramState:
    return new_state(dict.fromkeys((track.slug for track in GZCLP.tracks), tm), program=GZCLP)


def scheme(state: ProgramState, slug: TrackSlug) -> str:
    routine = next(r for r in plan(GZCLP, state, GZCLP_PREFS) if r.session == "a1")
    sets = next(one.sets for one in routine.exercises if one.track == slug)
    return f"{len(sets)}x{sets[0].reps} at {sets[0].load.weight}"


def trained(
    state: ProgramState, slug: TrackSlug, reps: int, on: int, program: ProgramDefinition = GZCLP
) -> ProgramState:
    """Every set of a track at its weight, the last with `reps`; the rest of the day is left."""
    routine = next(r for r in plan(program, state, GZCLP_PREFS) if r.session == "a1")
    planned = next(one for one in routine.exercises if one.track == slug)
    sets = [f"{one.load.weight.digits}x{one.reps}" for one in planned.sets[:-1]]
    sets.append(f"{planned.sets[-1].load.weight.digits}x{reps}")
    done = workout(", ".join(sets), lift=planned.lift, on=on, session="a1")
    advanced = advance(program, state, GZCLP_PREFS, done)
    assert [v.track for v in advanced.verdicts if v.outcome] == [slug]
    assert [routine.session for routine in advanced.plans] == ["a1"]
    assert validate_state(program, advanced.state) == ()
    return advanced.state


def test_a_program_with_stages_changes_its_scheme_on_a_miss_and_returns_to_the_first() -> None:
    state = gzclp_at(100)
    seen = []
    for on, reps in enumerate((5, 2, 1, 1, 0), start=1):
        state = trained(state, A1_SQUAT, reps, on)
        squat = state.track(A1_SQUAT)
        assert (squat.cycle, squat.week, squat.results) == (on + 1, 1, ())
        seen.append((squat.stage, scheme(state, A1_SQUAT), squat.training_max.explanation))

    assert seen == [
        (1, "5x3 at 105 kg", "AMRAP 5 reps at 100 kg; cycle complete: TM 100 -> 105 kg"),
        (2, "6x2 at 105 kg", "Missed: 2 of 3 reps at 105 kg; TM stays 105 kg"),
        (3, "10x1 at 105 kg", "Missed: 1 of 2 reps at 105 kg; TM stays 105 kg"),
        (3, "10x1 at 110 kg", "AMRAP 1 reps at 105 kg; cycle complete: TM 105 -> 110 kg"),
        (1, "5x3 at 92.5 kg", "Missed: 0 of 1 reps at 110 kg; TM 110 x 85% = 93.5 kg"),
    ]
    assert state.track(A1_SQUAT).first_stage_tm == Weight("93.5", Unit.KG)


def test_a_return_to_the_first_stage_counts_from_the_training_max_last_held_there() -> None:
    state = gzclp_at(60)
    for on, reps in enumerate((10, 9, 8, 7, 5), start=1):
        state = trained(state, A1_BENCH, reps, on)
        if on == 3:
            bench = state.track(A1_BENCH)
            assert (bench.training_max.weight, bench.first_stage_tm) == (
                Weight(65, Unit.KG),
                Weight("62.5", Unit.KG),
            )

    bench = state.track(A1_BENCH)
    assert (bench.stage, bench.first_stage_tm) == (1, Weight(70, Unit.KG))
    assert bench.training_max == Explained(
        Weight(70, Unit.KG), "Missed: 5 of 6 reps at 65 kg; first-stage TM 62.5 + 3 x 2.5 = 70 kg"
    )


@pytest.mark.parametrize("at_once", [False, True], ids=["D11 a", "D11 b"])
def test_a_weight_changed_on_the_way_out_of_the_first_stage_was_never_held_there(
    at_once: bool,
) -> None:
    squat = GZCLP.tracks[0]
    first: Stage = squat.stages[0]
    lighter = replace(
        first.progression, missed=Step(ScaleTo(90), StageMove.NEXT), missed_applies_at_once=at_once
    )
    changed: Track = replace(squat, stages=(replace(first, progression=lighter), *squat.stages[1:]))
    program = replace(GZCLP, tracks=(changed, *GZCLP.tracks[1:]))

    moved = trained(gzclp_at(100), A1_SQUAT, 2, 1, program).track(A1_SQUAT)

    assert (moved.stage, moved.training_max.weight) == (2, Weight(90, Unit.KG))
    assert moved.first_stage_tm == Weight(100, Unit.KG)


def test_a_change_from_the_first_stage_can_go_down_and_stops_above_zero() -> None:
    for count, line in (
        (-2, "first-stage TM 95 - 2 x 2.5 = 90 kg"),
        (-38, "first-stage TM 95 - 38 x 2.5 -> 0: TM stays 95 kg"),
    ):
        program = with_progression(missed=Step(FromFirstStage(count)))
        after = after_deload(in_deload(W1, BENCH_MISS, W3), program).training_max
        assert after.explanation == f"Missed: 2 of 3 reps at 85 kg; {line}"


def test_a_lift_in_week_4_still_uses_the_old_training_max() -> None:
    state = at(BENCH_AT_95, PRESS, 1, 3)

    advanced = skip(FIVE_THREE_ONE, state, KG_PREFS, PRESS, day(1))

    planned = exercises(advanced.state)[0]
    assert (planned.week, planned.training_max.weight) == (4, Weight(95, Unit.KG))
    assert advanced.state.track(PRESS).opened_at > OPENED
