"""The stored form is pinned by hand, every value comes back as itself, and nothing that has
another shape is read."""

import json
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from ninety_engine.codec import Encodable, from_json, to_json
from ninety_engine.plans import (
    Advance,
    ExercisePlan,
    Held,
    Replan,
    RoutinePlan,
    SetPlan,
    SetRole,
    Verdict,
)
from ninety_engine.prefs import UserPrefs
from ninety_engine.program import LiftSlug, SessionSlug, TrackSlug
from ninety_engine.state import (
    Outcome,
    ProgramState,
    QuotedSet,
    TrackState,
    WeekResult,
    WorkoutResult,
)
from ninety_engine.weights import Explained, Unit, Weight

SQUAT = TrackSlug("squat")
TM = Explained(Weight("142.50", Unit.KG), "TM 142.5 kg, entered directly")

STATE = ProgramState(
    program="531",
    revision=1,
    tracks=(
        TrackState(
            track=SQUAT,
            training_max=TM,
            cycle=1,
            stage=1,
            week=2,
            results=(
                WeekResult(
                    week=1,
                    outcome=Outcome.COMPLETE,
                    amrap=QuotedSet(3, Weight(120, Unit.KG), reps=8, prescribed_reps=5),
                ),
            ),
            opened_at=datetime(2026, 3, 2, 18, 0, tzinfo=timezone(timedelta(hours=1))),
            first_stage_tm=TM.weight,
        ),
    ),
)
STATE_JSON = {
    "program": "531",
    "revision": 1,
    "tracks": [
        {
            "track": "squat",
            "training_max": {
                "weight": {"amount": "142.5", "unit": "kg"},
                "explanation": "TM 142.5 kg, entered directly",
            },
            "cycle": 1,
            "stage": 1,
            "week": 2,
            "results": [
                {
                    "week": 1,
                    "outcome": "complete",
                    "amrap": {
                        "position": 3,
                        "weight": {"amount": "120", "unit": "kg"},
                        "reps": 8,
                        "prescribed_reps": 5,
                    },
                    "missed": None,
                }
            ],
            "opened_at": "2026-03-02T18:00:00+01:00",
            "first_stage_tm": {"amount": "142.5", "unit": "kg"},
        }
    ],
}

PLAN = RoutinePlan(
    session=SessionSlug("squat"),
    exercises=(
        ExercisePlan(
            track=SQUAT,
            lift=LiftSlug("squat"),
            cycle=1,
            stage=1,
            week=1,
            training_max=Explained(Weight(200, Unit.LB), "TM 200 lb, entered directly"),
            sets=(
                SetPlan(
                    role=SetRole.MAIN,
                    load=Explained(Weight(170, Unit.LB), "TM 200 lb x 85% = 170 lb"),
                    percent=85,
                    reps=5,
                    amrap=True,
                ),
            ),
            note=("Cycle 1, week 1", "TM 200 lb"),
        ),
    ),
)
PLAN_JSON = {
    "session": "squat",
    "exercises": [
        {
            "track": "squat",
            "lift": "squat",
            "cycle": 1,
            "stage": 1,
            "week": 1,
            "training_max": {
                "weight": {"amount": "200", "unit": "lb"},
                "explanation": "TM 200 lb, entered directly",
            },
            "sets": [
                {
                    "role": "main",
                    "load": {
                        "weight": {"amount": "170", "unit": "lb"},
                        "explanation": "TM 200 lb x 85% = 170 lb",
                    },
                    "percent": 85,
                    "reps": 5,
                    "amrap": True,
                }
            ],
            "note": ["Cycle 1, week 1", "TM 200 lb"],
        }
    ],
}


@pytest.mark.parametrize(
    ("value", "stored"), [(STATE, STATE_JSON), (PLAN, PLAN_JSON)], ids=["state", "plan"]
)
def test_the_stored_form_is_the_one_written_here(value: Encodable, stored: object) -> None:
    assert to_json(value) == stored
    assert from_json(type(value), stored) == value


def test_what_is_derived_from_the_verdicts_is_not_stored() -> None:
    advance = Advance(STATE, (), (Verdict(SQUAT, None, Held.STALE, None),))

    assert to_json(advance) == {
        "state": STATE_JSON,
        "plans": [],
        "verdicts": [{"track": "squat", "outcome": None, "held": "stale", "explanation": None}],
    }


units = st.sampled_from(Unit)
digits = st.text("0123456789", min_size=1, max_size=40)
amounts = digits | st.builds("{}.{}".format, digits, digits)
weights = st.builds(Weight, amounts, units)
# Whole seconds, as every real zone has: CPython reads an offset under one second as UTC.
offsets = st.integers(-86_399, 86_399).map(lambda seconds: timezone(timedelta(seconds=seconds)))
st.register_type_strategy(Weight, weights)
st.register_type_strategy(datetime, st.datetimes(timezones=offsets))
st.register_type_strategy(
    Explained, st.builds(Explained, weights, st.text(min_size=1).filter(str.strip))
)
st.register_type_strategy(
    Verdict,
    st.builds(Verdict, st.from_type(TrackSlug), st.sampled_from(Outcome), st.none(), st.text())
    | st.builds(Verdict, st.from_type(TrackSlug), st.none(), st.sampled_from(Held), st.none()),
)


@pytest.mark.parametrize(
    "kind", [ProgramState, UserPrefs, RoutinePlan, Advance, Replan, WorkoutResult]
)
# A plan is large, and old examples in `.hypothesis/` make generation slower still.
@settings(suppress_health_check=[HealthCheck.too_slow])
@given(data=st.data())
def test_every_value_comes_back_as_itself(kind: type[Encodable], data: st.DataObject) -> None:
    value = data.draw(st.from_type(kind))

    assert from_json(kind, json.loads(json.dumps(to_json(value)))) == value


@pytest.mark.parametrize(
    ("amount", "stored"),
    [
        ("95.0", "95"),
        ("95.50", "95.5"),
        ("100", "100"),
        ("0.00", "0"),
        ("0." + "0" * 30 + "1", "0." + "0" * 30 + "1"),
        ("1" + "0" * 60, "1" + "0" * 60),
    ],
)
def test_an_amount_is_plain_digits_without_trailing_zeros(amount: str, stored: str) -> None:
    prefs = UserPrefs(Weight(amount, Unit.KG), (), 90, "none", True)
    data = to_json(prefs)

    assert isinstance(data, dict)
    assert data["bar"] == {"amount": stored, "unit": "kg"}
    assert from_json(UserPrefs, data) == prefs


def test_a_time_in_a_named_zone_comes_back_as_the_same_moment_with_its_offset() -> None:
    # The second 02:30 of the night the clocks go back.
    zoned = datetime(2026, 10, 25, 2, 30, fold=1, tzinfo=ZoneInfo("Europe/Warsaw"))
    back = from_json(WorkoutResult, to_json(WorkoutResult(None, zoned, ())))

    assert back.started_at.astimezone(UTC) == zoned.astimezone(UTC)
    assert back.started_at.utcoffset() == timedelta(hours=1)


REMOVED = object()
TRACK = ("tracks", 0)
AMOUNT = (*TRACK, "first_stage_tm", "amount")
OPENED = (*TRACK, "opened_at")


@pytest.mark.parametrize(
    ("path", "wrong", "message"),
    [
        (AMOUNT, 142.5, r"tracks\.1\.first_stage_tm\.amount is str, not float"),
        (AMOUNT, 142, r"tracks\.1\.first_stage_tm\.amount is str, not int"),
        (AMOUNT, "1e2", r"tracks\.1\.first_stage_tm: A weight is plain digits"),
        ((*TRACK, "note"), "x", r"tracks\.1\.note is not a field of TrackState"),
        ((*TRACK, "results", 0, "missed"), REMOVED, r"tracks\.1\.results\.1\.missed is missing"),
        ((*TRACK, "results", 0, "outcome"), "won", r"results\.1\.outcome is one of complete, "),
        ((*TRACK, "first_stage_tm", "unit"), None, r"first_stage_tm\.unit is one of kg, lb"),
        (OPENED, "2026-03-02T18:00:00", r"tracks\.1\.opened_at needs its offset"),
        (OPENED, "yesterday", r"tracks\.1\.opened_at is an ISO 8601 date and time"),
        (OPENED, 1772470800, r"tracks\.1\.opened_at is str, not int"),
        (("tracks",), {}, r"ProgramState\.tracks is list, not dict"),
        (("tracks",), None, r"ProgramState\.tracks is list, not NoneType"),
        (TRACK, [], r"tracks\.1 is dict, not list"),
        ((*TRACK, "week"), "2", r"tracks\.1\.week is int, not str"),
        ((*TRACK, "week"), True, r"tracks\.1\.week is int, not bool"),
        ((*TRACK, "track"), 5, r"tracks\.1\.track is str, not int"),
        ((*TRACK, "training_max", "explanation"), " ", r"training_max: A weight in a plan"),
        ((*TRACK, "training_max", "explanation"), 5, r"training_max\.explanation is str, not int"),
    ],
)
def test_a_state_of_another_shape_is_refused_with_its_path(
    path: tuple[str | int, ...], wrong: object, message: str
) -> None:
    data = deepcopy(STATE_JSON)
    *steps, last = path
    parent: object = data
    for step in steps:
        parent = parent[step]  # type: ignore[index]
    if wrong is REMOVED:
        del parent[last]  # type: ignore[attr-defined]
    else:
        parent[last] = wrong  # type: ignore[index]

    with pytest.raises(ValueError, match=message):
        from_json(ProgramState, data)


def test_data_that_is_not_an_object_is_refused() -> None:
    with pytest.raises(ValueError, match="ProgramState is dict, not NoneType"):
        from_json(ProgramState, None)


def test_a_logged_set_of_an_unknown_kind_is_refused() -> None:
    logged = {"weight": None, "reps": 5, "kind": "superset"}
    exercise = {"lift": "squat", "sets": [logged]}
    data = {"session": None, "started_at": "2026-03-02T18:00:00Z", "exercises": [exercise]}

    with pytest.raises(ValueError, match=r"exercises\.1\.sets\.1\.kind is one of normal, warmup"):
        from_json(WorkoutResult, data)


def test_a_verdict_that_contradicts_itself_is_refused() -> None:
    verdict = {"track": "squat", "outcome": None, "held": None, "explanation": None}
    data = {"state": STATE_JSON, "plans": [], "verdicts": [verdict]}

    with pytest.raises(ValueError, match=r"Advance\.verdicts\.1: A verdict has either"):
        from_json(Advance, data)


def test_a_state_that_could_not_be_read_back_is_not_written() -> None:
    naive = replace(STATE.tracks[0], opened_at=datetime(2026, 3, 2, 18, 0))

    with pytest.raises(ValueError, match=r"tracks\.1\.opened_at needs its offset"):
        to_json(replace(STATE, tracks=(naive,)))


@pytest.mark.parametrize("wrong", [[], 1.5])
def test_a_value_outside_the_format_is_not_written(wrong: object) -> None:
    with pytest.raises(ValueError, match="has no JSON form"):
        to_json(replace(STATE, tracks=wrong))  # type: ignore[arg-type]
