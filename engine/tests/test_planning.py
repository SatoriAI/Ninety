"""Notes, refusals, a second program and the properties of `plan` and `initial_state`."""

from dataclasses import replace
from datetime import datetime
from functools import lru_cache
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from test_plan_tables import BENCH, DAYS, OPENED, SQUAT, at, exercises, with_track
from test_program_format import GZCLP

from ninety_engine.core import direct_training_max, initial_state, plan, training_max_from_1rm
from ninety_engine.explaining import MOST_LINE_LENGTH
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.plans import ExercisePlan, SetRole
from ninety_engine.prefs import Plate, Rounding, UserPrefs, default_prefs
from ninety_engine.program import Prescription, ProgramDefinition, TrackSlug, TrainingMaxRule, Week
from ninety_engine.state import ProgramState
from ninety_engine.weights import Explained, Unit, Weight

KG_PREFS = default_prefs(FIVE_THREE_ONE, Unit.KG)
LB_PREFS = default_prefs(FIVE_THREE_ONE, Unit.LB)


def kg(amount: str | int) -> Weight:
    return Weight(amount, Unit.KG)


def everyone_at(tm: Explained) -> ProgramState:
    return initial_state(FIVE_THREE_ONE, dict.fromkeys(DAYS, tm), OPENED)


STATE = everyone_at(direct_training_max(kg(95)))


def bench(state: ProgramState, variant: str = "none") -> ExercisePlan:
    return exercises(state, variant)[DAYS.index(BENCH)]


# The initial state.


def test_a_new_user_starts_every_track_at_the_beginning_of_the_program() -> None:
    maxes = {
        slug: direct_training_max(kg(tm)) for slug, tm in zip(DAYS, (60, 160, 95, 125), strict=True)
    }

    state = initial_state(FIVE_THREE_ONE, dict(reversed(maxes.items())), OPENED)

    assert (state.program, state.revision) == ("531", FIVE_THREE_ONE.revision)
    assert [track.track for track in state.tracks] == list(DAYS)
    for track in state.tracks:
        assert track.training_max == maxes[track.track]
        assert track.first_stage_tm == maxes[track.track].weight
        assert (track.cycle, track.stage, track.week, track.results) == (1, 1, 1, ())
        assert track.opened_at == OPENED


@pytest.mark.parametrize(
    ("maxes", "message"),
    [
        ({SQUAT: None}, "No training max for squat"),
        ({"front_squat": direct_training_max(kg(95))}, "has no track front_squat"),
        ({SQUAT: direct_training_max(Weight(285, Unit.LB))}, "tracks: has training maxes in two"),
        ({SQUAT: Explained(kg(0), "TM 0 kg")}, "tracks.squat.training_max: is above zero"),
        ({SQUAT: Explained(kg("94.4865"), "TM 94.4865 kg")}, "squat has at most 2 decimal places"),
    ],
    ids=["missing", "unknown", "two units", "zero", "too fine"],
)
def test_a_new_user_needs_one_valid_training_max_per_track(
    maxes: dict[TrackSlug, Explained | None], message: str
) -> None:
    merged = {**dict.fromkeys(DAYS, direct_training_max(kg(95))), **maxes}
    given_maxes = {slug: tm for slug, tm in merged.items() if tm is not None}

    with pytest.raises(ValueError, match=message):
        initial_state(FIVE_THREE_ONE, given_maxes, OPENED)


def test_a_start_time_without_a_timezone_is_refused() -> None:
    maxes = dict.fromkeys(DAYS, direct_training_max(kg(95)))

    with pytest.raises(ValueError, match="opened_at: needs a timezone"):
        initial_state(FIVE_THREE_ONE, maxes, datetime(2026, 3, 2))


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ((None, {}, OPENED), "is ProgramDefinition, not NoneType"),
        ((FIVE_THREE_ONE, None, OPENED), "are a mapping"),
        ((FIVE_THREE_ONE, dict.fromkeys(DAYS), OPENED), "overhead_press is an Explained, not None"),
        ((FIVE_THREE_ONE, dict.fromkeys(DAYS, kg(95)), OPENED), "is an Explained, not Weight"),
        ((FIVE_THREE_ONE, dict.fromkeys((*DAYS, 5)), OPENED), "has no track 5"),
        (
            (FIVE_THREE_ONE, dict.fromkeys(DAYS, direct_training_max(kg(95))), "2026-03-02"),
            "opened_at: is datetime, not str",
        ),
    ],
    ids=["program", "no mapping", "no value", "bare weight", "slug", "time"],
)
def test_an_argument_of_another_type_is_refused_like_any_other(
    arguments: tuple[Any, Any, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        initial_state(*arguments)


def test_the_state_records_the_revision_of_its_definition() -> None:
    maxes = dict.fromkeys(DAYS, direct_training_max(kg(95)))

    assert initial_state(replace(FIVE_THREE_ONE, revision=7), maxes, OPENED).revision == 7


def test_a_program_without_a_grid_starts_from_an_exact_training_max() -> None:
    exact = replace(FIVE_THREE_ONE, training_max=TrainingMaxRule(ratios=(90,), grid=()))
    tm = training_max_from_1rm(exact, KG_PREFS, kg(90), 5)

    state = initial_state(exact, dict.fromkeys(DAYS, tm), OPENED)

    assert state.track(BENCH).training_max.weight == kg("94.4865")


@pytest.mark.parametrize(
    ("track", "weight", "reps", "note"),
    [
        (BENCH, kg(90), 5, "90 kg x 5 reps: e1RM 104.985 kg x 90% = 94.4865 -> TM 94 kg"),
        (SQUAT, Weight(317, Unit.LB), None, "1RM 317 lb x 90% = 285.3 -> TM 285 lb"),
        (
            SQUAT,
            Weight(275, Unit.LB),
            5,
            "275 lb x 5 reps: e1RM 320.7875 lb x 90% = 288.70875 -> TM 288 lb",
        ),
    ],
)
def test_the_first_note_tells_how_the_training_max_of_section_10_1_was_found(
    track: TrackSlug, weight: Weight, reps: int | None, note: str
) -> None:
    prefs = KG_PREFS if weight.unit is Unit.KG else LB_PREFS
    state = everyone_at(training_max_from_1rm(FIVE_THREE_ONE, prefs, weight, reps))

    assert exercises(state)[DAYS.index(track)].note[:2] == ("Cycle 1, week 1", note)


# The lines of the weights and the note.


@pytest.mark.parametrize(
    ("tm", "percent", "line"),
    [
        (100, 85, "TM 100 kg x 85% = 85 kg"),
        (95, 85, "TM 95 kg x 85% = 80.75 -> 80 kg"),
        (40, 40, "TM 40 kg x 40% = 16 -> 20 kg (bar)"),
        # Not in the table: exactly the bar, and rounded down to it from above.
        (50, 40, "TM 50 kg x 40% = 20 kg"),
        (42, 50, "TM 42 kg x 50% = 21 -> 20 kg"),
    ],
)
def test_a_weight_is_explained_as_section_9_1_writes_it(tm: int, percent: int, line: str) -> None:
    planned = bench(everyone_at(direct_training_max(kg(tm))))

    assert [s.load.explanation for s in planned.sets if s.percent == percent] == [line]


# Copied whole from section 9.3; the deload note is the same for every variant.
NOTES = {
    ("none", 1): """
Cycle 1, week 1
TM 95 kg, entered directly
TM 95 kg x 65% = 61.75 -> 62.5 kg
TM 95 kg x 75% = 71.25 -> 70 kg
TM 95 kg x 85% = 80.75 -> 80 kg
Last main set 5+ (AMRAP)
""",
    ("bbb_50", 1): """
Cycle 1, week 1
TM 95 kg, entered directly
TM 95 kg x 65% = 61.75 -> 62.5 kg
TM 95 kg x 75% = 71.25 -> 70 kg
TM 95 kg x 85% = 80.75 -> 80 kg
Last main set 5+ (AMRAP)
Then 5 x 10: TM 95 kg x 50% = 47.5 kg
""",
    ("bbb_60", 1): """
Cycle 1, week 1
TM 95 kg, entered directly
TM 95 kg x 65% = 61.75 -> 62.5 kg
TM 95 kg x 75% = 71.25 -> 70 kg
TM 95 kg x 85% = 80.75 -> 80 kg
Last main set 5+ (AMRAP)
Then 5 x 10: TM 95 kg x 60% = 57 -> 57.5 kg
""",
    ("bbb_70", 1): """
Cycle 1, week 1
TM 95 kg, entered directly
TM 95 kg x 65% = 61.75 -> 62.5 kg
TM 95 kg x 75% = 71.25 -> 70 kg
TM 95 kg x 85% = 80.75 -> 80 kg
Last main set 5+ (AMRAP)
Then 5 x 10: TM 95 kg x 70% = 66.5 -> 67.5 kg
""",
    ("fsl", 1): """
Cycle 1, week 1
TM 95 kg, entered directly
TM 95 kg x 65% = 61.75 -> 62.5 kg
TM 95 kg x 75% = 71.25 -> 70 kg
TM 95 kg x 85% = 80.75 -> 80 kg
Last main set 5+ (AMRAP)
Then 5 x 5: TM 95 kg x 65% = 61.75 -> 62.5 kg
""",
    ("fsl_amrap", 1): """
Cycle 1, week 1
TM 95 kg, entered directly
TM 95 kg x 65% = 61.75 -> 62.5 kg
TM 95 kg x 75% = 71.25 -> 70 kg
TM 95 kg x 85% = 80.75 -> 80 kg
Last main set 5+ (AMRAP)
Then 1 x 5+ (AMRAP): TM 95 kg x 65% = 61.75 -> 62.5 kg
""",
    ("fsl_amrap", 2): """
Cycle 1, week 2
TM 95 kg x 70% = 66.5 -> 67.5 kg
TM 95 kg x 80% = 76 -> 75 kg
TM 95 kg x 90% = 85.5 -> 85 kg
Last main set 3+ (AMRAP)
Then 1 x 5+ (AMRAP): TM 95 kg x 70% = 66.5 -> 67.5 kg
""",
    # Section 9.3 has no week 3; this one is section 10.2 written by its rules.
    ("none", 3): """
Cycle 1, week 3
TM 95 kg x 75% = 71.25 -> 70 kg
TM 95 kg x 85% = 80.75 -> 80 kg
TM 95 kg x 95% = 90.25 -> 90 kg
Last main set 1+ (AMRAP)
""",
    ("any", 4): """
Cycle 1, week 4
TM 95 kg x 40% = 38 -> 37.5 kg
TM 95 kg x 50% = 47.5 kg
TM 95 kg x 60% = 57 -> 57.5 kg
""",
}


@pytest.mark.parametrize(
    ("variant", "week", "note"),
    [
        (variant, week, note)
        for (shown, week), note in NOTES.items()
        for variant in (FIVE_THREE_ONE.supplementals if shown == "any" else (shown,))
    ],
)
def test_the_whole_note_is_the_one_section_9_3_shows(variant: str, week: int, note: str) -> None:
    planned = bench(at(STATE, BENCH, 1, week), variant)

    assert "\n".join(planned.note) == note.strip()


def test_a_supplemental_line_ends_with_the_line_its_sets_carry() -> None:
    planned = bench(at(STATE, BENCH, 3, 3), "fsl")

    *_, supplemental = planned.sets
    assert supplemental.role is SetRole.SUPPLEMENTAL
    assert planned.note[-1] == f"Then 5 x 5: {supplemental.load.explanation}"


def test_the_marker_is_only_for_an_amrap_set_that_ends_the_main_work() -> None:
    first, *others = FIVE_THREE_ONE.tracks
    week = Week((Prescription(85, 5, amrap=True), Prescription(65, 5)))
    stage = replace(first.stages[0], weeks=(week,))
    program = replace(FIVE_THREE_ONE, tracks=(replace(first, stages=(stage,)), *others))

    (press,) = plan(program, STATE, KG_PREFS)[0].exercises

    assert [planned.amrap for planned in press.sets] == [True, False]
    assert press.note == (
        "Cycle 1, week 1",
        "TM 95 kg, entered directly",
        "TM 95 kg x 85% = 80.75 -> 80 kg",
        "TM 95 kg x 65% = 61.75 -> 62.5 kg",
    )


# Every line of section 9.2, with the training max it gives.
TM_LINES = [
    ("95", "TM 95 kg, entered directly"),
    ("90", "1RM 100 kg x 90% = TM 90 kg"),
    ("94", "90 kg x 5 reps: e1RM 104.985 kg x 90% = 94.4865 -> TM 94 kg"),
    ("90", "Manual change: TM 95 -> 90 kg"),
    ("102.5", "AMRAP 3 reps at 95 kg; cycle complete: TM 100 -> 102.5 kg"),
    ("102.5", "Cycle complete: TM 100 -> 102.5 kg"),
    ("85.5", "Missed: 2 of 3 reps at 85 kg; TM 95 x 90% = 85.5 kg"),
    ("85.5", "Missed in week 2 (counted by hand); TM 95 x 90% = 85.5 kg"),
    ("85.5", "Missed in week 2 (too light or by hand); TM 95 x 90% = 85.5 kg"),
    ("0.5", "Missed: 2 of 3 reps at 20 kg; TM 0.5 x 90% = 0.45 -> 0: TM stays 0.5 kg"),
    ("0.5", "Missed: 2 of 3 reps at 0.5 kg; re-estimate -> 0: TM stays 0.5 kg"),
    ("95", "Week 2 skipped: TM stays 95 kg"),
    ("92.5", "100 kg x 1 reps: e1RM 103.33 kg x 90% = 92.997 -> TM 92.5 kg"),
    ("285", "1RM 317 lb x 90% = 285.3 -> TM 285 lb"),
    ("209", "Unit change: TM 95 kg = 209.43 -> 209 lb"),
    ("209", "Unit change: TM 94.805 kg = 209 lb"),
]


@pytest.mark.parametrize(("tm", "line"), TM_LINES)
def test_the_training_max_line_is_copied_as_it_was_written(tm: str, line: str) -> None:
    unit = Unit.LB if line.endswith("lb") else Unit.KG
    training_max = Explained(Weight(tm, unit), line)
    state = everyone_at(training_max)

    assert bench(state).note[1] == line
    for week in (1, 2, 3, 4):
        planned = bench(at(state, BENCH, 1, week))
        assert planned.training_max == training_max
        assert (line in planned.note) == (week == 1)


def with_line(state: ProgramState, line: str) -> ProgramState:
    bench_press = replace(state.track(BENCH), training_max=Explained(kg(95), line))
    return with_track(state, bench_press)


def test_a_line_of_exactly_80_characters_is_planned_and_a_longer_one_is_refused() -> None:
    line = "TM 95 kg".ljust(MOST_LINE_LENGTH, ".")
    assert bench(everyone_at(Explained(kg(95), line))).note[1] == line

    too_long = "bench_press has a line over 80 characters: TM 95 kg"
    with pytest.raises(ValueError, match=too_long):
        exercises(with_line(STATE, line + "."))
    maxes = {
        **dict.fromkeys(DAYS, direct_training_max(kg(95))),
        BENCH: Explained(kg(95), line + "."),
    }
    with pytest.raises(ValueError, match=too_long):
        initial_state(FIVE_THREE_ONE, maxes, OPENED)


@pytest.mark.parametrize("line", ["TM 95 kg\nentered", "TM 95 kg\r", "TM 95 kg \u2192 90 kg"])
def test_a_training_max_line_that_is_not_plain_ascii_on_one_line_is_refused(line: str) -> None:
    maxes = {**dict.fromkeys(DAYS, direct_training_max(kg(95))), BENCH: Explained(kg(95), line)}

    with pytest.raises(ValueError, match="bench_press is not plain ASCII on one line"):
        initial_state(FIVE_THREE_ONE, maxes, OPENED)
    for week in (1, 2):
        with pytest.raises(ValueError, match="bench_press is not plain ASCII on one line"):
            exercises(at(with_line(STATE, line), BENCH, 1, week))


def test_a_weight_line_that_does_not_fit_is_refused_and_never_cut() -> None:
    with pytest.raises(ValueError, match="over 80 characters: TM 1"):
        exercises(everyone_at(direct_training_max(kg("1" * 30))))


# Refusals.


def prefs_with(**changes: object) -> UserPrefs:
    return replace(KG_PREFS, **changes)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("program", "state", "prefs", "message"),
    [
        (replace(FIVE_THREE_ONE, revision=0), STATE, KG_PREFS, "revision: counts from 1"),
        (FIVE_THREE_ONE, STATE, prefs_with(supplemental="bbb"), "supplemental: is not a variant"),
        (FIVE_THREE_ONE, STATE, prefs_with(tm_ratio=80), "tm_ratio: is not a ratio"),
        (FIVE_THREE_ONE, replace(STATE, tracks=STATE.tracks[1:]), KG_PREFS, "tracks: needs exact"),
        (replace(FIVE_THREE_ONE, revision=2), STATE, KG_PREFS, "revision: is not 2"),
        (
            FIVE_THREE_ONE,
            STATE,
            prefs_with(plates=(Plate(kg("1.25"), pairs=2),)),
            "limited number of plates is not supported",
        ),
        (FIVE_THREE_ONE, STATE, LB_PREFS, "training maxes are in kg, the user's unit is lb"),
    ],
    ids=["program", "variant", "ratio", "state", "revision", "counted plates", "unit"],
)
def test_a_plan_is_refused_with_the_name_of_the_problem(
    program: ProgramDefinition, state: ProgramState, prefs: UserPrefs, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        plan(program, state, prefs)


def test_a_new_user_of_an_invalid_program_is_refused() -> None:
    maxes = dict.fromkeys(DAYS, direct_training_max(kg(95)))

    with pytest.raises(ValueError, match="supplementals: needs at least one variant"):
        initial_state(replace(FIVE_THREE_ONE, supplementals=()), maxes, OPENED)


# The second program.


def test_a_program_with_tiers_and_stages_is_planned_from_its_definition_alone() -> None:
    slugs = [track.slug for track in GZCLP.tracks]
    state = initial_state(GZCLP, dict.fromkeys(slugs, direct_training_max(kg(61))), OPENED)
    squat = replace(state.track(TrackSlug("a1_squat")), stage=2, cycle=4)

    days = plan(GZCLP, with_track(state, squat), default_prefs(GZCLP, Unit.KG))

    assert [day.session for day in days] == ["a1", "b1", "a2", "b2"]
    first, second, third = days[0].exercises
    assert [one.track for one in days[0].exercises] == [
        "a1_squat",
        "a1_bench_press",
        "a1_lat_pulldown",
    ]
    assert [one.lift for one in days[0].exercises] == ["squat", "bench_press", "lat_pulldown"]
    assert (first.stage, first.cycle, first.week) == (2, 4, 1)
    assert [(s.reps, s.amrap) for s in first.sets] == [(2, False)] * 5 + [(2, True)]
    assert [(s.reps, s.amrap) for s in second.sets] == [(10, False)] * 2 + [(10, True)]
    assert {s.role for s in third.sets} == {SetRole.MAIN}
    assert first.note == (
        "Cycle 4, week 1",
        "TM 61 kg, entered directly",
        *["TM 61 kg x 100% = 61 -> 60 kg"] * 6,
        "Last main set 2+ (AMRAP)",
    )


def test_a_later_stage_is_planned_on_its_own_training_max_and_not_on_the_first_stages() -> None:
    slugs = [track.slug for track in GZCLP.tracks]
    state = initial_state(GZCLP, dict.fromkeys(slugs, direct_training_max(kg(60))), OPENED)
    tier_two = state.track(TrackSlug("a1_bench_press"))
    moved = replace(
        tier_two, stage=3, training_max=direct_training_max(kg(75)), first_stage_tm=kg("62.5")
    )

    days = plan(GZCLP, with_track(state, moved), default_prefs(GZCLP, Unit.KG))

    planned = days[0].exercises[1]
    assert planned.track == "a1_bench_press"
    assert [(one.load.weight, one.load.explanation) for one in planned.sets] == [
        (kg(75), "TM 75 kg x 100% = 75 kg")
    ] * 3


# Properties.

HUNDREDTHS = st.integers(1, 40_000).map(lambda n: f"{n // 100}.{n % 100:02}")
PLATES = {
    Unit.KG: [("20", "10", "1.25"), ("1.25", "0.5"), ("7", "3")],
    Unit.LB: [("45", "10", "2.5"), ("25", "0.25"), ("9", "5.5")],
}


@st.composite
def preferences(draw: st.DrawFn) -> UserPrefs:
    unit = draw(st.sampled_from(Unit))
    plates = tuple(Plate(Weight(size, unit)) for size in draw(st.sampled_from(PLATES[unit])))
    return UserPrefs(
        bar=Weight(draw(st.sampled_from(["7.5", "20", "45"])), unit),
        plates=plates,
        tm_ratio=90,
        supplemental=draw(st.sampled_from(FIVE_THREE_ONE.supplementals)),
        warmup=draw(st.booleans()),
        rounding=draw(st.sampled_from(Rounding)),
    )


@st.composite
def states(draw: st.DrawFn, unit: Unit) -> ProgramState:
    maxes = {slug: direct_training_max(Weight(draw(HUNDREDTHS), unit)) for slug in DAYS}
    state = initial_state(FIVE_THREE_ONE, maxes, OPENED)
    for slug in DAYS:
        state = at(state, slug, draw(st.integers(1, 99)), draw(st.integers(1, 4)))
    return state


CASES = preferences().flatmap(lambda prefs: st.tuples(states(prefs.unit), st.just(prefs)))


@lru_cache
def loadable(pairs: tuple[int, ...]) -> frozenset[int]:
    """Every load of pairs up to 420, in hundredths, found by adding one pair at a time."""
    loads = [True] + [False] * 42_000
    for load in range(1, len(loads)):
        loads[load] = any(pair <= load and loads[load - pair] for pair in pairs)
    return frozenset(load for load, reached in enumerate(loads) if reached)


def hundredths(weight: Weight) -> int:
    return int(weight.times(100).digits)


@settings(max_examples=60)
@given(CASES)
def test_every_planned_load_can_be_put_on_the_bar_and_is_named_by_its_line(
    case: tuple[ProgramState, UserPrefs],
) -> None:
    state, prefs = case
    loads = loadable(tuple(hundredths(plate.weight.times(2)) for plate in prefs.plates))

    for day in plan(FIVE_THREE_ONE, state, prefs):
        for one in day.exercises:
            for planned in one.sets:
                assert hundredths(planned.load.weight - prefs.bar) in loads
                named = planned.load.explanation.removesuffix(" (bar)")
                assert named.endswith((f"= {planned.load.weight}", f"-> {planned.load.weight}"))
            assert all(len(line) <= MOST_LINE_LENGTH and line.isascii() for line in one.note)


@settings(max_examples=60)
@given(CASES, HUNDREDTHS)
def test_a_higher_training_max_never_plans_a_lower_load(
    case: tuple[ProgramState, UserPrefs], more: str
) -> None:
    state, prefs = case
    raised = replace(
        state,
        tracks=tuple(
            replace(track, training_max=direct_training_max(higher), first_stage_tm=higher)
            for track in state.tracks
            for higher in [track.training_max.weight + Weight(more, prefs.unit)]
        ),
    )

    for low, high in zip(loads_of(state, prefs), loads_of(raised, prefs), strict=True):
        assert low <= high


def loads_of(state: ProgramState, prefs: UserPrefs) -> list[Weight]:
    days = plan(FIVE_THREE_ONE, state, prefs)
    return [planned.load.weight for day in days for planned in day.exercises[0].sets]


@settings(max_examples=60)
@given(CASES, st.permutations(range(4)))
def test_a_plan_depends_on_its_arguments_alone_and_not_on_the_order_of_the_tracks(
    case: tuple[ProgramState, UserPrefs], order: list[int]
) -> None:
    state, prefs = case
    shuffled = replace(state, tracks=tuple(state.tracks[index] for index in order))

    assert plan(FIVE_THREE_ONE, state, prefs) == plan(FIVE_THREE_ONE, state, prefs)
    assert plan(FIVE_THREE_ONE, shuffled, prefs) == plan(FIVE_THREE_ONE, state, prefs)
