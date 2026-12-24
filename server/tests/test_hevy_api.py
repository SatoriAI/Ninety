import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from pydantic import SecretStr

from server.hevy.api import (
    HevyApi,
    HevyApiClient,
    NotUsable,
    RepRange,
    Workout,
    WorkoutSet,
    exactly,
)
from server.hevy.api_stub import HevyApiStub
from server.hevy.errors import HevyAccessRefused, HevyError, HevyUnavailable
from server.tests.hevy_server import Hevy
from server.tests.test_hevy_oauth import assert_nothing_of_hevys

ACCESS = SecretStr("marker-token")
CLIENT = HevyApiClient()
TIMES = {"created_at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-02T10:00:00Z"}

# The shapes developers.hevy.com documents, with made-up values.
TEMPLATE = {
    "id": "05293BCA",
    "title": "Bench Press (Barbell)",
    "type": "weight_reps",
    "primary_muscle_group": "chest",
    "secondary_muscle_groups": ["triceps"],
    "equipment": "barbell",
    "is_custom": False,
    "thumbnail_url": None,
}
FOLDER = {"id": 42, "index": 1, "title": "Push Pull", **TIMES}
ROUTINE_SET = {
    "index": 0,
    "type": "normal",
    "weight_kg": 102.5,
    "reps": 5,
    "rep_range": {"start": 5, "end": None},
    "distance_meters": None,
    "duration_seconds": None,
    "custom_metric": None,
}
ROUTINE_EXERCISE = {
    "index": 0,
    "title": "Bench Press (Barbell)",
    "rest_seconds": 90,
    "notes": "Elbows tucked",
    "pinned_notes": [{"id": "note-1", "content": "Elbows tucked", **TIMES}],
    "exercise_template_id": "05293BCA",
    "superset_id": None,
    "sets": [ROUTINE_SET],
}
ROUTINE = {
    "id": "routine-1",
    "title": "Upper Body",
    "folder_id": None,
    **TIMES,
    "exercises": [ROUTINE_EXERCISE],
}
WORKOUT = {
    "id": "workout-1",
    "title": "marker-title",
    "routine_id": "routine-1",
    "description": "marker-description",
    "start_time": "2026-12-03T18:00:00+01:00",
    "end_time": "2026-12-03T19:00:00+01:00",
    **TIMES,
    "media": [],
    "exercises": [
        {
            "index": 0,
            "title": "Bench Press (Barbell)",
            "notes": "marker-note",
            "pinned_notes": [],
            "exercise_template_id": "05293BCA",
            "superset_id": None,
            "sets": [
                {"index": 0, "type": "normal", "weight_kg": 142.88, "reps": 7, "rpe": 9.5},
                {"index": 1, "type": "failure", "weight_kg": None, "reps": None},
            ],
        }
    ],
}


READS: dict[str, Callable[[], object]] = {
    "exercise_templates": lambda: CLIENT.exercise_templates(ACCESS),
    "routine_folders": lambda: CLIENT.routine_folders(ACCESS),
    "routine_folder": lambda: CLIENT.routine_folder(ACCESS, "42"),
    "routines": lambda: CLIENT.routines(ACCESS),
    "workout": lambda: CLIENT.workout(ACCESS, "workout-1"),
    "newest_workouts": lambda: CLIENT.newest_workouts(ACCESS),
}


def test_every_method_of_the_client_sends_only_gets(hevy: Hevy) -> None:
    assert set(READS) == {name for name in vars(HevyApiClient) if not name.startswith("_")}
    for read in READS.values():
        with pytest.raises(HevyError):
            read()
    assert [(method, urlsplit(path).path) for method, path, _ in hevy.asked] == [
        ("GET", "/v1/exercise_templates"),
        ("GET", "/v1/routine_folders"),
        ("GET", "/v1/routine_folders/42"),
        ("GET", "/v1/routines"),
        ("GET", "/v1/workouts/workout-1"),
        ("GET", "/v1/workouts"),
    ]


def test_the_access_token_travels_in_the_authorization_header_only(hevy: Hevy) -> None:
    hevy.lists("routines", [])
    CLIENT.routines(ACCESS)
    [(_, path, headers)] = hevy.asked
    assert headers["Authorization"] == "Bearer marker-token"
    assert "marker" not in path


@pytest.mark.parametrize(
    ("read", "name", "item", "size"),
    [
        ("exercise_templates", "exercise_templates", TEMPLATE, "100"),
        ("routine_folders", "routine_folders", FOLDER, "10"),
        ("routines", "routines", ROUTINE, "10"),
    ],
)
def test_every_page_of_a_list_is_read_in_order(
    hevy: Hevy, read: str, name: str, item: dict[str, object], size: str
) -> None:
    def titled(title: str) -> dict[str, object]:
        return item | {"title": title}

    hevy.lists(name, [titled("a"), titled("b")], [titled("c")], [titled("d")])
    items: Any = READS[read]()
    assert [found.title for found in items] == ["a", "b", "c", "d"]
    asked = [parse_qs(urlsplit(path).query) for _, path, _ in hevy.asked]
    assert asked == [{"page": [page], "pageSize": [size]} for page in ("1", "2", "3")]


def test_an_account_without_routines_has_an_empty_list(hevy: Hevy) -> None:
    hevy.answer = lambda *_: (200, {"page": 1, "page_count": 0, "routines": []})
    assert CLIENT.routines(ACCESS) == []
    assert len(hevy.asked) == 1


def test_a_failure_on_a_later_page_does_not_give_half_a_list(hevy: Hevy) -> None:
    def second_page_fails(_: str, query: dict[str, list[str]]) -> tuple[int, object]:
        first = query["page"] == ["1"]
        return (200, {"page": 1, "page_count": 2, "routines": [ROUTINE]}) if first else (503, "")

    hevy.answer = second_page_fails
    with pytest.raises(HevyUnavailable):
        CLIENT.routines(ACCESS)


def test_a_list_without_an_end_is_given_up_after_200_pages_and_not_cut_short(hevy: Hevy) -> None:
    hevy.answer = lambda _, query: (
        200,
        {"page": int(query["page"][0]), "page_count": 10**6, "routines": []},
    )
    with pytest.raises(HevyError, match="more than 200 pages"):
        CLIENT.routines(ACCESS)
    assert len(hevy.asked) == 200


@pytest.mark.parametrize("answered", [[7], [1, 1], [1, 3]])
def test_a_page_that_was_not_asked_for_is_refused_and_not_added(
    hevy: Hevy, answered: list[int]
) -> None:
    pages = iter(answered)
    hevy.answer = lambda *_: (200, {"page": next(pages), "page_count": 3, "routines": [ROUTINE]})
    with pytest.raises(HevyError, match=f"another page than page {len(answered)}"):
        CLIENT.routines(ACCESS)


def test_a_routine_keeps_everything_the_copy_before_the_first_write_needs(hevy: Hevy) -> None:
    hevy.lists("routines", [ROUTINE])
    [routine] = CLIENT.routines(ACCESS)
    kept = routine.model_dump(mode="json")
    [exercise] = kept["exercises"]
    assert kept | {"exercises": None} == ROUTINE | {"exercises": None}
    # The notes' identifiers change with every update, and `notes` only repeats them.
    changed = {
        "pinned_notes": [{"content": "Elbows tucked"}],
        "sets": [ROUTINE_SET | {"weight_kg": "102.5"}],
    }
    expected = ROUTINE_EXERCISE | changed
    del expected["notes"]
    assert exercise == expected
    assert routine.exercises[0].sets[0].rep_range == RepRange(start=5, end=None)


def test_a_workout_keeps_what_judging_it_takes_and_nothing_else(hevy: Hevy) -> None:
    hevy.answer = lambda *_: (200, WORKOUT)
    workout = CLIENT.workout(ACCESS, "workout-1")
    assert workout is not None
    assert workout.model_dump() == {
        "id": "workout-1",
        "routine_id": "routine-1",
        "start_time": datetime(2026, 12, 3, 17, tzinfo=UTC),
        "exercises": (
            {
                "index": 0,
                "exercise_template_id": "05293BCA",
                "sets": (
                    {"index": 0, "type": "normal", "weight_kg": Decimal("142.88"), "reps": 7},
                    {"index": 1, "type": "failure", "weight_kg": None, "reps": None},
                ),
            },
        ),
    }


@pytest.mark.parametrize(
    "workout_id",
    ["", ".", "..", "a/b", "a%2Fb", "a?b", "a b", "a\n", "é", "a" * 65, "marker/../routines"],
)
def test_what_cannot_be_the_id_of_a_workout_is_not_put_in_a_path(
    hevy: Hevy, workout_id: str
) -> None:
    with pytest.raises(HevyError, match="cannot be the ID") as failure:
        CLIENT.workout(ACCESS, workout_id)
    assert_nothing_of_hevys(failure.value)
    assert hevy.asked == []


def test_the_newest_workouts_are_one_page_of_ten(hevy: Hevy) -> None:
    older = WORKOUT | {"id": "workout-0"}
    hevy.lists("workouts", [WORKOUT, older], [WORKOUT])
    assert [one.id for one in CLIENT.newest_workouts(ACCESS)] == ["workout-1", "workout-0"]
    assert [path for _, path, _ in hevy.asked] == ["/v1/workouts?page=1&pageSize=10"]
    hevy.answer = lambda *_: (200, {"page": 1, "page_count": 0, "workouts": []})
    assert CLIENT.newest_workouts(ACCESS) == []


def test_a_workout_of_the_list_in_another_shape_leaves_the_others(hevy: Hevy) -> None:
    without_a_zone = WORKOUT | {"id": "bad", "start_time": "2026-12-03T18:00:00"}
    hevy.lists("workouts", [without_a_zone, None, WORKOUT])
    assert [one.id for one in CLIENT.newest_workouts(ACCESS)] == ["workout-1"]


def test_a_uuid_is_the_id_of_a_workout(hevy: Hevy) -> None:
    hevy.answer = lambda *_: (404, "")
    workout_id = str(UUID(int=1))
    CLIENT.workout(ACCESS, workout_id)
    assert hevy.asked[0][1] == f"/v1/workouts/{workout_id}"


def with_numbers(record: dict[str, Any], numbers: dict[float, str]) -> str:
    """The record as JSON, with each placeholder written exactly like its text."""
    written = json.dumps(record)
    for placeholder, text in numbers.items():
        assert written.count(str(placeholder)) == 1
        written = written.replace(str(placeholder), text)
    return written


def logged(weight: str = "100", reps: str = "5") -> bytes:
    """A workout with the numbers in the second set of its first exercise. Which exercise Ninety
    tracks is not known here, so there is no other rule for one it does not."""
    good = {"index": 0, "type": "normal", "weight_kg": 100, "reps": 5}
    changed = {"index": 1, "type": "normal", "weight_kg": 10001.5, "reps": 10002.5}
    exercises = [
        {"index": 0, "exercise_template_id": "05293BCA", "sets": [good, changed]},
        {"index": 1, "exercise_template_id": "79D0BB3A", "sets": [good]},
    ]
    record = WORKOUT | {"exercises": exercises}
    return with_numbers(record, {10001.5: weight, 10002.5: reps}).encode()


def read_logged(hevy: Hevy, weight: str = "100", reps: str = "5") -> WorkoutSet:
    hevy.answer = lambda *_: (200, logged(weight, reps))
    workout = CLIENT.workout(ACCESS, "workout-1")
    assert workout is not None
    # The rest of the workout is there whatever the set holds.
    assert [len(exercise.sets) for exercise in workout.exercises] == [2, 1]
    good = WorkoutSet(index=0, type="normal", weight_kg=Decimal(100), reps=5)
    assert workout.exercises[0].sets[0] == workout.exercises[1].sets[0] == good
    return workout.exercises[0].sets[1]


@pytest.mark.parametrize(
    "written",
    [
        *("0", "102.5", "61.23", "102.05828325", "0.30000000000000004", "1E-7", "10000"),
        # A float would give 100.1 and 1234.5678901234568.
        *("100.10000000000000001", "1234.5678901234567891"),
    ],
)
def test_a_weight_is_exactly_what_hevy_wrote(hevy: Hevy, written: str) -> None:
    found = read_logged(hevy, weight=written)
    assert found.weight_kg == Decimal(written)
    assert isinstance(found.weight_kg, Decimal)


def test_a_weight_never_has_a_sign(hevy: Hevy) -> None:
    assert str(read_logged(hevy, weight="-0.0").weight_kg) == "0.0"


# Valid JSON that no set can be judged by, and that would be costly or impossible to hold.
OUT_OF_HAND = ["1e400", "1e999999999", "1e99999999999999999999", "1" * 5000, "1." + "1" * 5000]
NO_NUMBER = ["true", '"5"', "[]", "{}"]


@pytest.mark.parametrize("written", ["-1", "-22.5", "10000.5", "1e-51", *OUT_OF_HAND, *NO_NUMBER])
def test_a_weight_no_set_can_be_judged_by_is_marked_and_fails_nothing(
    hevy: Hevy, written: str
) -> None:
    found = read_logged(hevy, weight=written)
    assert (found.weight_kg, found.reps) == (NotUsable.NOT_USABLE, 5)


@pytest.mark.parametrize("written", ["0", "5", "5.0", "10000"])
def test_reps_are_whole_however_they_are_written(hevy: Hevy, written: str) -> None:
    found = read_logged(hevy, reps=written)
    assert found.reps == Decimal(written)
    assert type(found.reps) is int


@pytest.mark.parametrize("written", ["-1", "5.5", "10001", *OUT_OF_HAND, *NO_NUMBER])
def test_reps_no_set_can_be_judged_by_are_marked_and_fail_nothing(hevy: Hevy, written: str) -> None:
    found = read_logged(hevy, reps=written)
    assert (found.weight_kg, found.reps) == (Decimal(100), NotUsable.NOT_USABLE)


def test_a_value_that_is_missing_is_not_one_that_cannot_be_used(hevy: Hevy) -> None:
    found = read_logged(hevy, weight="null", reps="null")
    assert (found.weight_kg, found.reps) == (None, None)


@pytest.mark.parametrize("written", ["-1", *OUT_OF_HAND, *NO_NUMBER])
def test_what_a_workout_is_not_judged_by_can_hold_anything(hevy: Hevy, written: str) -> None:
    first = {"index": 0, "type": "normal", "custom_metric": 1.5, "distance_meters": 2.5}
    exercise = {"index": 0, "exercise_template_id": "05293BCA", "sets": [first]}
    record = WORKOUT | {"exercises": [exercise]}
    body = with_numbers(record, dict.fromkeys((1.5, 2.5), written))
    hevy.answer = lambda *_: (200, body.encode())
    workout = CLIENT.workout(ACCESS, "workout-1")
    assert workout is not None
    assert workout.exercises[0].sets == (WorkoutSet(index=0, type="normal"),)


NO_INDEX = "no index"
# What `index` says of three things that arrive as a, b, c, and the order they are kept in.
ORDERS = [
    ([0, 1, 2], "abc"),
    ([2, 0, 1], "bca"),
    ([10, -1, 9], "bca"),
    ([2.0, 1.0, 0], "cba"),
    # No order that gives each a place of its own: as they arrived.
    ([1, 0, 1], "abc"),
    ([2, 1, NO_INDEX], "abc"),
    ([2, 1, None], "abc"),
    ([2, 1, 0.5], "abc"),
    ([2, 1, "0"], "abc"),
    ([2, 1, False], "abc"),
    ([2, 1, 10**60], "abc"),
]


def placed(record: dict[str, object], index: object) -> dict[str, object]:
    return record if index == NO_INDEX else record | {"index": index}


@pytest.mark.parametrize(("indices", "order"), ORDERS)
def test_the_sets_of_a_workout_are_in_the_order_of_their_index(
    hevy: Hevy, indices: list[object], order: str
) -> None:
    sets = [placed({"type": name}, index) for name, index in zip("abc", indices, strict=True)]
    exercise = {"index": 0, "exercise_template_id": "05293BCA", "sets": sets}
    hevy.answer = lambda *_: (200, WORKOUT | {"exercises": [exercise]})
    workout = CLIENT.workout(ACCESS, "workout-1")
    assert workout is not None
    assert [found.type for found in workout.exercises[0].sets] == list(order)


@pytest.mark.parametrize(("indices", "order"), ORDERS)
def test_the_exercises_of_a_workout_are_in_the_order_of_their_index(
    hevy: Hevy, indices: list[object], order: str
) -> None:
    exercises = [
        placed({"exercise_template_id": name, "sets": []}, index)
        for name, index in zip("abc", indices, strict=True)
    ]
    hevy.answer = lambda *_: (200, WORKOUT | {"exercises": exercises})
    workout = CLIENT.workout(ACCESS, "workout-1")
    assert workout is not None
    assert [found.exercise_template_id for found in workout.exercises] == list(order)


@pytest.mark.parametrize("sent", [{}, {"type": None}, {"type": 1}, {"type": ["normal"]}])
def test_a_set_without_a_usable_type_is_marked_and_fails_nothing(
    hevy: Hevy, sent: dict[str, object]
) -> None:
    sets = [{"index": 0, "weight_kg": 100, "reps": 5} | sent, {"index": 1, "type": "normal"}]
    exercise = {"index": 0, "exercise_template_id": "05293BCA", "sets": sets}
    hevy.answer = lambda *_: (200, WORKOUT | {"exercises": [exercise]})
    workout = CLIENT.workout(ACCESS, "workout-1")
    assert workout is not None
    first, second = workout.exercises[0].sets
    assert (first.type, first.weight_kg, first.reps) == (NotUsable.NOT_USABLE, Decimal(100), 5)
    assert second.type == "normal"


def test_what_is_not_usable_is_never_written_as_a_number(hevy: Hevy) -> None:
    mark = NotUsable.NOT_USABLE
    found = read_logged(hevy, weight="-20", reps="5.5").model_copy(
        update={"index": mark, "type": mark}
    )
    written = json.loads(found.model_dump_json())
    assert written == dict.fromkeys(("index", "type", "weight_kg", "reps"), "not_usable")
    # Nor does it pass for one: 0 reps would be a failed attempt.
    assert not isinstance(mark, int | float | Decimal | str)


FIGURES_OF_A_SET = ("index", "weight_kg", "reps", "distance_meters", "duration_seconds")
SENT = ["-22.5", "7.5", "0", "-0.0", "5.0", "123456789012345", "100.10000000000000001", "1e49"]


def routine_with(written: str) -> bytes:
    """A routine that has this number wherever it can have one."""
    placeholders = iter(range(20))
    numbers: dict[float, str] = {}

    def number() -> float:
        placeholder = 777000.5 + next(placeholders)
        numbers[placeholder] = written
        return placeholder

    changed = {name: number() for name in (*FIGURES_OF_A_SET, "custom_metric")}
    limits = {"start": number(), "end": number()}
    exercise = {name: number() for name in ("index", "rest_seconds", "superset_id")}
    sets = [ROUTINE_SET | changed | {"rep_range": limits}]
    record = ROUTINE | {
        "exercises": [ROUTINE_EXERCISE | exercise | {"sets": sets}],
    }
    return with_numbers({"page": 1, "page_count": 1, "routines": [record]}, numbers).encode()


@pytest.mark.parametrize("written", SENT)
def test_a_routine_keeps_every_number_as_hevy_sent_it(hevy: Hevy, written: str) -> None:
    hevy.answer = lambda *_: (200, routine_with(written))
    [routine] = CLIENT.routines(ACCESS)
    [exercise] = routine.exercises
    [found] = exercise.sets
    assert found.rep_range is not None
    kept = [
        *(getattr(found, name) for name in (*FIGURES_OF_A_SET, "custom_metric")),
        *(found.rep_range.start, found.rep_range.end),
        *(exercise.index, exercise.rest_seconds, exercise.superset_id),
    ]
    sent = json.loads(written, parse_float=Decimal)
    assert [str(figure) for figure in kept] == [str(sent)] * 11
    assert {type(figure) for figure in kept} == {type(sent)}


@pytest.mark.parametrize(
    "written", ["1" * 51, "1e50", "1e-51", "1." + "1" * 50, *OUT_OF_HAND, *NO_NUMBER]
)
def test_a_routine_with_a_number_that_cannot_be_held_is_refused_by_its_field(
    hevy: Hevy, written: str
) -> None:
    hevy.answer = lambda *_: (200, routine_with(written))
    with pytest.raises(HevyError, match=r"routines\.0\.exercises\.0\.index") as failure:
        CLIENT.routines(ACCESS)
    assert_nothing_of_hevys(failure.value)


@pytest.mark.parametrize("written", ["NaN", "Infinity", "-Infinity", "[" * 100_000])
def test_what_is_not_json_is_an_unusable_answer(hevy: Hevy, written: str) -> None:
    hevy.answer = lambda *_: (200, logged(weight=written))
    with pytest.raises(HevyError, match="not JSON") as failure:
        CLIENT.workout(ACCESS, "workout-1")
    assert_nothing_of_hevys(failure.value)


@pytest.mark.parametrize("written", ["-1", "1.5", "10000001", "true"])
def test_a_number_of_pages_is_a_count(hevy: Hevy, written: str) -> None:
    body = f'{{"page": 1, "page_count": {written}, "routines": []}}'
    hevy.answer = lambda *_: (200, body.encode())
    with pytest.raises(HevyError, match="page_count"):
        CLIENT.routines(ACCESS)


def test_a_workout_that_started_at_a_time_without_a_zone_is_refused(hevy: Hevy) -> None:
    hevy.answer = lambda *_: (200, WORKOUT | {"start_time": "2026-12-03T18:00:00"})
    with pytest.raises(HevyError, match="start_time"):
        CLIENT.workout(ACCESS, "workout-1")


def test_a_workout_or_a_folder_that_is_gone_is_none(hevy: Hevy) -> None:
    hevy.answer = lambda *_: (404, {"error": "marker"})
    assert CLIENT.workout(ACCESS, "workout-1") is None
    assert CLIENT.routine_folder(ACCESS, "42") is None


def test_a_folder_that_is_there_is_read(hevy: Hevy) -> None:
    hevy.answer = lambda *_: (200, FOLDER)
    folder = CLIENT.routine_folder(ACCESS, "42")
    assert folder is not None and (folder.id, folder.title) == ("42", "Push Pull")


@pytest.mark.parametrize("read", READS)
@pytest.mark.parametrize(
    ("status", "kind", "wait"),
    [
        (401, HevyAccessRefused, None),
        (302, HevyError, None),
        (400, HevyError, None),
        (403, HevyError, None),
        # Hevy sends no `Retry-After`. Its documented window is this long.
        (429, HevyUnavailable, timedelta(minutes=5)),
        (500, HevyUnavailable, None),
    ],
)
def test_a_refused_read_is_asked_once_and_says_its_status_only(
    hevy: Hevy, read: str, status: int, kind: type[Exception], wait: timedelta | None
) -> None:
    hevy.answer = lambda *_: (status, {"error": "marker"})
    with pytest.raises(kind, match=str(status)) as failure:
        READS[read]()
    assert type(failure.value) is kind
    assert getattr(failure.value, "wait", None) == wait
    assert_nothing_of_hevys(failure.value)
    assert len(hevy.asked) == 1


@pytest.mark.parametrize(
    ("body", "place"),
    [
        (b"marker", "not JSON"),
        ({"page": 1, "page_count": 1}, "routines"),
        ({"page": 1, "page_count": 1, "routines": [ROUTINE | {"id": "marker\0"}]}, "routines.0.id"),
        (
            {"page": 1, "page_count": 1, "routines": [ROUTINE | {"created_at": "marker"}]},
            "created_at",
        ),
        (
            # A time without a zone could be meant in any.
            {
                "page": 1,
                "page_count": 1,
                "routines": [ROUTINE | {"updated_at": "2026-12-01T10:00:00"}],
            },
            "updated_at",
        ),
    ],
)
def test_an_unusable_answer_names_the_field_and_not_what_was_in_it(
    hevy: Hevy, body: object, place: str
) -> None:
    hevy.answer = lambda *_: (200, body)
    with pytest.raises(HevyError, match=place) as failure:
        CLIENT.routines(ACCESS)
    assert_nothing_of_hevys(failure.value)


def test_an_answer_cut_off_on_the_way_can_be_asked_for_again(hevy: Hevy) -> None:
    hevy.answer = lambda *_: (200, b'{"marker')
    hevy.promised_length = 1000
    with pytest.raises(HevyUnavailable, match="IncompleteRead") as failure:
        CLIENT.routines(ACCESS)
    assert_nothing_of_hevys(failure.value)


def test_a_token_that_cannot_be_a_header_is_not_quoted(hevy: Hevy) -> None:
    with pytest.raises(HevyError, match="cannot be sent") as failure:
        CLIENT.routines(SecretStr("marker\nmarker"))
    assert_nothing_of_hevys(failure.value)
    assert hevy.asked == []


def test_the_stub_finds_a_workout_by_its_id() -> None:
    stub: HevyApi = HevyApiStub(workouts=[exactly(Workout)(json.dumps(WORKOUT).encode())])
    found = stub.workout(ACCESS, "workout-1")
    assert found is not None and found.id == "workout-1"
    assert stub.workout(ACCESS, "workout-2") is None


# How a number can be written, and the ID it is.
FOLDER_IDS = [
    ("7", "7"),
    ("7.0", "7"),
    ("7e0", "7"),
    ("70e-1", "7"),
    ("0.7e1", "7"),
    ("0", "0"),
    ("9" * 30, "9" * 30),
    (f"{'9' * 30}.0", "9" * 30),
]
NO_FOLDER_IDS = [
    "7.5",
    "7.0000000000000000000001",
    "-1",
    "-7.0",
    "1e60",
    '"7"',
    "true",
    "[]",
    "null",
]


@pytest.mark.parametrize(("written", "folder_id"), FOLDER_IDS)
def test_the_id_of_a_folder_has_one_form_however_hevy_writes_it(
    hevy: Hevy, written: str, folder_id: str
) -> None:
    folder = with_numbers(FOLDER | {"id": 0.5}, {0.5: written})
    page = f'{{"page": 1, "page_count": 1, "routine_folders": [{folder}]}}'
    hevy.answer = lambda *_: (200, page.encode())
    assert [found.id for found in CLIENT.routine_folders(ACCESS)] == [folder_id]
    routine = with_numbers(ROUTINE | {"folder_id": 0.5}, {0.5: written})
    page = f'{{"page": 1, "page_count": 1, "routines": [{routine}]}}'
    hevy.answer = lambda *_: (200, page.encode())
    assert [found.folder_id for found in CLIENT.routines(ACCESS)] == [folder_id]


@pytest.mark.parametrize("written", NO_FOLDER_IDS)
def test_what_is_no_id_of_a_folder_is_refused_and_never_rounded(hevy: Hevy, written: str) -> None:
    folder = with_numbers(FOLDER | {"id": 0.5}, {0.5: written})
    page = f'{{"page": 1, "page_count": 1, "routine_folders": [{folder}]}}'
    hevy.answer = lambda *_: (200, page.encode())
    with pytest.raises(HevyError, match=r"routine_folders\.0\.id"):
        CLIENT.routine_folders(ACCESS)
