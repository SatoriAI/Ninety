import json
import re
from collections.abc import Callable
from decimal import Decimal

import pytest
from ninety_engine.weights import Unit, Weight
from pydantic import SecretStr

from server.domain.hevy_routines.describing import exercises_of
from server.hevy.api import Routine, exactly
from server.hevy.contents import ExerciseContent, RepRangeContent, RoutineContent, SetContent
from server.hevy.errors import (
    HevyAccessRefused,
    HevyError,
    HevyGone,
    HevyRoutineLimit,
    HevyUnavailable,
)
from server.hevy.writing import HevyWritesClient, as_json, set_as_json
from server.tests.hevy_server import Hevy
from server.tests.test_hevy_oauth import assert_nothing_of_hevys

ACCESS = SecretStr("marker-token")
CLIENT = HevyWritesClient()
CONTENT = RoutineContent(
    title='Bench "press"\\ é',
    folder_id="42",
    exercises=(
        ExerciseContent(
            template_id="79D0BB3A",
            notes=('Cycle 1, week 1\nTM 95 kg "x"',),
            sets=(
                SetContent.planned("warmup", Weight("37.5", Unit.KG), 5),
                SetContent.planned("normal", Weight("122.470", Unit.KG), 3),
                SetContent.planned("normal", Weight(100, Unit.KG), 5),
            ),
        ),
    ),
)
WRITES: dict[str, Callable[[], object]] = {
    "folder": lambda: CLIENT.create_folder(ACCESS, "Ninety"),
    "routine": lambda: CLIENT.create_routine(ACCESS, CONTENT),
    "update": lambda: CLIENT.update_routine(ACCESS, "routine-1", CONTENT),
}
CREATES = ("folder", "routine")


def test_a_folder_is_created_with_its_title(hevy: Hevy) -> None:
    hevy.answer = lambda *_: (201, {"id": 42, "title": "Ninety", "index": 0})
    assert CLIENT.create_folder(ACCESS, "Ninety") == "42"
    [(method, path, headers)] = hevy.asked
    assert (method, path) == ("POST", "/v1/routine_folders")
    assert headers["Content-Type"] == "application/json"
    assert headers["Authorization"] == "Bearer marker-token"
    assert json.loads(hevy.bodies[0]) == {"routine_folder": {"title": "Ninety"}}


def test_a_routine_is_created_and_updated_with_the_documented_body(hevy: Hevy) -> None:
    hevy.answer = lambda *_: (201, {"routine": {"id": "routine-1", "title": "marker"}})
    assert CLIENT.create_routine(ACCESS, CONTENT) == "routine-1"
    hevy.answer = lambda *_: (200, b"whatever it says, the write is done")
    CLIENT.update_routine(ACCESS, "routine-1", CONTENT)
    assert [(method, path) for method, path, _ in hevy.asked] == [
        ("POST", "/v1/routines"),
        ("PUT", "/v1/routines/routine-1"),
    ]
    created, updated = hevy.bodies
    assert created == updated
    assert json.loads(created, parse_float=Decimal) == {
        "routine": {
            "title": 'Bench "press"\\ é',
            "folder_id": 42,
            "exercises": [
                {
                    "exercise_template_id": "79D0BB3A",
                    "pinned_notes": [{"content": 'Cycle 1, week 1\nTM 95 kg "x"'}],
                    "sets": [
                        {"type": "warmup", "weight_kg": Decimal("37.5"), "reps": 5},
                        {"type": "normal", "weight_kg": Decimal("122.47"), "reps": 3},
                        {"type": "normal", "weight_kg": 100, "reps": 5},
                    ],
                }
            ],
        }
    }


HELD = {
    "id": "routine-1",
    "title": "My bench",
    "folder_id": 42,
    "created_at": "2026-01-01T00:00:00Z",
    "updated_at": "2026-01-01T00:00:00Z",
    "exercises": [
        {
            "index": 0,
            "title": "Bench Press (Barbell)",
            "exercise_template_id": "79D0BB3A",
            "rest_seconds": 90,
            "superset_id": 1,
            "pinned_notes": [{"id": "n1", "content": "Belt"}, {"id": "n2", "content": "Pause"}],
            "sets": [
                {"index": 0, "type": "failure", "weight_kg": 80.5, "reps": 8, "rep_range": None},
                {"index": 1, "type": "dropset", "weight_kg": 0, "rep_range": {"start": 8}},
                {"index": 2, "type": "warmup", "rep_range": {"start": 8, "end": 12.5}},
                {"index": 3, "type": "normal", "rep_range": {"start": None, "end": None}},
            ],
        },
        {
            "index": 1,
            "title": "Stairs",
            "exercise_template_id": "STAIRS",
            "pinned_notes": [],
            "sets": [
                {"index": 0, "type": "normal", "distance_meters": 1609.5, "custom_metric": 12.5},
                {"index": 1, "type": "normal", "duration_seconds": 60.0, "weight_kg": -20},
            ],
        },
    ],
}


def test_whatever_a_user_can_put_in_a_routine_can_be_written_back() -> None:
    held = exactly(Routine)(json.dumps(HELD).encode())
    body = json.loads(as_json(RoutineContent(held.title, "42", exercises_of(held))))
    assert body == {
        "routine": {
            "title": "My bench",
            "folder_id": 42,
            "exercises": [
                {
                    "exercise_template_id": "79D0BB3A",
                    # Rest times and supersets are not written (`RoutineWrite` in the contract).
                    "pinned_notes": [{"content": "Belt"}, {"content": "Pause"}],
                    "sets": [
                        {"type": "failure", "weight_kg": 80.5, "reps": 8},
                        {"type": "dropset", "weight_kg": 0, "rep_range": {"start": 8, "end": None}},
                        {"type": "warmup", "rep_range": {"start": 8, "end": 12.5}},
                        {"type": "normal"},
                    ],
                },
                {
                    "exercise_template_id": "STAIRS",
                    # An empty list takes the notes away, and none would leave them.
                    "pinned_notes": [],
                    "sets": [
                        # Hevy reads out any number and takes only whole meters.
                        {"type": "normal", "distance_meters": 1610, "custom_metric": 12.5},
                        {"type": "normal", "weight_kg": -20, "duration_seconds": 60},
                    ],
                },
            ],
        }
    }


def test_a_rep_range_with_one_end_is_left_out_of_a_creation_only(hevy: Hevy) -> None:
    ranges = RepRangeContent(Decimal(8), None), RepRangeContent(Decimal(8), Decimal(12)), None
    sets = tuple(SetContent("normal", rep_range=one) for one in ranges)
    content = RoutineContent("x", "42", (ExerciseContent("T", (), sets),))
    hevy.answer = lambda *_: (201, {"routine": {"id": "routine-1"}})
    CLIENT.create_routine(ACCESS, content)
    hevy.answer = lambda *_: (200, {})
    CLIENT.update_routine(ACCESS, "routine-1", content)
    both = {"type": "normal", "rep_range": {"start": 8, "end": 12}}
    half = {"type": "normal", "rep_range": {"start": 8, "end": None}}
    created, updated = (json.loads(body)["routine"]["exercises"][0]["sets"] for body in hevy.bodies)
    assert created == [{"type": "normal"}, both, {"type": "normal"}]
    assert updated == [half, both, {"type": "normal"}]


def test_the_body_has_the_digits_of_each_weight_and_of_the_folder() -> None:
    # As text: read back as numbers, 100 is equal to the 100.0 that a float would leave.
    body = as_json(CONTENT)
    assert re.findall(r'"weight_kg": ([^,]+),', body) == ["37.5", "122.47", "100"]
    assert '"folder_id": 42,' in body
    long = Weight("61.234969950000001", Unit.KG)
    assert '"weight_kg": 61.234969950000001,' in set_as_json(SetContent.planned("normal", long, 5))


@pytest.mark.parametrize("folder_id", ["", "-1", "7.0", "7e0", "42, 7", "\u0664"])
def test_a_folder_id_that_is_not_digits_is_never_put_in_a_body(folder_id: str) -> None:
    with pytest.raises(ValueError, match="digits"):
        RoutineContent("x", folder_id, ())


def test_a_weight_in_pounds_is_never_sent() -> None:
    with pytest.raises(ValueError, match="kilograms"):
        SetContent.planned("normal", Weight(135, Unit.LB), 5)


@pytest.mark.parametrize("write", WRITES)
@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (400, HevyError),
        (401, HevyAccessRefused),
        (409, HevyError),
        (422, HevyError),
        # Not an answer to whether it was done.
        (202, HevyUnavailable),
        (302, HevyUnavailable),
        (408, HevyUnavailable),
        (429, HevyUnavailable),
        (500, HevyUnavailable),
        (504, HevyUnavailable),
    ],
)
def test_only_a_4xx_says_that_nothing_was_changed(
    hevy: Hevy, write: str, status: int, kind: type[Exception]
) -> None:
    hevy.answer = lambda *_: (status, {"error": "marker"})
    with pytest.raises(kind) as failure:
        WRITES[write]()
    assert type(failure.value) is kind
    assert_nothing_of_hevys(failure.value)
    assert len(hevy.asked) == 1


def test_a_full_account_and_a_routine_that_is_gone_are_told_apart(hevy: Hevy) -> None:
    hevy.answer = lambda *_: (403, {"error": "routine-limit-exceeded"})
    with pytest.raises(HevyRoutineLimit):
        WRITES["routine"]()
    # Only a new routine takes a place.
    for write in ("folder", "update"):
        with pytest.raises(HevyError) as refused:
            WRITES[write]()
        assert type(refused.value) is HevyError
    hevy.answer = lambda *_: (404, {"error": "marker"})
    with pytest.raises(HevyGone):
        WRITES["update"]()
    for write in CREATES:
        with pytest.raises(HevyError) as refused:
            WRITES[write]()
        assert type(refused.value) is HevyError


@pytest.mark.parametrize("write", CREATES)
def test_only_a_201_says_that_something_was_created(hevy: Hevy, write: str) -> None:
    hevy.answer = lambda *_: (200, {"id": 42, "routine": {"id": "routine-1"}})
    with pytest.raises(HevyUnavailable, match="200"):
        WRITES[write]()


@pytest.mark.parametrize("write", CREATES)
@pytest.mark.parametrize(
    "body",
    [
        b"marker",
        {},
        {"id": None, "routine": {"id": None}},
        {"id": -1, "routine": {"id": ""}},
        {"id": 1.5, "routine": {"id": "a/b"}},
        {"id": 10**60, "routine": {"id": "a" * 65}},
        {"id": "42", "routine": {"id": 42}},
    ],
)
def test_a_creation_whose_id_is_not_said_is_as_good_as_not_answered(
    hevy: Hevy, write: str, body: object
) -> None:
    hevy.answer = lambda *_: (201, body)
    with pytest.raises(HevyUnavailable, match="did not say what") as failure:
        WRITES[write]()
    assert_nothing_of_hevys(failure.value)


def test_a_write_is_not_answered_when_hevy_hangs_up(hevy: Hevy) -> None:
    hevy.answer = lambda *_: (201, b'{"id": 42')
    hevy.promised_length = 1000
    with pytest.raises(HevyUnavailable, match="IncompleteRead"):
        WRITES["folder"]()
