import ast
import json
import threading
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import SecretStr

from server.hevy import api, transport
from server.hevy.api import HevyApi, HevyApiClient, RepRange, Workout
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
    "id": "workout/1",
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


def test_the_server_sends_hevy_nothing_but_reads_and_the_token_request() -> None:
    sent = set()
    for path in Path(__file__).parents[1].rglob("*.py"):
        if path.is_relative_to(Path(__file__).parent) or ".venv" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call) and ast.unparse(node.func).split(".")[-1] == "send":
                sent.add((path.name, ast.unparse(node.args[0])))
            if isinstance(node, ast.Import):
                clients = {"http.client", "urllib.request", "httpx", "httpx2"}
                assert path.name == "transport.py" or clients.isdisjoint(
                    name.name for name in node.names
                )
    assert sent == {("api.py", "'GET'"), ("oauth.py", "'POST'")}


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
        return (200, {"page_count": 2, "routines": [ROUTINE]}) if first else (503, "")

    hevy.answer = second_page_fails
    with pytest.raises(HevyUnavailable):
        CLIENT.routines(ACCESS)


def test_a_list_without_an_end_is_given_up_and_not_cut_short(
    hevy: Hevy, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(api, "MAX_PAGES", 3)
    hevy.answer = lambda *_: (200, {"page_count": 10**9, "routines": []})
    with pytest.raises(HevyError, match="more than 3 pages"):
        CLIENT.routines(ACCESS)
    assert len(hevy.asked) == 3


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
    assert exercise | {"notes": "Elbows tucked"} == ROUTINE_EXERCISE | changed
    assert routine.exercises[0].sets[0].rep_range == RepRange(start=5, end=None)


def test_a_workout_keeps_what_judging_it_takes_and_nothing_else(hevy: Hevy) -> None:
    hevy.answer = lambda *_: (200, WORKOUT)
    workout = CLIENT.workout(ACCESS, "workout/1")
    assert workout is not None
    assert (workout.id, workout.routine_id) == ("workout/1", "routine-1")
    assert workout.start_time == datetime(2026, 12, 3, 17, tzinfo=UTC)
    [exercise] = workout.exercises
    assert [(logged.weight_kg, logged.reps, logged.type) for logged in exercise.sets] == [
        (Decimal("142.88"), 7, "normal"),
        (None, None, "failure"),
    ]
    assert "marker" not in repr(workout)
    # An identifier comes from outside and stays one part of the path.
    assert hevy.asked[0][1] == "/v1/workouts/workout%2F1"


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
        (b"marker", "unusable"),
        ({"page_count": 1}, "routines"),
        ({"page_count": 1, "routines": [ROUTINE | {"id": "marker\0"}]}, "routines.0.id"),
        ({"page_count": 1, "routines": [ROUTINE | {"created_at": "marker"}]}, "created_at"),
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
    with pytest.raises(HevyUnavailable, match="ValueError") as failure:
        CLIENT.routines(SecretStr("marker\nmarker"))
    assert_nothing_of_hevys(failure.value)
    assert hevy.asked == []


def test_the_stub_finds_a_workout_by_its_id() -> None:
    stub: HevyApi = HevyApiStub(workouts=[Workout.model_validate(WORKOUT)])
    found = stub.workout(ACCESS, "workout/1")
    assert found is not None and found.id == "workout/1"
    assert stub.workout(ACCESS, "workout-2") is None
