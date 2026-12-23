"""One broken value per check of a definition and of preferences."""

from dataclasses import replace
from decimal import Decimal

import pytest

from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.prefs import Plate, Rounding, UserPrefs, default_prefs
from ninety_engine.program import (
    AddIncrements,
    CompletionRule,
    FromFirstStage,
    Keep,
    Prescription,
    ProgramDefinition,
    Reestimate,
    ScaleTo,
    Stage,
    Step,
    Supplemental,
    TmChange,
    Track,
    TrackSlug,
    WarmupRule,
    Week,
)
from ninety_engine.validating import validate_prefs, validate_program
from ninety_engine.weights import Unit, Weight

PRESS, *OTHERS = FIVE_THREE_ONE.tracks
(CYCLE,) = PRESS.stages
MAIN = (Prescription(65, 5),)
PREFS = default_prefs(FIVE_THREE_ONE, Unit.KG)
RULE = FIVE_THREE_ONE.training_max
KG, LB = Weight(1, Unit.KG), Weight(1, Unit.LB)
MISSED = "tracks.overhead_press.stages.1.progression.missed"
WEEK = "tracks.overhead_press.stages.1.weeks.1"


def sizes(count: int) -> tuple[Plate, ...]:
    return tuple(Plate(Weight(number, Unit.KG)) for number in range(1, count + 1))


def problems(program: ProgramDefinition) -> list[str]:
    return [problem.where for problem in validate_program(program)]


def with_press(track: Track) -> ProgramDefinition:
    return replace(FIVE_THREE_ONE, tracks=(track, *OTHERS))


def with_stage(stage: Stage) -> ProgramDefinition:
    return with_press(replace(PRESS, stages=(stage,)))


def when_missed(change: TmChange) -> ProgramDefinition:
    progression = replace(CYCLE.progression, missed=Step(change))
    return with_stage(replace(CYCLE, progression=progression))


@pytest.mark.parametrize("ratios", [(), (0,), (101,), (90, 0)])
def test_ratios_are_whole_percentages_and_at_least_one(ratios: tuple[int, ...]) -> None:
    rule = replace(RULE, ratios=ratios)
    assert problems(replace(FIVE_THREE_ONE, training_max=rule)) == ["training_max.ratios"]


@pytest.mark.parametrize("grid", [(KG,), (KG, KG, LB), (KG, Weight(0, Unit.LB))])
def test_a_grid_is_empty_or_positive_in_each_unit(grid: tuple[Weight, ...]) -> None:
    rule = replace(RULE, grid=grid)
    assert problems(replace(FIVE_THREE_ONE, training_max=rule)) == ["training_max.grid"]


def test_an_estimate_from_fewer_than_two_reps_is_a_problem() -> None:
    rule = replace(RULE, estimate_max_reps=1)
    assert problems(replace(FIVE_THREE_ONE, training_max=rule)) == [
        "training_max.estimate_max_reps"
    ]


def test_a_program_offers_at_least_one_supplemental_variant_and_each_once() -> None:
    assert "supplementals" in problems(replace(FIVE_THREE_ONE, supplementals=()))
    twice = (*FIVE_THREE_ONE.supplementals, "fsl")
    assert problems(replace(FIVE_THREE_ONE, supplementals=twice)) == ["supplementals"]


def test_a_program_has_tracks_and_each_slug_once() -> None:
    assert "tracks" in problems(replace(FIVE_THREE_ONE, tracks=()))
    twice = replace(FIVE_THREE_ONE, tracks=(PRESS, *FIVE_THREE_ONE.tracks))
    assert "tracks" in problems(twice)


def test_a_program_has_sessions_and_each_slug_once() -> None:
    first, second, *rest = FIVE_THREE_ONE.sessions
    renamed = replace(second, slug=first.slug)
    assert problems(replace(FIVE_THREE_ONE, sessions=(first, renamed, *rest))) == ["sessions"]
    messages = [p.message for p in validate_program(replace(FIVE_THREE_ONE, sessions=()))]
    assert "needs at least one session, each slug once" in messages


def test_a_track_outside_every_session_is_a_problem() -> None:
    sessions = FIVE_THREE_ONE.sessions[1:]
    assert problems(replace(FIVE_THREE_ONE, sessions=sessions)) == ["sessions"]


@pytest.mark.parametrize("increments", [(), (KG,), (KG, LB, LB), (KG, Weight(0, Unit.LB))])
def test_increments_are_positive_in_each_unit(increments: tuple[Weight, ...]) -> None:
    where = "tracks.overhead_press.increments"
    assert problems(with_press(replace(PRESS, increments=increments))) == [where]


def test_a_track_without_a_stage_is_a_problem() -> None:
    assert problems(with_press(replace(PRESS, stages=()))) == ["tracks.overhead_press.stages"]


def test_a_stage_without_a_judged_week_is_a_problem() -> None:
    stage = replace(CYCLE, weeks=(Week(MAIN, judged=False),))
    assert problems(with_stage(stage)) == ["tracks.overhead_press.stages.1.weeks"]


@pytest.mark.parametrize(
    "week",
    [
        Week(()),
        Week((Prescription(0, 5),)),
        Week((Prescription(101, 5),)),
        Week((Prescription(65, 0),)),
        Week((Prescription(65, 5, times=0),)),
        Week(MAIN, warmup=(Prescription(40, 0),)),
        Week(MAIN, supplemental=(Supplemental("fsl", (Prescription(65, 0),)),)),
        Week(MAIN, supplemental=(Supplemental("widowmaker", MAIN),)),
        Week(MAIN, supplemental=(Supplemental("fsl", MAIN), Supplemental("fsl", MAIN))),
    ],
)
def test_a_week_with_sets_that_cannot_be_planned_is_a_problem(week: Week) -> None:
    assert problems(with_stage(replace(CYCLE, weeks=(week,)))) == [WEEK]


@pytest.mark.parametrize("name", ["complete", "missed", "skipped"])
@pytest.mark.parametrize(
    "change",
    [
        ScaleTo(0),
        ScaleTo(101),
        Reestimate(0),
        Reestimate(101),
        AddIncrements(0),
        FromFirstStage(0),
    ],
)
def test_a_training_max_change_out_of_range_is_a_problem(name: str, change: TmChange) -> None:
    step = Step(change)
    progression = {
        "complete": replace(CYCLE.progression, complete=step),
        "missed": replace(CYCLE.progression, missed=step),
        "skipped": replace(CYCLE.progression, skipped=step),
    }[name]
    assert problems(with_stage(replace(CYCLE, progression=progression))) == [
        f"tracks.overhead_press.stages.1.progression.{name}"
    ]


@pytest.mark.parametrize(
    ("program", "where"),
    [
        (None, ""),
        (replace(FIVE_THREE_ONE, revision=True), "revision"),
        (replace(FIVE_THREE_ONE, revision=1.0), "revision"),  # type: ignore[arg-type]
        (replace(FIVE_THREE_ONE, revision="1"), "revision"),  # type: ignore[arg-type]
        (replace(FIVE_THREE_ONE, tracks=None), "tracks"),  # type: ignore[arg-type]
        (replace(FIVE_THREE_ONE, warmup="always"), "warmup"),  # type: ignore[arg-type]
        (
            replace(FIVE_THREE_ONE, completion=CompletionRule(tolerance=Decimal("0.1"))),  # type: ignore[arg-type]
            "completion.tolerance",
        ),
        (
            with_stage(replace(CYCLE, weeks=(Week((Prescription(True, 5),)),))),
            f"{WEEK}.main.1.percent",
        ),
        (when_missed(ScaleTo("90")), f"{MISSED}.tm.percent"),  # type: ignore[arg-type]
        (when_missed(Keep(kind="scale_to")), f"{MISSED}.tm.kind"),  # type: ignore[arg-type]
        (with_press(replace(PRESS, slug=TrackSlug(7))), "tracks.1.slug"),  # type: ignore[arg-type]
    ],
)
def test_a_value_of_the_wrong_type_is_reported_and_not_raised(
    program: ProgramDefinition, where: str
) -> None:
    assert problems(program) == [where]


@pytest.mark.parametrize(
    ("prefs", "where"),
    [
        (replace(PREFS, bar=Weight(0, Unit.KG)), "bar"),
        (replace(PREFS, plates=()), "plates"),
        (replace(PREFS, bar=Weight("20.125", Unit.KG)), "bar"),
        (replace(PREFS, plates=(Plate(LB),)), "plates"),
        (replace(PREFS, plates=(Plate(Weight("1.125", Unit.KG)),)), "plates"),
        (replace(PREFS, plates=(Plate(Weight("100.01", Unit.KG)),)), "plates"),
        (replace(PREFS, plates=sizes(13)), "plates"),
        (replace(PREFS, plates=(Plate(Weight(0, Unit.KG)),)), "plates"),
        (replace(PREFS, plates=(Plate(KG), Plate(KG, pairs=2))), "plates"),
        (replace(PREFS, plates=(Plate(KG, pairs=0),)), "plates"),
        (replace(PREFS, tm_ratio=80), "tm_ratio"),
        (replace(PREFS, supplemental="widowmaker"), "supplemental"),
        (replace(PREFS, bar=20), "bar"),  # type: ignore[arg-type]
        (replace(PREFS, plates=(Plate(KG, pairs=True),)), "plates.1.pairs"),
        (replace(PREFS, rounding="down"), "rounding"),  # type: ignore[arg-type]
    ],
)
def test_preferences_that_cannot_be_planned_with_are_a_problem(
    prefs: UserPrefs, where: str
) -> None:
    assert [problem.where for problem in validate_prefs(FIVE_THREE_ONE, prefs)] == [where]


@pytest.mark.parametrize(
    "prefs",
    [
        replace(PREFS, bar=Weight("20.250", Unit.KG)),
        replace(PREFS, plates=(Plate(Weight("1.250", Unit.KG)), Plate(Weight(100, Unit.KG)))),
        replace(PREFS, plates=sizes(12)),
    ],
    ids=["bar", "plate", "sizes"],
)
def test_equipment_at_its_limits_has_no_problems(prefs: UserPrefs) -> None:
    assert validate_prefs(FIVE_THREE_ONE, prefs) == ()


@pytest.mark.parametrize(
    ("unit", "bar", "plates"),
    [
        (Unit.KG, 20, ("25", "20", "15", "10", "5", "2.5", "1.25")),
        (Unit.LB, 45, ("45", "35", "25", "10", "5", "2.5")),
    ],
)
def test_the_default_preferences_match_section_7_1_and_the_recommended_options(
    unit: Unit, bar: int, plates: tuple[str, ...]
) -> None:
    prefs = default_prefs(FIVE_THREE_ONE, unit)

    assert prefs == UserPrefs(
        bar=Weight(bar, unit),
        plates=tuple(Plate(Weight(plate, unit)) for plate in plates),
        tm_ratio=90,
        supplemental="none",
        warmup=True,
        rounding=Rounding.NEAREST_TIES_DOWN,
    )
    assert validate_prefs(FIVE_THREE_ONE, prefs) == ()


def test_the_warm_up_starts_off_only_where_the_program_says_so() -> None:
    def warmup(rule: WarmupRule) -> bool:
        return default_prefs(replace(FIVE_THREE_ONE, warmup=rule), Unit.KG).warmup

    assert [warmup(rule) for rule in WarmupRule] == [True, True, False]
