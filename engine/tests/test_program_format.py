"""A second program, shaped like GZCLP, written with the definition types alone.

It differs from 5/3/1 on purpose: several tracks in a session, one lift in two tracks, a
one-week cycle that adds weight every session, and failures that change the set scheme."""

from dataclasses import asdict, replace

import pytest

from ninety_engine.prefs import Plate, UserPrefs
from ninety_engine.program import (
    AddIncrements,
    CompletionRule,
    FromFirstStage,
    Keep,
    LiftSlug,
    Prescription,
    ProgramDefinition,
    Progression,
    Reestimate,
    ScaleTo,
    Session,
    SessionSlug,
    Stage,
    StageMove,
    Step,
    Track,
    TrackSlug,
    TrainingMaxRule,
    WarmupRule,
    Week,
)
from ninety_engine.validating import validate_prefs, validate_program
from ninety_engine.weights import Unit, Weight

SMALL = (Weight("2.5", Unit.KG), Weight(5, Unit.LB))
BIG = (Weight(5, Unit.KG), Weight(10, Unit.LB))
ADD = Step(AddIncrements(1))
HOLD = Step(Keep())
NEXT_SCHEME = Step(Keep(), StageMove.NEXT)


def scheme(sets: int, reps: int, on_failure: Step) -> Stage:
    main = (Prescription(100, reps, times=sets - 1), Prescription(100, reps, amrap=True))
    return Stage((Week(main),), Progression(complete=ADD, missed=on_failure, skipped=HOLD))


T1 = (
    scheme(5, 3, NEXT_SCHEME),
    scheme(6, 2, NEXT_SCHEME),
    scheme(10, 1, Step(ScaleTo(85), StageMove.FIRST)),
)
T2 = (
    scheme(3, 10, NEXT_SCHEME),
    scheme(3, 8, NEXT_SCHEME),
    scheme(3, 6, Step(FromFirstStage(3), StageMove.FIRST)),
)
# Weight goes up once the last set reaches 25 reps; short of that the session repeats.
T3 = (
    Stage(
        (Week((Prescription(100, 15, times=2), Prescription(100, 25, amrap=True))),),
        Progression(complete=ADD, missed=HOLD, skipped=HOLD),
    ),
)

DAYS = {
    "a1": (("squat", BIG, T1), ("bench_press", SMALL, T2), ("lat_pulldown", SMALL, T3)),
    "b1": (("overhead_press", SMALL, T1), ("deadlift", BIG, T2), ("row", SMALL, T3)),
    "a2": (("bench_press", SMALL, T1), ("squat", BIG, T2), ("lat_pulldown", SMALL, T3)),
    "b2": (("deadlift", BIG, T1), ("overhead_press", SMALL, T2), ("row", SMALL, T3)),
}
GZCLP = ProgramDefinition(
    slug="gzclp",
    revision=1,
    tracks=tuple(
        Track(TrackSlug(f"{day}_{lift}"), LiftSlug(lift), lift, increments, stages)
        for day, lifts in DAYS.items()
        for lift, increments, stages in lifts
    ),
    sessions=tuple(
        Session(
            SessionSlug(day), day.upper(), tuple(TrackSlug(f"{day}_{lift}") for lift, _, _ in lifts)
        )
        for day, lifts in DAYS.items()
    ),
    training_max=TrainingMaxRule(ratios=(100,), grid=()),
    completion=CompletionRule(),
    supplementals=("none",),
    warmup=WarmupRule.DEFAULT_OFF,
)


def test_a_program_with_tiers_and_stage_changes_is_a_valid_definition() -> None:
    assert validate_program(GZCLP) == ()


def test_one_lift_is_two_tracks_with_their_own_schemes() -> None:
    squats = [track for track in GZCLP.tracks if track.lift == "squat"]

    assert [track.slug for track in squats] == ["a1_squat", "a2_squat"]
    assert [len(track.stages[0].weeks[0].main) for track in squats] == [2, 2]
    assert [track.stages[0].weeks[0].main[0].times for track in squats] == [4, 2]


def test_a_stage_that_moves_past_the_last_stage_is_a_problem() -> None:
    squat = GZCLP.tracks[0]
    broken = replace(squat, stages=(*squat.stages[:2], scheme(10, 1, NEXT_SCHEME)))

    problems = validate_program(replace(GZCLP, tracks=(broken, *GZCLP.tracks[1:])))

    assert [problem.where for problem in problems] == [
        "tracks.a1_squat.stages.3.progression.missed"
    ]


def test_one_lift_twice_in_a_session_is_a_problem() -> None:
    a1, *others = GZCLP.sessions
    doubled = replace(a1, tracks=(*a1.tracks, TrackSlug("a2_squat")))
    a2 = replace(others[1], tracks=others[1].tracks[:1] + others[1].tracks[2:])

    problems = validate_program(replace(GZCLP, sessions=(doubled, others[0], a2, others[2])))

    assert [problem.where for problem in problems] == ["sessions.a1"]


def test_every_option_for_a_missed_cycle_is_a_value_of_the_same_field() -> None:
    squat = GZCLP.tracks[0]
    for change in (Keep(), ScaleTo(90), AddIncrements(-3), Reestimate(fallback_percent=90)):
        stage = scheme(10, 1, Step(change, StageMove.FIRST))
        option = replace(squat, stages=(*squat.stages[:2], stage))

        assert validate_program(replace(GZCLP, tracks=(option, *GZCLP.tracks[1:]))) == ()


def test_two_changes_with_the_same_fields_stay_two_rules_when_written_as_data() -> None:
    changes = (Keep(), AddIncrements(3), ScaleTo(90), Reestimate(90), FromFirstStage(3))

    assert len({change.kind for change in changes}) == len(changes)
    assert asdict(FromFirstStage(3)) != asdict(AddIncrements(3))


def problems_of(program: ProgramDefinition) -> list[str]:
    return [problem.where for problem in validate_program(program)]


def test_a_tolerance_in_pounds_is_a_problem() -> None:
    rule = CompletionRule(tolerance=Weight("0.1", Unit.LB))

    assert problems_of(replace(GZCLP, completion=rule)) == ["completion.tolerance"]


def test_a_tolerance_is_a_weight_and_never_a_bare_number() -> None:
    with pytest.raises(TypeError):
        CompletionRule(tolerance=Weight(0.1, Unit.KG))  # type: ignore[arg-type]


def test_a_revision_below_one_is_a_problem() -> None:
    assert problems_of(replace(GZCLP, revision=0)) == ["revision"]


def test_a_percentage_that_is_not_a_whole_number_is_a_problem() -> None:
    week = Week((Prescription(65.5, 5),))  # type: ignore[arg-type]
    squat = replace(GZCLP.tracks[0], stages=(replace(T1[0], weeks=(week,)), *T1[1:]))

    assert problems_of(replace(GZCLP, tracks=(squat, *GZCLP.tracks[1:]))) == [
        "tracks.a1_squat.stages.1.weeks.1.main.1.percent"
    ]


def test_a_program_that_always_warms_up_refuses_a_preference_that_turns_it_off() -> None:
    prefs = UserPrefs(
        bar=Weight(20, Unit.KG),
        plates=(Plate(Weight(10, Unit.KG)),),
        tm_ratio=100,
        supplemental="none",
        warmup=False,
    )

    assert validate_prefs(GZCLP, prefs) == ()
    always = validate_prefs(replace(GZCLP, warmup=WarmupRule.ALWAYS), prefs)
    assert [problem.where for problem in always] == ["warmup"]
