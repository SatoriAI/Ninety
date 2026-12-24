"""What a workout of Hevy is to the engine, one row of the mapping at a time."""

from typing import Any

import pytest
from ninety_engine.state import LoggedExercise, LoggedSet, SetKind
from ninety_engine.weights import Unit, Weight

from server.domain.workouts.mapping import as_result
from server.hevy import api
from server.tests.accounts import NOW

SESSIONS = {"routine-1": "bench_press"}
LIFTS = {"template-1": "bench_press", "template-2": "squat"}


def read(exercises: str, routine: str = '"routine-1"') -> api.Workout:
    answer = (
        f'{{"id": "workout-1", "title": "Squat", "routine_id": {routine},'
        f' "start_time": "{NOW.isoformat()}", "exercises": [{exercises}]}}'
    )
    return api.exactly(api.Workout)(answer.encode())


def exercise(template: str, sets: str, index: int = 0) -> str:
    return f'{{"index": {index}, "exercise_template_id": "{template}", "sets": [{sets}]}}'


def logged(fields: str) -> tuple[LoggedSet, ...]:
    [found] = as_result(read(exercise("template-1", f"{{{fields}}}")), SESSIONS, LIFTS).exercises
    return found.sets


@pytest.mark.parametrize(
    ("written", "kind"),
    [
        ('"type": "normal"', SetKind.NORMAL),
        ('"type": "failure"', SetKind.FAILURE),
        ('"type": "warmup"', SetKind.WARMUP),
        ('"type": "dropset"', SetKind.DROPSET),
        ('"type": "myo"', None),
        ('"type": "Normal"', None),
        ('"type": 7', None),
        ('"type": null', None),
        ('"index": 0', None),
    ],
)
def test_a_set_has_the_kind_of_its_type_and_is_left_out_without_a_known_one(
    written: str, kind: SetKind | None
) -> None:
    kinds = [one.kind for one in logged(f'{written}, "weight_kg": 80, "reps": 5')]
    assert kinds == ([] if kind is None else [kind])


@pytest.mark.parametrize(
    ("written", "weight"),
    [
        ("82.5", "82.5"),
        ("80", "80"),
        ("8e1", "80"),
        ("83.915", "83.915"),
        # A float would have made 80 of it.
        ("80.000000000000000000001", "80.000000000000000000001"),
        ("0", "0"),
        ("-0.0", "0"),
        ("null", None),
        ("-20", None),
        ("10000.5", None),
        ('"80"', None),
        ("true", None),
    ],
)
def test_a_weight_is_exact_in_kilograms_and_one_nobody_can_use_is_no_weight(
    written: str, weight: str | None
) -> None:
    [one] = logged(f'"type": "normal", "weight_kg": {written}, "reps": 5')
    assert one == LoggedSet(None if weight is None else Weight(weight, Unit.KG), 5)


@pytest.mark.parametrize(
    ("written", "reps"),
    [("5", 5), ("5.0", 5), ("0", 0), ("null", None), ("5.5", None), ("-1", None), ('"5"', None)],
)
def test_no_reps_at_all_stay_0_and_reps_nobody_can_use_are_no_reps(
    written: str, reps: int | None
) -> None:
    [one] = logged(f'"type": "normal", "weight_kg": 80, "reps": {written}')
    assert one == LoggedSet(Weight(80, Unit.KG), reps)


@pytest.mark.parametrize(
    ("routine", "session"),
    [('"routine-1"', "bench_press"), ('"routine-2"', None), ("null", None)],
)
def test_the_session_is_told_by_the_id_of_the_routine_and_never_by_a_title(
    routine: str, session: str | None
) -> None:
    result = as_result(read("", routine), SESSIONS, LIFTS)
    assert (result.session, result.started_at, result.exercises) == (session, NOW, ())


def test_every_set_of_a_lift_is_in_one_row_in_the_order_of_the_workout() -> None:
    def one(index: int, weight: int) -> str:
        return f'{{"index": {index}, "type": "normal", "weight_kg": {weight}, "reps": 5}}'

    result = as_result(
        read(
            ", ".join(
                [
                    exercise("template-1", one(0, 80), index=3),
                    exercise("template-9", one(0, 10), index=2),
                    exercise("template-2", one(0, 100), index=1),
                    exercise("template-1", f"{one(1, 70)}, {one(0, 60)}", index=0),
                ]
            )
        ),
        SESSIONS,
        LIFTS,
    )

    def row(lift: Any, *weights: int) -> LoggedExercise:
        return LoggedExercise(lift, tuple(LoggedSet(Weight(kg, Unit.KG), 5) for kg in weights))

    assert result.exercises == (row("bench_press", 60, 70, 80), row("squat", 100))
