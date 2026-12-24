"""The programs on offer and a planned week over HTTP, held to the tables and the notes that
`docs/RULES-531.md` holds."""

import json
import re
import time
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.program import Track
from sqlalchemy import Engine, func, select

from server.api.rate_limit import REQUESTS_PER_WINDOW
from server.api.routes.programs import MAX_BODY_BYTES
from server.config.settings import REPOSITORY_ROOT
from server.domain.base import Base
from server.domain.programs.catalogue import PROGRAMS

RULES = (REPOSITORY_ROOT / "docs" / "RULES-531.md").read_text()
LIFTS = ["overhead_press", "deadlift", "bench_press", "squat"]
VARIANTS = ["none", "bbb_50", "bbb_60", "bbb_70", "fsl", "fsl_amrap"]

type Json = dict[str, Any]


def weight(amount: str, unit: str = "kg") -> Json:
    return {"amount": amount, "unit": unit}


def direct(amount: str, unit: str = "kg") -> Json:
    return {"method": "direct", "weight": weight(amount, unit)}


def lifted(amount: str, unit: str = "kg") -> Json:
    return {"method": "tested_1rm", "weight": weight(amount, unit)}


def estimated(amount: str, reps: int, unit: str = "kg") -> Json:
    return {"method": "estimated_1rm", "weight": weight(amount, unit), "reps": reps}


GYMS: dict[str, tuple[str, list[str]]] = {
    "kg": ("20", ["25", "20", "15", "10", "5", "2.5", "1.25"]),
    "lb": ("45", ["45", "35", "25", "10", "5", "2.5"]),
}


def preferences(unit: str = "kg", **changes: Any) -> Json:
    bar, plates = GYMS[unit]
    return {
        "bar": weight(bar, unit),
        "plates": [{"weight": weight(plate, unit), "pairs": None} for plate in plates],
        "tm_ratio": 90,
        "supplemental": "none",
        "warmup": True,
        "rounding": "nearest_ties_down",
    } | changes


def request(prefs: Json | None = None, **changes: Any) -> Json:
    return {
        "program": "531",
        "preferences": prefs or preferences(),
        "training_maxes": None,
        "week": 1,
    } | changes


def four(entry: Json, **others: Json) -> Json:
    return dict.fromkeys(LIFTS, entry) | others


def preview(client: TestClient, body: Json) -> Json:
    response = client.post("/api/v1/preview", json=body)
    assert response.status_code == 200, response.text
    planned: Json = response.json()
    return planned


def refused(client: TestClient, body: Json) -> dict[str, list[str]]:
    response = client.post("/api/v1/preview", json=body)
    assert response.status_code == 422, response.text
    error = response.json()
    assert error["codes"] == ["invalid_request"]
    fields: dict[str, list[str]] = error["fields"]
    return fields


def exercise(planned: Json, lift: str) -> Json:
    (found,) = (
        each
        for routine in planned["routines"]
        for each in routine["exercises"]
        if each["track"] == lift
    )
    assert isinstance(found, dict)
    return found


def test_the_list_offers_531_with_every_choice_it_gives(client: TestClient) -> None:
    response = client.get("/api/v1/programs")
    assert response.status_code == 200
    names = ["Overhead press", "Deadlift", "Bench press", "Squat"]
    pairs = list(zip(LIFTS, names, strict=True))
    assert response.json() == {
        "items": [
            {
                "program": "531",
                "revision": 1,
                "tracks": [{"track": lift, "lift": lift, "name": name} for lift, name in pairs],
                "sessions": [
                    {"session": lift, "name": name, "tracks": [lift]} for lift, name in pairs
                ],
                "weeks": [{"week": week, "judged": week < 4} for week in (1, 2, 3, 4)],
                "tm_ratios": [90, 85],
                "supplementals": VARIANTS,
                "warmup": "default_on",
                "roundings": ["nearest_ties_down", "nearest_ties_up", "down"],
                "estimate_max_reps": 10,
                "defaults": [preferences("kg"), preferences("lb")],
            }
        ],
        "next_cursor": None,
    }


def test_the_list_is_read_page_by_page(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    for slug in ("second", "third"):
        monkeypatch.setitem(PROGRAMS, slug, replace(FIVE_THREE_ONE, slug=slug))
    pages, cursor = [], None
    while True:
        query = {"limit": "1"} | ({"cursor": cursor} if cursor else {})
        page = client.get("/api/v1/programs", params=query).json()
        pages.append([offer["program"] for offer in page["items"]])
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert pages == [["531"], ["second"], ["third"]]


@pytest.mark.parametrize(
    ("field", "value"), [("limit", "0"), ("limit", "101"), ("limit", "x"), ("cursor", "made-up")]
)
def test_a_page_that_cannot_be_read_is_refused(client: TestClient, field: str, value: str) -> None:
    response = client.get("/api/v1/programs", params={field: value})
    assert response.status_code == 422
    assert response.json()["codes"] == ["invalid_request"]
    assert list(response.json()["fields"]) == [field]


def section(number: str) -> str:
    return RULES.split(f"\n### {number} ")[1].split("\n#")[0]


NOTES = re.findall(
    r"^(?:`(\w+)`|Any variant), week (\d).*?:\n\n```\n(.*?)\n```",
    section("9.3"),
    re.M | re.S,
)


def test_every_note_of_the_rules_is_found() -> None:
    weeks = [(variant, "1") for variant in VARIANTS]
    assert [note[:2] for note in NOTES] == [*weeks, ("fsl_amrap", "2"), ("", "4")]


@pytest.mark.parametrize(("variant", "week", "text"), NOTES)
def test_a_note_is_the_one_in_the_rules_line_for_line(
    client: TestClient, variant: str, week: str, text: str
) -> None:
    for each in [variant] if variant else VARIANTS:
        asked = request(
            preferences(supplemental=each), training_maxes=four(direct("95")), week=int(week)
        )
        assert exercise(preview(client, asked), "bench_press")["note"] == text.splitlines()


@pytest.mark.parametrize(
    ("lift", "entry", "line"),
    [
        (
            "bench_press",
            estimated("90", 5),
            "90 kg x 5 reps: e1RM 104.985 kg x 90% = 94.4865 -> TM 94 kg",
        ),
        ("bench_press", direct("95"), "TM 95 kg, entered directly"),
        ("squat", lifted("317", "lb"), "1RM 317 lb x 90% = 285.3 -> TM 285 lb"),
        (
            "squat",
            estimated("275", 5, "lb"),
            "275 lb x 5 reps: e1RM 320.7875 lb x 90% = 288.70875 -> TM 288 lb",
        ),
    ],
)
def test_a_training_max_is_the_one_of_section_10_1(
    client: TestClient, lift: str, entry: Json, line: str
) -> None:
    unit = entry["weight"]["unit"]
    asked = request(preferences(unit), training_maxes=four(direct("100", unit), **{lift: entry}))
    planned = preview(client, asked)
    amount = line.split("TM ")[1].split()[0]
    expected = {"weight": weight(amount, unit), "explanation": line}
    assert exercise(planned, lift)["training_max"] == expected
    (position,) = (track for track in planned["tracks"] if track["track"] == lift)
    assert position["training_max"] == expected


def table(number: str) -> dict[tuple[int, str], list[Json]]:
    """The sets of a table of section 10, by week and block, as the contract writes them."""
    found = {}
    unit, tm = ("kg", "95") if number == "10.2" else ("lb", "285")
    for row in re.findall(r"^\| (\d.*) \|$", section(number), re.M):
        weeks, block, reps, *numbers = row.replace("`", "").split(" | ")
        percents, exacts, loads = (cell.split(" / ") for cell in numbers[:3])
        for index, week in enumerate(range(int(weeks[0]), int(weeks[-1]) + 1)):
            role = {"Warm-up": "warmup", "Main": "main", "Deload": "main"}.get(block, block)
            sets = list(zip(percents, exacts, loads, strict=True))
            if role not in ("warmup", "main"):
                # Five equal sets; in the `fsl` row the values are those of the three weeks.
                sets = [sets[index % len(sets)]] * 5
            each_reps = reps.split(", ") if ", " in reps else [reps.split(" x ")[1]] * 5
            found[week, role] = [
                {
                    "role": role if role in ("warmup", "main") else "supplemental",
                    "load": {
                        "weight": weight(load, unit),
                        "explanation": f"TM {tm} {unit} x {percent}% = "
                        + ("" if exact == load else f"{exact} -> ")
                        + f"{load} {unit}",
                    },
                    "percent": int(percent),
                    "reps": int(count.rstrip("+")),
                    "amrap": count.endswith("+"),
                }
                for (percent, exact, load), count in zip(sets, each_reps, strict=True)
            ]
    return found


@pytest.mark.parametrize("week", [1, 2, 3, 4])
@pytest.mark.parametrize(
    ("lift", "entry", "sets"),
    [
        ("bench_press", direct("95"), table("10.2")),
        ("squat", direct("285", "lb"), table("10.3")),
    ],
)
def test_every_set_is_the_one_in_the_tables_of_section_10(
    client: TestClient, lift: str, entry: Json, sets: dict[tuple[int, str], list[Json]], week: int
) -> None:
    unit = entry["weight"]["unit"]
    for variant in ("none", "bbb_50", "bbb_60", "bbb_70", "fsl"):
        asked = request(
            preferences(unit, supplemental=variant), training_maxes=four(entry), week=week
        )
        planned = exercise(preview(client, asked), lift)
        loading = week < 4
        expected = [
            *(sets[week, "warmup"] if loading else []),
            *sets[week, "main"],
            *(sets[week, variant] if loading and variant != "none" else []),
        ]
        assert planned["sets"] == expected


def test_a_preview_answers_with_the_preferences_and_where_each_lift_stands(
    client: TestClient,
) -> None:
    asked = request(training_maxes=four(direct("95.00")), week=3)
    planned = preview(client, asked)
    assert (planned["program"], planned["revision"]) == ("531", 1)
    assert planned["preferences"] == asked["preferences"]
    assert [routine["session"] for routine in planned["routines"]] == LIFTS
    assert planned["routines"][0]["name"] == "Overhead press"
    completed = {"outcome": "complete", "amrap": None, "missed": None}
    assert planned["tracks"][0] == {
        "track": "overhead_press",
        "lift": "overhead_press",
        "name": "Overhead press",
        "training_max": {"weight": weight("95"), "explanation": "TM 95 kg, entered directly"},
        "cycle": 1,
        "stage": 1,
        "week": 3,
        "results": [{"week": 1} | completed, {"week": 2} | completed],
    }
    first = exercise(planned, "overhead_press")
    assert (first["lift"], first["name"], first["week"]) == ("overhead_press", "Overhead press", 3)


def test_a_deload_the_previewed_week_comes_after_is_not_among_the_results(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def deload_first(track: Track) -> Track:
        (stage,) = track.stages
        return replace(track, stages=(replace(stage, weeks=stage.weeks[::-1]),))

    tracks = tuple(deload_first(track) for track in FIVE_THREE_ONE.tracks)
    monkeypatch.setitem(PROGRAMS, "531", replace(FIVE_THREE_ONE, tracks=tracks))
    planned = preview(client, request(week=3))
    assert [result["week"] for result in planned["tracks"][0]["results"]] == [2]


@pytest.mark.parametrize(
    ("unit", "press", "deadlift", "bench", "squat"),
    [("kg", "45", "130", "75", "110"), ("lb", "100", "285", "165", "240")],
)
def test_without_training_maxes_the_samples_are_planned_in_the_unit_of_the_bar(
    client: TestClient, unit: str, press: str, deadlift: str, bench: str, squat: str
) -> None:
    planned = preview(client, request(preferences(unit, supplemental="bbb_70")))
    assert {track["track"]: track["training_max"]["weight"] for track in planned["tracks"]} == {
        "overhead_press": weight(press, unit),
        "deadlift": weight(deadlift, unit),
        "bench_press": weight(bench, unit),
        "squat": weight(squat, unit),
    }


def test_the_preferences_change_the_plan(client: TestClient) -> None:
    prefs = preferences(warmup=False, rounding="down", tm_ratio=85)
    planned = preview(client, request(prefs, training_maxes=four(lifted("100"))))
    bench = exercise(planned, "bench_press")
    assert bench["training_max"]["weight"] == weight("85")
    assert [each["load"]["weight"]["amount"] for each in bench["sets"]] == ["55", "62.5", "70"]


def test_neither_operation_needs_a_session_or_touches_the_database(
    app: FastAPI, client: TestClient, database: Engine
) -> None:
    def rows() -> dict[str, int]:
        with database.connect() as connection:
            return {
                name: connection.scalar(select(func.count()).select_from(table)) or 0
                for name, table in Base.metadata.tables.items()
            }

    before = rows()
    # Any use of the factory or of the client for Hevy would fail.
    app.state.sessions = app.state.hevy = None
    headers = {"Authorization": "Bearer made-up"}
    assert client.get("/api/v1/programs", headers=headers).status_code == 200
    response = client.post("/api/v1/preview", json=request(), headers=headers)
    assert response.status_code == 200
    assert response.json().keys() == {"program", "revision", "preferences", "tracks", "routines"}
    assert rows() == before


@pytest.mark.parametrize(("method", "path"), [("GET", "programs"), ("POST", "preview")])
def test_an_address_that_asks_too_often_is_refused(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, method: str, path: str
) -> None:
    # Or the minute could turn between two of the requests.
    monkeypatch.setattr("time.monotonic", lambda: 600.0)
    for _ in range(REQUESTS_PER_WINDOW):
        assert client.request(method, f"/api/v1/{path}", json=request()).status_code == 200
    response = client.request(method, f"/api/v1/{path}", json=request())
    assert (response.status_code, response.json()["codes"]) == (429, ["rate_limited"])


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"program": "made-up"}, "program"),
        ({"program": None}, "program"),
        ({"week": 0}, "week"),
        ({"week": 5}, "week"),
        ({"week": 10**30}, "week"),
        ({"week": 1.5}, "week"),
        ({"training_maxes": {}}, "training_maxes"),
        ({"training_maxes": {"squat": direct("95")}}, "training_maxes"),
        ({"training_maxes": four(direct("95"), curl=direct("95"))}, "training_maxes"),
        ({"training_maxes": four(direct("95"), squat={"method": "guess"})}, "training_maxes.squat"),
    ],
)
def test_a_request_that_does_not_fit_the_program_names_the_field(
    client: TestClient, changes: Json, field: str
) -> None:
    assert list(refused(client, request() | changes)) == [field]


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        (direct("0"), "A training max is greater than 0"),
        (direct("95.125"), "A training max has at most 2 decimal places, not 95.125"),
        (direct("95", "lb"), "The training max is in lb, the bar is in another unit"),
        (direct("9" * 60), "The note of squat has a line over 80 characters"),
        (lifted("0"), "0 kg is too light for a training max"),
        (lifted("95.125"), "A 1RM has at most 2 decimal places, not 95.125"),
        (lifted("317", "lb"), "The 1RM is in lb, the user's unit is another"),
        (estimated("90", 11), "A 1RM cannot be estimated from 11 reps"),
        (estimated("90", 10**30), "A 1RM cannot be estimated from"),
    ],
)
def test_a_training_max_the_engine_refuses_is_named_by_its_lift(
    client: TestClient, entry: Json, message: str
) -> None:
    fields = refused(client, request(training_maxes=four(direct("95"), squat=entry)))
    assert list(fields) == ["training_maxes.squat"]
    assert fields["training_maxes.squat"][0].startswith(message)


@pytest.mark.parametrize(
    "amount", ["", "9" * 81, "-5", "+5", "1e3", "NaN", "Infinity", "9,5", "٩", "5\n", 5]
)
def test_a_malformed_weight_is_refused_wherever_it_stands(
    client: TestClient, amount: object
) -> None:
    malformed: Json = {"amount": amount, "unit": "kg"}
    entry = {"method": "direct", "weight": malformed}
    asked = request(preferences(bar=malformed), training_maxes=four(direct("95"), squat=entry))
    fields = ["preferences.bar.amount", "training_maxes.squat.direct.weight.amount"]
    assert list(refused(client, asked)) == fields


def plates(*amounts: str, unit: str = "kg", pairs: int | None = None) -> list[Json]:
    return [{"weight": weight(amount, unit), "pairs": pairs} for amount in amounts]


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"bar": weight("0")}, "bar"),
        ({"bar": weight("20.125")}, "bar"),
        ({"bar": weight("9" * 60)}, "bar"),
        ({"plates": []}, "plates"),
        ({"plates": plates("0")}, "plates"),
        ({"plates": plates("101")}, "plates"),
        ({"plates": plates("9" * 60)}, "plates"),
        ({"plates": plates("5", "5")}, "plates"),
        ({"plates": plates("5", unit="lb")}, "plates"),
        ({"plates": plates(*map(str, range(1, 14)))}, "plates"),
        # Allowed by the shape and refused by the engine until the rules define it (D12).
        ({"plates": plates("20", pairs=2)}, "plates"),
        ({"tm_ratio": 80}, "tm_ratio"),
        ({"supplemental": "bbb_80"}, "supplemental"),
        ({"rounding": "up"}, "rounding"),
    ],
)
def test_preferences_that_cannot_be_planned_with_name_the_field(
    client: TestClient, changes: Json, field: str
) -> None:
    fields = refused(client, request(preferences(**changes)))
    assert list(fields) == [f"preferences.{field}"]


def test_everything_wrong_is_named_at_once(client: TestClient) -> None:
    prefs = preferences(bar=weight("0"), tm_ratio=80)
    fields = refused(client, request(prefs, training_maxes={}, week=5))
    assert list(fields) == ["preferences.bar", "preferences.tm_ratio", "week", "training_maxes"]


def test_a_combination_that_only_fails_together_is_still_refused(client: TestClient) -> None:
    # The note's line has room for this training max, but not for a load to the hundredth too.
    entry = direct("9" * 16 + ".37")
    fine = preferences(plates=plates("0.01"))
    preview(client, request(training_maxes=four(entry)))
    preview(client, request(fine))
    assert list(refused(client, request(fine, training_maxes=four(entry)))) == ["training_maxes"]


def test_every_lift_to_blame_is_named_and_none_with_a_sentence_about_the_samples(
    client: TestClient,
) -> None:
    heavy = direct("9" * 60)
    fields = refused(
        client, request(training_maxes=four(direct("95"), deadlift=heavy, squat=heavy))
    )
    assert list(fields) == ["training_maxes.deadlift", "training_maxes.squat"]
    assert fields["training_maxes.deadlift"][0].startswith("The note of deadlift has a line")
    assert fields["training_maxes.squat"] == ["cannot be planned with"]


def test_a_bar_to_blame_is_not_explained_with_a_sample_training_max(client: TestClient) -> None:
    asked = request(preferences(bar=weight("9" * 60)), training_maxes=four(direct("100")))
    assert refused(client, asked) == {"preferences.bar": ["cannot be planned with"]}


def test_a_lift_is_to_blame_under_the_variant_and_the_week_that_were_asked_for(
    client: TestClient,
) -> None:
    # Too long only behind the words of a supplemental line.
    entries = four(direct("95"), squat=direct("9" * 16 + ".99"))
    preview(client, request(training_maxes=entries))
    asked = request(preferences(supplemental="bbb_70"), training_maxes=entries)
    assert list(refused(client, asked)) == ["training_maxes.squat"]
    # Its 95% of week 3 has a digit more than its 85% of week 1.
    entries = four(direct("95"), squat=direct("10600000000000000.11"))
    preview(client, request(training_maxes=entries))
    assert list(refused(client, request(training_maxes=entries, week=3))) == [
        "training_maxes.squat"
    ]


@pytest.mark.parametrize(
    "body",
    [
        *(request(preferences(plates=plates(*["5"] * n))) for n in (1_000, 10_000, 100_000)),
        request(training_maxes=four(direct("9" * 5_000_000))),
        request() | {"program": "x" * MAX_BODY_BYTES},
    ],
    ids=["1,000 plates", "10,000 plates", "100,000 plates", "5,000,000 digits", "one long text"],
)
def test_a_body_over_the_limit_is_refused_before_it_is_parsed(
    client: TestClient, body: Json
) -> None:
    content = json.dumps(body)
    headers = {"Content-Type": "application/json"}
    started = time.perf_counter()
    response = client.post("/api/v1/preview", content=content, headers=headers)
    assert time.perf_counter() - started < 1
    assert (response.status_code, response.json()) == (
        413,
        {"detail": "The request body is too large.", "codes": ["content_too_large"], "fields": {}},
    )


def test_a_body_that_does_not_say_its_length_has_the_same_limit(client: TestClient) -> None:
    def chunks() -> Iterator[bytes]:
        for _ in range(MAX_BODY_BYTES // 1000 + 1):
            yield b" " * 1000

    response = client.post("/api/v1/preview", content=chunks())
    assert "content-length" not in response.request.headers
    assert response.status_code == 413


def test_the_largest_request_somebody_would_send_is_far_below_the_limit(client: TestClient) -> None:
    prefs = preferences(plates=plates(*(f"{number}.25" for number in range(1, 13))))
    content = json.dumps(request(prefs, training_maxes=four(estimated("102.25", 10))), indent=2)
    assert len(content) < MAX_BODY_BYTES / 2
    headers = {"Content-Type": "application/json"}
    assert client.post("/api/v1/preview", content=content, headers=headers).status_code == 200


@pytest.mark.parametrize(
    ("body", "fields"),
    [
        (request(preferences(plates=[0] * 2000)), {"preferences.plates": ["has at most 12 sizes"]}),
        (
            request(training_maxes={str(number): 0 for number in range(700)}),
            {"training_maxes": ["has at most 4 tracks"]},
        ),
        (
            request(preferences(bar=weight("9" * 7000))),
            {"preferences.bar.amount": ["has at most 80 characters"]},
        ),
    ],
)
def test_a_list_or_a_number_that_is_too_long_is_refused_before_its_parts_are_read(
    client: TestClient, body: Json, fields: dict[str, list[str]]
) -> None:
    assert refused(client, body) == fields


@pytest.mark.parametrize(
    "body",
    [
        request(training_maxes={"squat": {"method": "m" * 7000}}),
        request(training_maxes={"k" * 7000: {"method": "estimated_1rm"}}),
        request(training_maxes=four(estimated("90", 10**1500))),
        request(
            preferences(plates=[{"weight": {}, "pairs": 0}] * 12, bar={}),
            training_maxes=four({"method": "estimated_1rm", "weight": {}, "reps": 0}),
        ),
    ],
    ids=["a long method", "a long track", "long reps", "everything wrong"],
)
def test_a_refusal_does_not_repeat_much_of_what_was_sent(client: TestClient, body: Json) -> None:
    response = client.post("/api/v1/preview", json=body)
    assert response.status_code == 422
    assert len(response.content) < 2048
