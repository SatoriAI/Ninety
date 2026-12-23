"""`FIVE_THREE_ONE` against the tables of `docs/RULES-531.md`, section by section."""

import hashlib
from datetime import UTC, datetime

import pytest

from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.program import (
    AddIncrements,
    CompletionRule,
    Keep,
    Lighter,
    Prescription,
    ScaleTo,
    StageMove,
    Step,
    Track,
    TrackSlug,
    WarmupRule,
    Week,
)
from ninety_engine.state import Outcome, ProgramState, QuotedSet, TrackState, WeekResult
from ninety_engine.validating import validate_program
from ninety_engine.weights import Explained, Unit, Weight

LIFTS = ("overhead_press", "deadlift", "bench_press", "squat")
TRACKS: dict[str, Track] = {track.slug: track for track in FIVE_THREE_ONE.tracks}
LOADING_WEEKS = (1, 2, 3)


def week(number: int, lift: str = "bench_press") -> Week:
    (stage,) = TRACKS[lift].stages
    return stage.weeks[number - 1]


def sets_of(number: int, variant: str) -> tuple[Prescription, ...]:
    return next((s.sets for s in week(number).supplemental if s.variant == variant), ())


def test_the_definition_has_no_problems() -> None:
    assert validate_program(FIVE_THREE_ONE) == ()


# The digest of each published revision. A changed value needs a new revision and a new row.
PUBLISHED = {1: "1b82a38bf74487768318e974354695831275009dc213753ab3b3c59a31721e3b"}


def test_the_definition_is_the_one_published_under_its_revision() -> None:
    digest = hashlib.sha256(repr(FIVE_THREE_ONE).encode()).hexdigest()

    assert PUBLISHED[FIVE_THREE_ONE.revision] == digest


def test_the_days_are_press_deadlift_bench_squat_with_one_lift_each() -> None:
    assert tuple(session.tracks for session in FIVE_THREE_ONE.sessions) == tuple(
        (lift,) for lift in LIFTS
    )
    assert tuple(TRACKS[lift].lift for lift in LIFTS) == LIFTS
    assert [session.name for session in FIVE_THREE_ONE.sessions] == [
        "Overhead press",
        "Deadlift",
        "Bench press",
        "Squat",
    ]


@pytest.mark.parametrize("lift", LIFTS)
@pytest.mark.parametrize(
    ("number", "sets"),
    [
        (1, ((65, 5, False), (75, 5, False), (85, 5, True))),
        (2, ((70, 3, False), (80, 3, False), (90, 3, True))),
        (3, ((75, 5, False), (85, 3, False), (95, 1, True))),
        (4, ((40, 5, False), (50, 5, False), (60, 5, False))),
    ],
)
def test_the_main_sets_match_section_4(
    lift: str, number: int, sets: tuple[tuple[int, int, bool], ...]
) -> None:
    assert len(TRACKS[lift].stages[0].weeks) == 4
    assert week(number, lift).main == tuple(Prescription(*one) for one in sets)


def test_only_the_deload_week_is_left_out_of_progression() -> None:
    assert [week(number).judged for number in (1, 2, 3, 4)] == [True, True, True, False]


@pytest.mark.parametrize("number", LOADING_WEEKS)
def test_the_warm_up_is_40_50_60_percent_for_5_5_3(number: int) -> None:
    assert week(number).warmup == (Prescription(40, 5), Prescription(50, 5), Prescription(60, 3))


def test_the_deload_week_has_no_warm_up_and_no_supplemental_work() -> None:
    assert week(4).warmup == ()
    assert week(4).supplemental == ()


def test_no_supplemental_work_is_the_default_and_adds_no_sets() -> None:
    assert FIVE_THREE_ONE.supplementals == (
        "none",
        "bbb_50",
        "bbb_60",
        "bbb_70",
        "fsl",
        "fsl_amrap",
    )
    assert all(sets_of(number, "none") == () for number in LOADING_WEEKS)


@pytest.mark.parametrize("percent", [50, 60, 70])
@pytest.mark.parametrize("number", LOADING_WEEKS)
def test_bbb_is_five_sets_of_ten_at_the_same_percentage_every_week(
    percent: int, number: int
) -> None:
    assert sets_of(number, f"bbb_{percent}") == (Prescription(percent, 10, times=5),)


@pytest.mark.parametrize(("number", "percent"), [(1, 65), (2, 70), (3, 75)])
def test_fsl_uses_the_percentage_of_the_first_main_set(number: int, percent: int) -> None:
    assert week(number).main[0].percent == percent
    assert sets_of(number, "fsl") == (Prescription(percent, 5, times=5),)
    assert sets_of(number, "fsl_amrap") == (Prescription(percent, 5, amrap=True),)


def test_every_variant_a_week_offers_is_one_the_program_names() -> None:
    offered = {s.variant for number in LOADING_WEEKS for s in week(number).supplemental}
    assert offered | {"none"} == set(FIVE_THREE_ONE.supplementals)


@pytest.mark.parametrize(
    ("lift", "kg", "lb"),
    [
        ("overhead_press", "2.5", 5),
        ("bench_press", "2.5", 5),
        ("deadlift", "5", 10),
        ("squat", "5", 10),
    ],
)
def test_the_increments_match_section_6_1(lift: str, kg: str, lb: int) -> None:
    assert set(TRACKS[lift].increments) == {Weight(kg, Unit.KG), Weight(lb, Unit.LB)}


def test_progression_adds_one_increment_drops_ten_percent_or_holds() -> None:
    rule = TRACKS["squat"].stages[0].progression
    assert rule.complete == Step(AddIncrements(1), StageMove.STAY)
    assert rule.missed == Step(ScaleTo(90), StageMove.STAY)
    assert rule.skipped == Step(Keep(), StageMove.STAY)
    assert rule.missed_applies_at_once is False


def test_the_training_max_is_90_percent_by_default_on_a_half_kilo_or_one_pound_grid() -> None:
    rule = FIVE_THREE_ONE.training_max
    assert rule.ratios == (90, 85)
    assert set(rule.grid) == {Weight("0.5", Unit.KG), Weight(1, Unit.LB)}
    assert (rule.estimate_max_reps, rule.single_rep_is_tested) == (10, True)


def test_completion_follows_the_recommendations_of_section_8_3() -> None:
    assert FIVE_THREE_ONE.completion == CompletionRule(
        missed_reps_advance=True,
        lighter=Lighter.HOLD,
        supplemental_required=False,
        tolerance=Weight("0.1", Unit.KG),
    )


def test_the_warm_up_is_a_preference_that_starts_on() -> None:
    assert FIVE_THREE_ONE.warmup is WarmupRule.DEFAULT_ON


def test_a_state_can_hold_the_last_row_of_section_11_2() -> None:
    def kg(amount: str) -> Weight:
        return Weight(amount, Unit.KG)

    def track(
        slug: str, tm: str, line: str, cycle: int, week: int, *results: WeekResult
    ) -> TrackState:
        opened = datetime(2026, 1, 22, tzinfo=UTC)
        training_max = Explained(kg(tm), line)
        return TrackState(TrackSlug(slug), training_max, cycle, 1, week, results, opened, kg(tm))

    missed = QuotedSet(position=3, weight=kg("80"), reps=3, prescribed_reps=5)
    state = ProgramState(
        FIVE_THREE_ONE.slug,
        FIVE_THREE_ONE.revision,
        (
            track(
                "overhead_press",
                "62.5",
                "AMRAP 4 reps at 57.5 kg; cycle complete: TM 60 -> 62.5 kg",
                2,
                1,
            ),
            track(
                "deadlift",
                "160",
                "TM 160 kg, entered directly",
                1,
                2,
                WeekResult(1, Outcome.COMPLETE),
            ),
            track(
                "bench_press",
                "95",
                "TM 95 kg, entered directly",
                1,
                2,
                WeekResult(1, Outcome.COMPLETE_MISSED, amrap=missed, missed=missed),
            ),
            track(
                "squat",
                "125",
                "TM 125 kg, entered directly",
                1,
                3,
                WeekResult(1, Outcome.COMPLETE),
                WeekResult(2, Outcome.SKIPPED),
            ),
        ),
    )

    assert [(t.cycle, t.week) for t in state.tracks] == [(2, 1), (1, 2), (1, 2), (1, 3)]
    assert tuple(t.track for t in state.tracks) == LIFTS
    assert state.track(TrackSlug("squat")).results[1].outcome is Outcome.SKIPPED
    reordered = ProgramState(state.program, state.revision, state.tracks[::-1])
    assert reordered.track(TrackSlug("squat")) == state.track(TrackSlug("squat"))
