"""Sections 3.2, 6.4 and 9.2: a training max changed by hand and a change of unit."""

from dataclasses import replace
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_advancing import Case, cases
from test_plan_tables import BENCH, DAYS, DEADLIFT, OPENED, PRESS, SQUAT, at, with_track
from test_program_format import GZCLP
from workouts import (
    BENCH_AT_95,
    KG_PREFS,
    LB_PREFS,
    complete,
    day,
    new_state,
    quote,
    with_progression,
    workout,
)

from ninety_engine.codec import from_json, to_json
from ninety_engine.core import (
    advance,
    change_unit,
    count_anyway,
    direct_training_max,
    initial_state,
    plan,
    set_training_max,
    skip,
    training_max_from_1rm,
)
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.plans import Held, Replan
from ninety_engine.prefs import Plate, default_prefs
from ninety_engine.program import TrackSlug, TrainingMaxRule
from ninety_engine.state import Outcome, ProgramState, TrackState, WeekResult
from ninety_engine.validating import validate_state
from ninety_engine.weights import Explained, Unit, Weight


def kg(amount: str | int) -> Weight:
    return Weight(amount, Unit.KG)


def lb(amount: str | int) -> Weight:
    return Weight(amount, Unit.LB)


def by_hand(state: ProgramState, tm: Weight | Explained) -> Replan:
    return set_training_max(FIVE_THREE_ONE, state, KG_PREFS, BENCH, tm)


def bench_with(state: ProgramState = BENCH_AT_95, **changes: Any) -> ProgramState:
    return with_track(state, replace(state.track(BENCH), **changes))


def lines(change: Replan) -> tuple[str, ...]:
    ((exercise,),) = [routine.exercises for routine in change.plans]
    return exercise.note


W1 = complete(1, "80", 8, 5)
MISS_2 = WeekResult(2, Outcome.COMPLETE_MISSED, quote(3, "85", 2, 3), quote(3, "85", 2, 3))
MISS_3 = WeekResult(3, Outcome.COMPLETE_MISSED, quote(3, "90", 0, 1), quote(3, "90", 0, 1))
SKIPPED = WeekResult(2, Outcome.SKIPPED)
IN_WEEK_3 = bench_with(week=3, results=(W1, MISS_2))


# A training max changed by hand.


def test_a_manual_change_takes_effect_in_week_1_with_its_line_in_the_note() -> None:
    changed = by_hand(BENCH_AT_95, kg(90))

    expected = Explained(kg(90), "Manual change: TM 95 -> 90 kg")
    assert changed.state == bench_with(training_max=expected, first_stage_tm=kg(90))
    assert lines(changed) == (
        "Cycle 1, week 1",
        "Manual change: TM 95 -> 90 kg",
        "TM 90 kg x 65% = 58.5 -> 57.5 kg",
        "TM 90 kg x 75% = 67.5 kg",
        "TM 90 kg x 85% = 76.5 -> 77.5 kg",
        "Last main set 5+ (AMRAP)",
    )


@pytest.mark.parametrize(
    ("entered", "line"),
    [
        (kg("92.37"), "Manual change: TM 95 -> 92.37 kg"),
        (kg("97.500"), "Manual change: TM 95 -> 97.5 kg"),
        (kg(95), "Manual change: TM 95 -> 95 kg"),
    ],
)
def test_a_training_max_changed_by_hand_is_kept_as_entered(entered: Weight, line: str) -> None:
    assert by_hand(BENCH_AT_95, entered).state.track(BENCH).training_max == Explained(entered, line)


@pytest.mark.parametrize(
    ("weight", "reps", "line"),
    [
        (kg(100), None, "1RM 100 kg x 90% = TM 90 kg"),
        (kg(90), 5, "90 kg x 5 reps: e1RM 104.985 kg x 90% = 94.4865 -> TM 94 kg"),
    ],
)
def test_a_change_from_a_new_1rm_or_rep_set_keeps_the_line_of_the_1rm(
    weight: Weight, reps: int | None, line: str
) -> None:
    tm = training_max_from_1rm(FIVE_THREE_ONE, KG_PREFS, weight, reps)

    changed = by_hand(BENCH_AT_95, tm)

    assert changed.state.track(BENCH).training_max == tm
    assert lines(changed)[1] == tm.explanation == line


def test_a_manual_change_in_the_middle_of_a_cycle_keeps_the_week_and_plans_it_again() -> None:
    changed = by_hand(IN_WEEK_3, kg(90))

    assert lines(changed) == (
        "Cycle 1, week 3",
        "TM 90 kg x 75% = 67.5 kg",
        "TM 90 kg x 85% = 76.5 -> 77.5 kg",
        "TM 90 kg x 95% = 85.5 -> 85 kg",
        "Last main set 1+ (AMRAP)",
    )


def test_a_manual_change_answers_every_earlier_miss_and_no_other_result() -> None:
    state = bench_with(week=4, results=(W1, MISS_2, MISS_3))
    skipped = bench_with(week=3, results=(W1, SKIPPED))

    assert by_hand(state, kg(90)).state.track(BENCH).results == (
        W1,
        WeekResult(2, Outcome.COMPLETE),
        WeekResult(3, Outcome.COMPLETE),
    )
    assert by_hand(skipped, kg(90)).state.track(BENCH).results == (W1, SKIPPED)


def after_the_cycle(state: ProgramState) -> Explained:
    while (bench := state.track(BENCH)).cycle == 1:
        arguments = (KG_PREFS, BENCH, Outcome.COMPLETE, day(bench.week))
        state = count_anyway(FIVE_THREE_ONE, state, *arguments).state
    return bench.training_max


def test_one_miss_is_not_corrected_twice() -> None:
    assert after_the_cycle(IN_WEEK_3).weight == kg("85.5")

    assert after_the_cycle(by_hand(IN_WEEK_3, kg(90)).state) == Explained(
        kg("92.5"), "Cycle complete: TM 90 -> 92.5 kg"
    )


def test_a_miss_after_the_manual_change_counts_against_the_new_training_max() -> None:
    state = by_hand(IN_WEEK_3, kg(90)).state
    state = advance(FIVE_THREE_ONE, state, KG_PREFS, workout("67.5x5, 77.5x3, 85x0", on=3)).state

    assert after_the_cycle(state) == Explained(
        kg(81), "Missed: 0 of 1 reps at 85 kg; TM 90 x 90% = 81 kg"
    )


def test_a_drop_at_once_can_follow_a_manual_change_in_the_same_cycle() -> None:
    """D11 option (b): the earlier miss is answered, so the next one is the first again."""
    program = with_progression(missed_applies_at_once=True)
    state = advance(program, BENCH_AT_95, KG_PREFS, workout("62.5x5, 70x5, 80x4")).state
    assert state.track(BENCH).training_max.weight == kg("85.5")
    state = set_training_max(program, state, KG_PREFS, BENCH, kg(90)).state

    state = advance(program, state, KG_PREFS, workout("62.5x3, 72.5x3, 80x2", on=2)).state

    assert state.track(BENCH).training_max == Explained(
        kg(81), "Missed: 2 of 3 reps at 80 kg; TM 90 x 90% = 81 kg"
    )


NOTHING: Any = None
T2_BENCH = TrackSlug("a1_bench_press")


def gzclp_in_stage(stage: int, unit: Unit = Unit.KG) -> ProgramState:
    """GZCLP with the bench of its first day at 100, last held at 62.5 in its first stage."""
    state = new_state(dict.fromkeys((track.slug for track in GZCLP.tracks), 100), unit, GZCLP)
    first = Weight("62.5" if stage > 1 else 100, unit)
    return with_track(state, replace(state.track(T2_BENCH), stage=stage, first_stage_tm=first))


@pytest.mark.parametrize(("stage", "first"), [(1, "90"), (2, "62.5"), (3, "62.5")])
def test_only_a_change_in_the_first_stage_changes_the_first_stage_training_max(
    stage: int, first: str
) -> None:
    prefs = default_prefs(GZCLP, Unit.KG)

    changed = set_training_max(GZCLP, gzclp_in_stage(stage), prefs, T2_BENCH, kg(90))

    bench = changed.state.track(T2_BENCH)
    assert (bench.stage, bench.training_max.weight) == (stage, kg(90))
    assert bench.first_stage_tm == kg(first)
    assert [routine.session for routine in changed.plans] == ["a1"]


@pytest.mark.parametrize("change", ["training max", "unit"])
def test_a_workout_counted_before_the_change_cannot_count_after_it(change: str) -> None:
    done = workout("62.5x5, 70x5, 80x8")
    state = advance(FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, done).state
    if change == "unit":
        prefs, changed = LB_PREFS, change_unit(FIVE_THREE_ONE, state, LB_PREFS)
    else:
        prefs, changed = KG_PREFS, by_hand(state, kg(60))

    again = advance(FIVE_THREE_ONE, changed.state, prefs, done)

    assert (again.state, again.reason) == (changed.state, Held.STALE)
    with pytest.raises(ValueError, match="is stale"):
        count_anyway(FIVE_THREE_ONE, changed.state, prefs, BENCH, Outcome.COMPLETE, done.started_at)


@pytest.mark.parametrize(
    ("tm", "message"),
    [
        (kg(0), "A training max is greater than 0"),
        (kg("94.375"), "at most 2 decimal places, not 94.375"),
        (Explained(kg("94.375"), "TM"), "bench_press has at most 2 decimal places, not 94.375"),
        (Explained(kg(0), "TM"), "bench_press.training_max: is above zero"),
        (lb(200), "bench_press is in lb, the user's unit is kg"),
        (Explained(lb(200), "TM"), "bench_press is in lb, the user's unit is kg"),
        (Explained(kg(90), "TM\n90"), "bench_press is not plain ASCII on one line"),
        (Explained(kg(90), "x" * 81), "bench_press has a line over 80 characters"),
        (90, "bench_press is a Weight or an Explained, not 90"),
        (None, "bench_press is a Weight or an Explained, not None"),
    ],
)
def test_a_training_max_that_cannot_be_used_is_refused(tm: Any, message: str) -> None:
    # In week 3, where the line of a training max is in no note.
    for state in (BENCH_AT_95, IN_WEEK_3):
        with pytest.raises(ValueError, match=message):
            by_hand(state, tm)


def test_a_line_of_80_characters_is_accepted() -> None:
    assert by_hand(BENCH_AT_95, Explained(kg(90), "x" * 80)).plans


def test_a_program_without_a_grid_takes_an_exact_product() -> None:
    rule = TrainingMaxRule(ratios=(90,), grid=())
    program = replace(FIVE_THREE_ONE, training_max=rule)
    tm = training_max_from_1rm(program, KG_PREFS, kg(90), 5)

    state = set_training_max(program, BENCH_AT_95, KG_PREFS, BENCH, tm).state

    assert state.track(BENCH).training_max.weight == kg("94.4865")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({0: replace(FIVE_THREE_ONE, sessions=())}, "sessions: needs"),
        (
            {0: replace(FIVE_THREE_ONE, training_max=NOTHING), 4: Explained(kg(90), "TM 90 kg")},
            "training_max: is TrainingMaxRule",
        ),
        ({1: replace(BENCH_AT_95, revision=2)}, "revision: is not 1"),
        # Not in the track that is changed, so that only a check of the state can tell.
        ({1: at(BENCH_AT_95, PRESS, 0, 1)}, "overhead_press.cycle: counts from 1"),
        ({2: replace(KG_PREFS, tm_ratio=80)}, "tm_ratio: is not"),
        ({2: LB_PREFS}, "The training maxes are in kg"),
        ({3: "front_squat"}, "has no track 'front_squat'"),
    ],
    ids=["program", "rule", "revision", "state", "prefs", "unit", "track"],
)
def test_a_manual_change_refuses_an_argument_with_a_problem(
    changes: dict[int, Any], message: str
) -> None:
    arguments: list[Any] = [FIVE_THREE_ONE, BENCH_AT_95, KG_PREFS, BENCH, kg(90)]
    for position, value in changes.items():
        arguments[position] = value

    with pytest.raises(ValueError, match=message):
        set_training_max(*arguments)


# A change of unit.


def test_a_change_of_unit_converts_every_lift_and_plans_all_four_routines() -> None:
    state = new_state({PRESS: 60, DEADLIFT: 160, BENCH: 95, SQUAT: 125})
    state = bench_with(state, week=3, results=(W1, MISS_2), opened_at=day(2))

    changed = change_unit(FIVE_THREE_ONE, state, LB_PREFS)

    def entry(slug: TrackSlug, tm: int, line: str) -> TrackState:
        before = state.track(slug)
        return replace(before, training_max=Explained(lb(tm), line), first_stage_tm=lb(tm))

    # 60 / 0.45359237 = 132.277, 160 is 352.739, 95 is 209.439 and 125 is 275.577.
    assert changed.state.tracks == (
        entry(PRESS, 132, "Unit change: TM 60 kg = 132.27 -> 132 lb"),
        entry(DEADLIFT, 352, "Unit change: TM 160 kg = 352.73 -> 352 lb"),
        entry(BENCH, 209, "Unit change: TM 95 kg = 209.43 -> 209 lb"),
        entry(SQUAT, 275, "Unit change: TM 125 kg = 275.57 -> 275 lb"),
    )
    assert changed.plans == plan(FIVE_THREE_ONE, changed.state, LB_PREFS)
    assert [str(routine.session) for routine in changed.plans] == list(DAYS)
    press, _, bench, _ = (routine.exercises[0].note for routine in changed.plans)
    assert press[:3] == (
        "Cycle 1, week 1",
        "Unit change: TM 60 kg = 132.27 -> 132 lb",
        "TM 132 lb x 65% = 85.8 -> 85 lb",
    )
    assert bench == (
        "Cycle 1, week 3",
        "TM 209 lb x 75% = 156.75 -> 155 lb",
        "TM 209 lb x 85% = 177.65 -> 180 lb",
        "TM 209 lb x 95% = 198.55 -> 200 lb",
        "Last main set 1+ (AMRAP)",
    )


def test_a_conversion_that_cuts_nothing_off_is_written_once() -> None:
    state = bench_with(
        training_max=Explained(kg("94.805"), "TM 94.805 kg"), first_stage_tm=kg("94.805")
    )

    bench = change_unit(FIVE_THREE_ONE, state, LB_PREFS).state.track(BENCH)

    assert bench.training_max == Explained(lb(209), "Unit change: TM 94.805 kg = 209 lb")


def test_after_a_change_of_unit_a_cycle_ends_in_the_new_unit() -> None:
    """The increment is the one the program has in pounds, and logged sets are quoted there."""
    results = (W1, complete(2, "85", 5, 3), complete(3, "90", 3, 1))
    done = change_unit(FIVE_THREE_ONE, bench_with(week=4, results=results), LB_PREFS).state
    missed = change_unit(
        FIVE_THREE_ONE, bench_with(week=4, results=(W1, MISS_2, results[2])), LB_PREFS
    ).state

    lines = [
        skip(FIVE_THREE_ONE, state, LB_PREFS, BENCH, day(9)).state.track(BENCH).training_max
        for state in (done, missed)
    ]

    # 90 kg is 198.416 lb and 85 kg is 187.393 lb.
    assert lines == [
        Explained(lb(214), "AMRAP 3 reps at 198.5 lb; cycle complete: TM 209 -> 214 lb"),
        Explained(lb(188), "Missed: 2 of 3 reps at 187.5 lb; TM 209 x 90% = 188.1 -> 188 lb"),
    ]


@pytest.mark.parametrize(("stage", "first"), [(1, 220), (2, 137), (3, 137)])
def test_the_first_stage_training_max_is_converted_with_the_same_grid(
    stage: int, first: int
) -> None:
    prefs = default_prefs(GZCLP, Unit.LB)

    changed = change_unit(GZCLP, gzclp_in_stage(stage), prefs)

    bench = changed.state.track(T2_BENCH)
    assert (bench.stage, bench.training_max.weight, bench.first_stage_tm) == (
        stage,
        lb(220),
        lb(first),
    )


def test_a_program_without_a_grid_converts_to_the_default_grid_of_the_new_unit() -> None:
    """D4 option (a)."""
    program = replace(FIVE_THREE_ONE, training_max=TrainingMaxRule(ratios=(90,), grid=()))
    exact = training_max_from_1rm(program, KG_PREFS, kg(90), 5)
    state = initial_state(program, dict.fromkeys(DAYS, exact), OPENED)

    pounds = change_unit(program, state, LB_PREFS).state
    kilograms = change_unit(program, pounds, KG_PREFS).state

    assert [one.track(BENCH).training_max.explanation for one in (pounds, kilograms)] == [
        "Unit change: TM 94.4865 kg = 208.3 -> 208 lb",
        "Unit change: TM 208 lb = 94.34 -> 94 kg",
    ]


def test_a_program_with_a_grid_converts_to_its_own() -> None:
    rule = replace(FIVE_THREE_ONE.training_max, grid=(kg("2.5"), lb(5)))
    program = replace(FIVE_THREE_ONE, training_max=rule)

    bench = change_unit(program, BENCH_AT_95, LB_PREFS).state.track(BENCH)

    assert bench.training_max == Explained(lb(205), "Unit change: TM 95 kg = 209.43 -> 205 lb")


@pytest.mark.parametrize(
    ("start", "there", "back"),
    [(kg(95), "209", "94.5"), (kg(100), "220", "99.5"), (lb(285), "129", "284")],
)
def test_a_change_of_unit_and_back_can_lose_a_step(start: Weight, there: str, back: str) -> None:
    prefs, other = (KG_PREFS, LB_PREFS) if start.unit is Unit.KG else (LB_PREFS, KG_PREFS)
    entered = dict.fromkeys(DAYS, direct_training_max(start))
    state = initial_state(FIVE_THREE_ONE, entered, OPENED)

    changed = change_unit(FIVE_THREE_ONE, state, other).state
    returned = change_unit(FIVE_THREE_ONE, changed, prefs).state

    assert changed.track(BENCH).training_max.weight == Weight(there, other.unit)
    assert returned.track(BENCH).training_max.weight == Weight(back, start.unit)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({0: replace(FIVE_THREE_ONE, sessions=())}, "sessions: needs"),
        ({0: replace(FIVE_THREE_ONE, training_max=NOTHING)}, "training_max: is TrainingMaxRule"),
        ({1: replace(BENCH_AT_95, revision=2)}, "revision: is not 1"),
        ({1: bench_with(first_stage_tm=lb(95))}, "has training maxes in two units"),
        ({1: bench_with(training_max=Explained(kg("0.45"), "TM"))}, "bench_press: .* too light"),
        ({2: KG_PREFS}, "95 kg is already in kg"),
        ({2: replace(LB_PREFS, tm_ratio=80)}, "tm_ratio: is not"),
        ({2: NOTHING}, "is UserPrefs, not NoneType"),
        ({2: replace(LB_PREFS, plates=(Plate(lb(5), pairs=2),))}, "limited number of plates"),
    ],
    ids=[
        "program",
        "rule",
        "revision",
        "two units",
        "too light",
        "same unit",
        "prefs",
        "no prefs",
        "plates",
    ],
)
def test_a_change_of_unit_refuses_an_argument_with_a_problem(
    changes: dict[int, Any], message: str
) -> None:
    arguments: list[Any] = [FIVE_THREE_ONE, BENCH_AT_95, LB_PREFS]
    for position, value in changes.items():
        arguments[position] = value

    with pytest.raises(ValueError, match=message):
        change_unit(*arguments)


def test_a_first_stage_training_max_too_light_for_the_new_unit_is_refused() -> None:
    state = gzclp_in_stage(2)
    light = replace(state.track(T2_BENCH), first_stage_tm=kg("0.45"))

    with pytest.raises(ValueError, match=r"a1_bench_press: A training max of 0\.45 kg"):
        change_unit(GZCLP, with_track(state, light), default_prefs(GZCLP, Unit.LB))


@pytest.mark.parametrize("week", [1, 2])
def test_a_line_too_long_for_a_note_is_refused_in_every_week(week: int) -> None:
    """Outside week 1 no note holds the line, so planning alone would let it through."""
    heavy = kg("1" * 30)
    results = () if week == 1 else (W1,)
    state = bench_with(
        training_max=Explained(heavy, "TM"), first_stage_tm=heavy, week=week, results=results
    )

    with pytest.raises(ValueError, match="bench_press has a line over 80 characters: Unit"):
        change_unit(FIVE_THREE_ONE, state, LB_PREFS)


# Properties, on both programs and at any position.


def position(track: TrackState) -> tuple[object, ...]:
    return track.track, track.cycle, track.stage, track.week, track.opened_at


def check(case: Case, changed: Replan, unit: Unit) -> None:
    """What holds after either change."""
    prefs = default_prefs(case.program, unit)
    assert validate_state(case.program, changed.state) == ()
    assert set(changed.plans) <= set(plan(case.program, changed.state, prefs))
    assert [position(one) for one in changed.state.tracks] == [
        position(one) for one in case.state.tracks
    ]
    for track in changed.state.tracks:
        assert track.training_max.weight.unit is track.first_stage_tm.unit is unit
        assert len(track.training_max.explanation) <= 80
        for result in track.results:
            for one in (result.amrap, result.missed):
                assert one is None or one.weight.unit is Unit.KG
    for routine in changed.plans:
        assert all(len(line) <= 80 for one in routine.exercises for line in one.note)
    assert from_json(Replan, to_json(changed)) == changed


@settings(max_examples=40, deadline=None)
@given(cases(), st.data())
def test_a_manual_change_plans_only_the_routine_of_its_track(
    case: Case, data: st.DataObject
) -> None:
    slug = data.draw(st.sampled_from([track.slug for track in case.program.tracks]))
    entered = Weight(data.draw(st.integers(1, 30_000)), case.unit).times("0.01")
    prefs = default_prefs(case.program, case.unit)

    changed = set_training_max(case.program, case.state, prefs, slug, entered)

    check(case, changed, case.unit)
    assert changed.state.track(slug).training_max.weight == entered
    assert not any(
        one.outcome is Outcome.COMPLETE_MISSED for one in changed.state.track(slug).results
    )
    for before, after in zip(case.state.tracks, changed.state.tracks, strict=True):
        assert (after is before) == (before.track != slug)
    (session,) = (one.slug for one in case.program.sessions if slug in one.tracks)
    before_all = plan(case.program, case.state, prefs)
    after_all = plan(case.program, changed.state, prefs)
    assert [routine.session for routine in changed.plans] == [session]
    differing = tuple(new for old, new in zip(before_all, after_all, strict=True) if new != old)
    assert differing in ((), changed.plans)


@settings(max_examples=40, deadline=None)
@given(cases())
def test_a_change_of_unit_changes_the_training_maxes_and_nothing_else(case: Case) -> None:
    unit = Unit.LB if case.unit is Unit.KG else Unit.KG
    prefs = default_prefs(case.program, unit)
    lightest = min(
        weight.in_kg()
        for track in case.state.tracks
        for weight in (track.training_max.weight, track.first_stage_tm)
    )
    if lightest < kg("0.5"):
        with pytest.raises(ValueError, match="too light to convert"):
            change_unit(case.program, case.state, prefs)
        return

    changed = change_unit(case.program, case.state, prefs)

    check(case, changed, unit)
    assert len(changed.plans) == len(case.program.sessions)
    for before, after in zip(case.state.tracks, changed.state.tracks, strict=True):
        assert after.results == before.results
        assert after.training_max.weight.in_kg() <= before.training_max.weight.in_kg()


@settings(max_examples=60, deadline=None)
@given(st.lists(st.integers(150, 50_000), min_size=4, max_size=4), st.sampled_from(Unit))
def test_a_change_of_unit_and_back_loses_less_than_one_step_of_each_grid(
    hundredths: list[int], unit: Unit
) -> None:
    prefs, other = (KG_PREFS, LB_PREFS) if unit is Unit.KG else (LB_PREFS, KG_PREFS)
    entered = {
        slug: direct_training_max(Weight(one, unit).times("0.01"))
        for slug, one in zip(DAYS, hundredths, strict=True)
    }
    state = initial_state(FIVE_THREE_ONE, entered, OPENED)

    there = change_unit(FIVE_THREE_ONE, state, other).state
    back = change_unit(FIVE_THREE_ONE, there, prefs).state

    for before, after in zip(state.tracks, back.tracks, strict=True):
        start, end = before.training_max.weight.in_kg(), after.training_max.weight.in_kg()
        assert end <= start < end + kg("0.5") + lb(1).in_kg()
