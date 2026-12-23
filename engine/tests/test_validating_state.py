"""One broken value per check of a stored state."""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from ninety_engine.five_three_one import CYCLE, FIVE_THREE_ONE
from ninety_engine.program import Prescription, TrackSlug, Week
from ninety_engine.state import (
    Outcome,
    ProgramState,
    QuotedSet,
    TrackState,
    WeekResult,
    WorkoutResult,
)
from ninety_engine.validating import Problem, _type_problems, validate_state
from ninety_engine.weights import Explained, Unit, Weight


def quoted(position: int, reps: int, prescribed: int, weight: str = "80") -> QuotedSet:
    return QuotedSet(position, Weight(weight, Unit.KG), reps, prescribed)


TM = Explained(Weight(95, Unit.KG), "TM 95 kg, entered directly")
WEEK_1 = WeekResult(1, Outcome.COMPLETE, amrap=quoted(3, 7, 5))
WEEK_2 = WeekResult(2, Outcome.COMPLETE_MISSED, amrap=quoted(3, 2, 3), missed=quoted(3, 2, 3))
SKIPPED = WeekResult(3, Outcome.SKIPPED)
PRESS = TrackState(
    track=TrackSlug("overhead_press"),
    training_max=TM,
    cycle=2,
    stage=1,
    week=4,
    results=(WEEK_1, WEEK_2, SKIPPED),
    opened_at=datetime(2026, 3, 2, 18, 0, tzinfo=UTC),
    first_stage_tm=TM.weight,
)
OTHERS = tuple(
    replace(PRESS, track=track.slug, cycle=1, week=1, results=())
    for track in FIVE_THREE_ONE.tracks[1:]
)
STATE = ProgramState("531", 1, (PRESS, *OTHERS))


def problems(state: ProgramState) -> list[str]:
    return [problem.where for problem in validate_state(FIVE_THREE_ONE, state)]


def with_results(*results: WeekResult) -> ProgramState:
    press = replace(PRESS, week=len(results) + 1, results=results)
    return replace(STATE, tracks=(press, *OTHERS))


def test_a_state_with_lifts_in_different_weeks_has_no_problems_in_any_order() -> None:
    assert problems(STATE) == []
    assert problems(replace(STATE, tracks=STATE.tracks[::-1])) == []


def test_a_track_is_found_by_its_slug() -> None:
    assert STATE.track(TrackSlug("squat")) is OTHERS[-1]


def test_a_track_the_state_does_not_hold_is_a_value_error_with_its_name() -> None:
    with pytest.raises(ValueError, match="front_squat"):
        STATE.track(TrackSlug("front_squat"))


def test_a_state_of_another_program_or_revision_has_only_that_problem() -> None:
    assert problems(ProgramState("gzclp", 1, ())) == ["program"]
    assert problems(ProgramState("531", 2, ())) == ["revision"]


@pytest.mark.parametrize(
    "tracks",
    [
        OTHERS,
        (PRESS, *STATE.tracks),
        (*STATE.tracks, replace(PRESS, track=TrackSlug("front_squat"))),
    ],
    ids=["missing", "twice", "unknown"],
)
def test_a_state_has_one_entry_for_every_track(tracks: tuple[TrackState, ...]) -> None:
    assert problems(replace(STATE, tracks=tracks)) == ["tracks"]


POUNDS = Weight(200, Unit.LB)
ZERO = Weight(0, Unit.KG)


@pytest.mark.parametrize(
    ("press", "where"),
    [
        (replace(PRESS, training_max=Explained(POUNDS, "TM 200 lb")), "tracks"),
        (replace(PRESS, first_stage_tm=POUNDS), "tracks"),
        (
            replace(PRESS, training_max=Explained(ZERO, "TM 0 kg")),
            "tracks.overhead_press.training_max",
        ),
        (replace(PRESS, first_stage_tm=ZERO), "tracks.overhead_press.first_stage_tm"),
        (
            replace(PRESS, opened_at=datetime(2026, 3, 2)),
            "tracks.overhead_press.opened_at",
        ),
        (replace(PRESS, cycle=0), "tracks.overhead_press.cycle"),
        (replace(PRESS, stage=0), "tracks.overhead_press.stage"),
        (replace(PRESS, stage=2), "tracks.overhead_press.stage"),
        (replace(PRESS, week=0), "tracks.overhead_press.week"),
        (replace(PRESS, week=5), "tracks.overhead_press.week"),
        (replace(PRESS, week=3), "tracks.overhead_press.results"),
        (replace(PRESS, results=(WEEK_1, SKIPPED)), "tracks.overhead_press.results"),
        (replace(PRESS, results=(WEEK_2, WEEK_1, SKIPPED)), "tracks.overhead_press.results"),
        (replace(PRESS, week=True), "tracks.overhead_press.week"),
        (replace(PRESS, opened_at="2026-03-02"), "tracks.overhead_press.opened_at"),  # type: ignore[arg-type]
    ],
)
def test_a_track_out_of_range_for_its_definition_is_a_problem(
    press: TrackState, where: str
) -> None:
    assert problems(replace(STATE, tracks=(press, *OTHERS))) == [where]


def problems_in_a_cycle_of(weeks: tuple[Week, ...], press: TrackState) -> tuple[Problem, ...]:
    first, *others = FIVE_THREE_ONE.tracks
    track = replace(first, stages=(replace(CYCLE, weeks=weeks),))
    program = replace(FIVE_THREE_ONE, tracks=(track, *others))
    return validate_state(program, replace(STATE, tracks=(press, *OTHERS)))


def test_a_week_that_is_not_judged_leaves_no_result() -> None:
    loading, *_, deload = CYCLE.weeks
    press = replace(PRESS, week=2, results=())

    assert problems_in_a_cycle_of((deload, loading), press) == ()


def test_a_set_repeated_several_times_counts_as_that_many_main_sets() -> None:
    week = Week((Prescription(85, 3, times=4), Prescription(85, 3, amrap=True)))
    press = replace(PRESS, week=2, results=(replace(WEEK_1, amrap=quoted(5, 6, 3)),))

    assert problems_in_a_cycle_of((week, week), press) == ()


@pytest.mark.parametrize("outcome", Outcome)
def test_a_week_counted_by_hand_or_skipped_quotes_no_sets(outcome: Outcome) -> None:
    assert problems(with_results(WeekResult(1, outcome))) == []


def test_a_week_missed_by_weight_is_stored_without_sets_like_one_counted_by_hand() -> None:
    """D18 option (b): the sets were lighter than prescribed, so no set is short of its reps."""
    assert problems(with_results(WeekResult(1, Outcome.COMPLETE_MISSED))) == []


@pytest.mark.parametrize(
    ("result", "message"),
    [
        (replace(WEEK_1, outcome=Outcome.SKIPPED), "is skipped, so it quotes no sets"),
        (
            replace(WEEK_1, outcome=Outcome.COMPLETE_MISSED),
            "quotes a missed set exactly when reps were missed",
        ),
        (
            replace(WEEK_1, missed=quoted(1, 4, 5)),
            "quotes a missed set exactly when reps were missed",
        ),
        (
            replace(WEEK_1, outcome=Outcome.COMPLETE_MISSED, missed=quoted(1, 5, 5)),
            "quotes a missed set that has its reps",
        ),
        (
            WeekResult(1, Outcome.COMPLETE_MISSED, missed=quoted(1, 4, 5)),
            "quotes the AMRAP set exactly when the week ends with one",
        ),
        (
            replace(WEEK_1, amrap=quoted(2, 5, 5)),
            "quotes an AMRAP set that is not the last main set",
        ),
        (
            replace(WEEK_1, amrap=quoted(3, 4, 5)),
            "quotes an AMRAP set short of its reps and no missed set",
        ),
        (
            WeekResult(1, Outcome.COMPLETE_MISSED, amrap=quoted(3, 8, 5), missed=quoted(3, 3, 5)),
            "quotes one set twice with different values",
        ),
        (
            WeekResult(
                1, Outcome.COMPLETE_MISSED, amrap=quoted(3, 3, 5), missed=quoted(3, 3, 5, "100")
            ),
            "quotes one set twice with different values",
        ),
    ],
)
def test_a_result_that_disagrees_with_its_outcome_is_a_problem(
    result: WeekResult, message: str
) -> None:
    (problem,) = validate_state(FIVE_THREE_ONE, with_results(result))

    assert problem.where == "tracks.overhead_press.results.1"
    assert problem.message == message


@pytest.mark.parametrize(
    "missed",
    [
        quoted(0, 4, 5),
        quoted(4, 4, 5),
        quoted(1, 2, 3),
        quoted(1, -1, 5),
        QuotedSet(1, Weight(135, Unit.LB), 4, 5),
    ],
    ids=["before the first", "after the last", "other reps", "negative reps", "pounds"],
)
def test_a_quoted_set_is_a_main_set_of_its_week_in_kilograms(missed: QuotedSet) -> None:
    result = replace(WEEK_1, outcome=Outcome.COMPLETE_MISSED, missed=missed)
    (problem,) = validate_state(FIVE_THREE_ONE, with_results(result))

    assert problem.message.startswith("quotes a set that does not match")


def test_a_logged_weight_that_is_not_a_weight_is_a_problem() -> None:
    bare = replace(WEEK_1, amrap=QuotedSet(3, Decimal(80), 7, 5))  # type: ignore[arg-type]

    assert problems(with_results(bare)) == ["tracks.overhead_press.results.1.amrap.weight"]


@pytest.mark.parametrize(("session", "wrong"), [("squat", []), (None, []), (5, ["session"])])
def test_the_types_of_a_slug_that_may_be_none_are_checked(
    session: object, wrong: list[str]
) -> None:
    workout = WorkoutResult(session, PRESS.opened_at, ())  # type: ignore[arg-type]

    assert [problem.where for problem in _type_problems(workout, WorkoutResult)] == wrong
