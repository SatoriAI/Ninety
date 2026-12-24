import json
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from pydantic import SecretStr

from server.hevy import transport
from server.hevy.api import HevyApi, HevyApiClient, RepRange, Workout, exactly
from server.hevy.api_stub import HevyApiStub
from server.hevy.errors import HevyAccessRefused, HevyError, HevyUnavailable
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


def nothing(*_: object) -> tuple[int, object]:
    return 200, {}


class Hevy:
    """What the server on this machine answers in Hevy's place, and what it was asked."""

    def __init__(self) -> None:
        self.asked: list[tuple[str, str, dict[str, str]]] = []
        self.answer: Callable[[str, dict[str, list[str]]], tuple[int, object]] = nothing
        self.promised_length: int | None = None

    def lists(self, name: str, *pages: list[object]) -> None:
        def page(_: str, query: dict[str, list[str]]) -> tuple[int, object]:
            number = int(query["page"][0])
            return 200, {"page": number, "page_count": len(pages), name: pages[number - 1]}

        self.answer = page


@pytest.fixture
def hevy(monkeypatch: pytest.MonkeyPatch) -> Iterator[Hevy]:
    played = Hevy()

    class Endpoint(BaseHTTPRequestHandler):
        def answer(self) -> None:
            address = urlsplit(self.path)
            played.asked.append((self.command, self.path, dict(self.headers)))
            status, body = played.answer(address.path, parse_qs(address.query))
            self.send_response(status)
            if played.promised_length is not None:
                self.send_header("content-length", str(played.promised_length))
            self.end_headers()
            self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = answer

        def log_message(self, *_: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Endpoint)

    def connect(host: str) -> HTTPConnection:
        assert host == "api.hevyapp.com"
        return HTTPConnection("127.0.0.1", server.server_port, timeout=5)

    monkeypatch.setattr(transport, "connect", connect)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield played
    server.shutdown()
    thread.join()
    server.server_close()


READS: dict[str, Callable[[], object]] = {
    "exercise_templates": lambda: CLIENT.exercise_templates(ACCESS),
    "routine_folders": lambda: CLIENT.routine_folders(ACCESS),
    "routines": lambda: CLIENT.routines(ACCESS),
    "workout": lambda: CLIENT.workout(ACCESS, "workout-1"),
}


def test_every_method_of_the_client_sends_only_gets(hevy: Hevy) -> None:
    assert set(READS) == {name for name in vars(HevyApiClient) if not name.startswith("_")}
    for read in READS.values():
        with pytest.raises(HevyError):
            read()
    assert [(method, urlsplit(path).path) for method, path, _ in hevy.asked] == [
        ("GET", "/v1/exercise_templates"),
        ("GET", "/v1/routine_folders"),
        ("GET", "/v1/routines"),
        ("GET", "/v1/workouts/workout-1"),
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


def test_a_uuid_is_the_id_of_a_workout(hevy: Hevy) -> None:
    hevy.answer = lambda *_: (404, "")
    workout_id = str(UUID(int=1))
    CLIENT.workout(ACCESS, workout_id)
    assert hevy.asked[0][1] == f"/v1/workouts/{workout_id}"


def logged(weight: str = "100", reps: str = "5") -> bytes:
    """A workout with one set, whose numbers are written exactly like this."""
    number = {"weight": 10001.5, "reps": 10002.5}
    first = {"index": 0, "type": "normal", "weight_kg": number["weight"], "reps": number["reps"]}
    exercise = {"index": 0, "exercise_template_id": "05293BCA", "sets": [first]}
    written = json.dumps(WORKOUT | {"exercises": [exercise]})
    return written.replace("10001.5", weight).replace("10002.5", reps).encode()


@pytest.mark.parametrize(
    "written",
    [
        *("0", "102.5", "61.23", "102.05828325", "0.30000000000000004", "1E-7", "10000"),
        # A float would give 100.1 and 1234.5678901234568.
        *("100.10000000000000001", "1234.5678901234567891"),
    ],
)
def test_a_weight_is_exactly_what_hevy_wrote(hevy: Hevy, written: str) -> None:
    hevy.answer = lambda *_: (200, logged(weight=written))
    workout = CLIENT.workout(ACCESS, "workout-1")
    assert workout is not None
    [found] = workout.exercises[0].sets
    assert found.weight_kg == Decimal(written)
    assert isinstance(found.weight_kg, Decimal)


@pytest.mark.parametrize(
    "written",
    [
        *("-1", "-0.5", "10000.5", "1e400", "1e999999999", "true", '"100"', '"1e99999"', "[]"),
        *("1e-31", "1." + "1" * 20, "1" * 400),
    ],
)
def test_a_number_that_cannot_be_a_weight_is_refused_by_its_field(hevy: Hevy, written: str) -> None:
    hevy.answer = lambda *_: (200, logged(weight=written))
    with pytest.raises(HevyError, match=r"exercises\.0\.sets\.0\.weight_kg"):
        CLIENT.workout(ACCESS, "workout-1")


@pytest.mark.parametrize("written", ["0", "5", "5.0", "10000"])
def test_reps_are_whole_however_they_are_written(hevy: Hevy, written: str) -> None:
    hevy.answer = lambda *_: (200, logged(reps=written))
    workout = CLIENT.workout(ACCESS, "workout-1")
    assert workout is not None
    [found] = workout.exercises[0].sets
    assert found.reps == Decimal(written)
    assert type(found.reps) is int


@pytest.mark.parametrize("written", ["-1", "5.5", "10001", "1e30", "true", '"5"', "1e999999999"])
def test_a_number_that_cannot_be_reps_is_refused_by_its_field(hevy: Hevy, written: str) -> None:
    hevy.answer = lambda *_: (200, logged(reps=written))
    with pytest.raises(HevyError, match=r"exercises\.0\.sets\.0\.reps"):
        CLIENT.workout(ACCESS, "workout-1")


@pytest.mark.parametrize(
    "written", ["NaN", "Infinity", "-Infinity", "1e99999999999999999999", "[" * 100_000, "1" * 5000]
)
def test_what_cannot_be_parsed_is_an_unusable_answer(hevy: Hevy, written: str) -> None:
    hevy.answer = lambda *_: (200, logged(weight=written))
    with pytest.raises(HevyError, match="not JSON") as failure:
        CLIENT.workout(ACCESS, "workout-1")
    assert_nothing_of_hevys(failure.value)


def test_a_workout_that_is_gone_is_none(hevy: Hevy) -> None:
    hevy.answer = lambda *_: (404, {"error": "marker"})
    assert CLIENT.workout(ACCESS, "workout-1") is None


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
