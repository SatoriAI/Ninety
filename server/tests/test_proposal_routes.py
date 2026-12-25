"""The program and its proposals over HTTP. What a proposal calculates and when it holds is in
`test_proposals.py`; here is what a client is answered."""

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any, get_args

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from ninety_engine.codec import from_json
from ninety_engine.plans import Advance, RoutinePlan
from sqlalchemy import Engine, delete, select, text, update
from sqlalchemy.orm import Session

from server.api.routes.programs import MAX_BODY_BYTES
from server.domain.accounts.models import Account, SessionKind
from server.domain.hevy_routines.creating import new_code
from server.domain.hevy_routines.models import HevyRoutine
from server.domain.programs.models import Program, ProgramRoutine, RoutineFailure
from server.domain.proposals.models import Proposal, ProposalTrack
from server.domain.workouts.models import Workout
from server.tests.accounts import add_account, add_token, adopt, change_of
from server.tests.test_program_routes import (
    LIFTS,
    Json,
    direct,
    estimated,
    four,
    lifted,
    preferences,
    weight,
)

PROGRAM = "/api/v1/program"
PROPOSALS = "/api/v1/proposals"
SQUAT = f"{PROGRAM}/tracks/squat"
BENCH = f"{PROGRAM}/tracks/bench_press"
DEMO: Json = {"program": "531", "preferences": preferences(), "training_maxes": None}
WRITTEN = datetime(2026, 3, 3, 12, tzinfo=UTC)


class Caller:
    """One session, and the database behind it."""

    def __init__(self, app: FastAPI, database: Engine, account: int, kind: SessionKind) -> None:
        self.app, self.database, self.account = app, database, account
        with Session(database) as session, session.begin():
            token = add_token(session, account, kind)
        self.headers = {"authorization": f"Bearer {token}"}
        self._client = TestClient(app, headers=self.headers)

    def get(self, path: str, **query: Any) -> httpx2.Response:
        return self._client.get(path, params=query)

    def post(self, path: str, body: Any = None) -> httpx2.Response:
        return self._client.post(path, json=body)

    def propose(self, path: str, body: Any = None) -> Json:
        response = self.post(path, body)
        assert response.status_code == 201, response.text
        answer: Json = response.json()
        return answer

    def read(self, path: str, **query: Any) -> Json:
        response = self.get(path, **query)
        assert response.status_code == 200, response.text
        answer: Json = response.json()
        return answer

    def assistant(self) -> "Caller":
        return Caller(self.app, self.database, self.account, "assistant")

    def with_program(self) -> "Caller":
        """What accepting a demo program leaves, with every routine in Hevy."""
        self.apply(self.propose(PROGRAM, DEMO))
        return self

    def change_id(self, proposal: Json) -> str:
        change_id: str = self.read(f"{PROPOSALS}/{proposal['id']}")["change_id"]
        return change_id

    def apply(self, proposal: Json) -> None:
        with Session(self.database) as session, session.begin():
            row = session.get_one(Proposal, int(proposal["id"]))
            assert adopt(session, row)
            for plan in row.result["plans"]:
                written = ProgramRoutine(
                    account_id=self.account,
                    session=plan["session"],
                    change_id=change_of(session, row),
                    hevy="written",
                    written_plan=plan,
                    written_at=WRITTEN,
                )
                session.merge(written)
                in_hevy = f"in-hevy-{self.account}-{plan['session']}"
                session.merge(
                    HevyRoutine(
                        account_id=self.account,
                        session=plan["session"],
                        code=new_code(),
                        hevy_id=in_hevy,
                    )
                )


@pytest.fixture
def accounts(app: FastAPI, database: Engine) -> Iterator[list[Caller]]:
    """Two accounts without a program."""
    with Session(database) as session, session.begin():
        ids = [add_account(session, user) for user in ("user-1", "user-2")]
    yield [Caller(app, database, account, "user") for account in ids]
    app.state.sessions.kw["bind"].dispose()
    with Session(database) as session, session.begin():
        session.execute(delete(Account))


@pytest.fixture
def user(accounts: list[Caller]) -> Caller:
    return accounts[0]


type Refusal = tuple[int, list[str], list[str]]


def refusal(response: httpx2.Response) -> Refusal:
    body = response.json()
    named = {"proposal_id"} if body["codes"] == ["proposal_pending"] else set()
    assert body.keys() == {"detail", "codes", "fields"} | named
    return response.status_code, body["codes"], sorted(body["fields"])


NO_PROGRAM: Refusal = (404, ["no_program"], [])
NOT_FOUND: Refusal = (404, ["not_found"], [])
PENDING: Refusal = (409, ["proposal_pending"], [])
FORBIDDEN: Refusal = (403, ["assistant_not_allowed"], [])


def moved(proposal: Json) -> list[str]:
    return [change["track"] for change in proposal["effect"]["tracks"]]


def routines(proposal: Json) -> list[str]:
    return [change["session"] for change in proposal["effect"]["routines"]]


# The program


def test_an_account_has_no_program_until_a_proposal_for_one_is_accepted(user: Caller) -> None:
    assert refusal(user.get(PROGRAM)) == NO_PROGRAM
    user.propose(PROGRAM, DEMO)
    assert refusal(user.get(PROGRAM)) == NO_PROGRAM


def test_the_program_is_read_with_its_plan_and_what_hevy_holds(user: Caller) -> None:
    proposal = user.propose(PROGRAM, DEMO)
    user.apply(proposal)
    program = user.read(PROGRAM)
    assert (program["program"], program["revision"], program["demo"]) == ("531", 1, True)
    assert program["preferences"] == preferences()
    assert program["tracks"] == [
        change["after"] | {"pending_proposal_id": None} for change in proposal["effect"]["tracks"]
    ]
    held = {"hevy": "written", "failure": None, "written_at": "2026-03-03T12:00:00Z"}
    assert program["routines"] == [
        change["after"] | held | {"change_id": user.change_id(proposal)}
        for change in proposal["effect"]["routines"]
    ]


@pytest.mark.parametrize("failure", get_args(RoutineFailure.__value__))
def test_a_routine_that_was_not_written_says_why(
    user: Caller, database: Engine, failure: str
) -> None:
    user.with_program()
    failed: Json = {"hevy": "failed", "failure": failure}
    with Session(database) as session, session.begin():
        session.execute(
            update(ProgramRoutine)
            .where(ProgramRoutine.session == "squat")
            .values(written_at=None, written_plan=None, **failed)
        )
    read = {routine["session"]: routine for routine in user.read(PROGRAM)["routines"]}
    assert read["squat"].items() >= (failed | {"written_at": None}).items()
    assert read["bench_press"]["hevy"] == "written"


def test_a_program_from_the_users_own_training_maxes_is_no_demo(user: Caller) -> None:
    user.apply(user.propose(PROGRAM, DEMO | {"training_maxes": four(direct("95"))}))
    assert user.read(PROGRAM)["demo"] is False


def test_each_account_reads_what_hevy_holds_of_its_own_routines(
    accounts: list[Caller], database: Engine
) -> None:
    failed: Json = {"hevy": "failed", "failure": "hevy_refused", "written_at": None}
    written: Json = {"hevy": "written", "failure": None, "written_at": "2026-03-03T12:00:00Z"}
    expected = {}
    for caller, held in zip(accounts, (written, failed), strict=True):
        proposal = caller.propose(PROGRAM, DEMO)
        caller.apply(proposal)
        expected[caller] = held | {"change_id": caller.change_id(proposal)}
    with Session(database) as session, session.begin():
        session.execute(
            update(ProgramRoutine)
            .where(ProgramRoutine.account_id == accounts[1].account)
            .values(**failed, written_plan=None)
        )
    for caller, held in expected.items():
        routines = caller.read(PROGRAM)["routines"]
        assert [{name: routine[name] for name in held} for routine in routines] == [held] * 4


def test_the_standing_is_that_of_the_lift_furthest_behind(user: Caller) -> None:
    user.with_program()
    seen = []
    for lift in (None, *LIFTS):
        if lift is not None:
            user.apply(user.propose(f"{PROGRAM}/tracks/{lift}/skip"))
        program = user.read(PROGRAM)
        seen.append((*program["standing"].values(), program["next_session"]))
    assert seen == [
        (1, 1, 0, 4, "overhead_press"),
        (1, 1, 1, 4, "deadlift"),
        (1, 1, 2, 4, "bench_press"),
        (1, 1, 3, 4, "squat"),
        (1, 2, 0, 4, "overhead_press"),
    ]


def test_a_lift_in_a_later_cycle_is_ahead_whatever_its_week(user: Caller) -> None:
    user.with_program()
    for _ in range(4):
        user.apply(user.propose(f"{SQUAT}/skip"))
    user.apply(user.propose(f"{BENCH}/skip"))
    program = user.read(PROGRAM)
    positions = {track["track"]: (track["cycle"], track["week"]) for track in program["tracks"]}
    assert (positions["squat"], positions["bench_press"]) == ((2, 1), (1, 2))
    assert program["standing"] == {"cycle": 1, "week": 1, "tracks_ahead": 2, "tracks": 4}


def test_a_track_names_the_proposal_that_holds_it_and_never_an_assistants(user: Caller) -> None:
    user.with_program()
    user.assistant().propose(f"{BENCH}/skip")
    held = user.propose(f"{SQUAT}/skip")

    def named() -> list[str | None]:
        return [track["pending_proposal_id"] for track in user.read(PROGRAM)["tracks"]]

    assert named() == [None, None, None, held["id"]]
    user.post(f"{PROPOSALS}/{held['id']}/reject")
    assert named() == [None] * 4


def test_a_stored_program_that_is_broken_is_our_fault_and_is_logged(
    user: Caller, client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    user.with_program()
    with Session(user.database) as session, session.begin():
        session.execute(text("UPDATE programs SET state = jsonb_set(state, '{revision}', '2')"))
    for method, path in (("GET", PROGRAM), ("POST", f"{SQUAT}/skip")):
        response = client.request(method, path, headers=user.headers)
        assert refusal(response) == (500, ["internal_error"], [])
    logged = [record.getMessage() for record in caplog.records if record.name.startswith("server")]
    assert logged == [
        "Unhandled exception in GET /api/v1/program",
        "Unhandled exception in POST /api/v1/program/tracks/{track}/skip",
    ]


# Proposing


def test_a_proposed_program_shows_everything_it_would_create(user: Caller) -> None:
    asked = DEMO | {"training_maxes": four(direct("95"), squat=lifted("200"))}
    proposal = user.propose(PROGRAM, asked)
    effect = proposal.pop("effect")
    assert proposal.pop("created_at")
    assert proposal.pop("id")
    assert proposal == {
        "status": "pending",
        "kind": "program",
        "origin": "user",
        "decided_at": None,
        "workout_id": None,
        "change_id": None,
        "first_change": True,
        "demo": False,
    }
    assert (effect["verdicts"], effect["preferences"]) == ([], None)
    assert [(change["track"], change["before"]) for change in effect["tracks"]] == [
        (lift, None) for lift in LIFTS
    ]
    squat = effect["tracks"][-1]["after"]
    assert squat["training_max"]["explanation"] == "1RM 200 kg x 90% = TM 180 kg"
    assert [change["before"] for change in effect["routines"]] == [None] * 4
    assert [change["replaces"] for change in effect["routines"]] == [False] * 4
    previewed = user.post("/api/v1/preview", asked | {"week": 1}).json()
    assert [change["after"] for change in effect["routines"]] == previewed["routines"]


def test_a_replaced_program_shows_what_was_before(user: Caller) -> None:
    before = user.with_program().read(PROGRAM)
    asked = DEMO | {"preferences": preferences(warmup=False), "training_maxes": four(direct("95"))}
    effect = user.propose(PROGRAM, asked)["effect"]
    assert effect["preferences"] == {"before": preferences(), "after": asked["preferences"]}
    assert [
        change["before"] | {"pending_proposal_id": None} for change in effect["tracks"]
    ] == before["tracks"]
    plan = ("session", "name", "exercises")
    assert [change["before"] for change in effect["routines"]] == [
        {name: routine[name] for name in plan} for routine in before["routines"]
    ]
    assert [change["replaces"] for change in effect["routines"]] == [True] * 4


def test_only_the_change_that_makes_the_first_program_is_the_first(user: Caller) -> None:
    first = user.propose(PROGRAM, DEMO)
    assert first["first_change"]
    user.apply(first)
    assert user.read(f"{PROPOSALS}/{first['id']}")["first_change"]
    another = user.assistant().propose(PROGRAM, DEMO)
    assert not another["first_change"]
    assert not user.propose(f"{SQUAT}/skip")["first_change"]


def test_a_program_is_a_demo_until_it_is_replaced_by_one_from_the_users_training_maxes(
    user: Caller,
) -> None:
    user.with_program()
    assert user.assistant().propose(f"{SQUAT}/skip")["demo"]
    own = user.propose(PROGRAM, DEMO | {"training_maxes": four(direct("95"))})
    assert not own["demo"]
    user.apply(own)
    assert not user.propose(f"{SQUAT}/skip")["demo"]


def test_a_skip_shows_the_lift_before_and_after(user: Caller) -> None:
    user.with_program()
    proposal = user.propose(f"{SQUAT}/skip")
    [change], [routine] = proposal["effect"]["tracks"], proposal["effect"]["routines"]
    assert (change["before"]["week"], change["after"]["week"]) == (1, 2)
    assert proposal["effect"]["preferences"] is None
    assert change["after"]["results"] == [
        {"week": 1, "outcome": "skipped", "amrap": None, "missed": None}
    ]
    assert (routine["session"], routine["name"]) == ("squat", routine["after"]["name"])
    assert (routine["before"]["exercises"][0]["week"], proposal["kind"]) == (1, "skip")
    assert proposal["effect"]["verdicts"] == [
        {"track": "squat", "name": "Squat", "outcome": "skipped", "held": None, "explanation": None}
    ]


def test_new_preferences_show_the_routines_and_move_no_lift(user: Caller) -> None:
    user.with_program()
    asked = preferences(supplemental="bbb_50")
    proposal = user.propose(f"{PROGRAM}/preferences", asked)
    assert proposal["effect"]["preferences"] == {"before": preferences(), "after": asked}
    assert (moved(proposal), len(routines(proposal))) == ([], 4)


def test_a_preference_that_alters_no_routine_is_a_proposal_without_one(user: Caller) -> None:
    user.with_program()
    proposal = user.propose(f"{PROGRAM}/preferences", preferences(tm_ratio=85))
    assert (moved(proposal), routines(proposal)) == ([], [])
    same = user.assistant().post(f"{PROGRAM}/preferences", preferences())
    assert refusal(same) == PENDING


@pytest.mark.parametrize(
    ("entry", "line"),
    [
        (direct("100"), "Manual change: TM 110 -> 100 kg"),
        (lifted("150"), "1RM 150 kg x 90% = TM 135 kg"),
        (estimated("100", 5), None),
    ],
)
def test_a_new_training_max_shows_its_line_and_one_routine(
    user: Caller, entry: Json, line: str | None
) -> None:
    user.with_program()
    proposal = user.propose(f"{SQUAT}/training-max", entry)
    assert (proposal["kind"], moved(proposal), routines(proposal)) == (
        "training_max",
        ["squat"],
        ["squat"],
    )
    [change] = proposal["effect"]["tracks"]
    explanation = change["after"]["training_max"]["explanation"]
    assert explanation != change["before"]["training_max"]["explanation"]
    assert line is None or explanation == line


def test_a_bar_in_another_unit_converts_every_lift(user: Caller) -> None:
    user.with_program()
    proposal = user.propose(f"{PROGRAM}/preferences", preferences("lb"))
    assert (moved(proposal), routines(proposal)) == (LIFTS, LIFTS)
    units = {
        change["after"]["training_max"]["weight"]["unit"] for change in proposal["effect"]["tracks"]
    }
    assert units == {"lb"}


@pytest.mark.parametrize(
    ("path", "body", "changed"),
    [
        (f"{SQUAT}/training-max", direct("100"), {"squat"}),
        (f"{PROGRAM}/preferences", preferences("lb"), set(LIFTS)),
    ],
)
def test_the_routines_of_a_proposal_name_every_lift_whose_opened_at_a_write_moves(
    user: Caller, database: Engine, path: str, body: Json, changed: set[str]
) -> None:
    """The engine leaves `opened_at` as it is. Whoever applies the proposal moves it to the time
    of the write, and finds the lifts in the routines of the result."""
    user.with_program()
    proposal = user.propose(path, body)
    with Session(database) as session:
        row = session.get_one(Proposal, int(proposal["id"]))
        result = from_json(Advance, row.result)
        assert row.state_before is not None
        opened = {track["track"]: track["opened_at"] for track in row.state_before["tracks"]}
    planned: list[RoutinePlan] = list(result.plans)
    assert {each.track for routine in planned for each in routine.exercises} == changed
    assert {track.track: track.opened_at.isoformat() for track in result.state.tracks} == opened


# Refusing to propose


ASKED: list[tuple[str, Json | None]] = [
    (f"{PROGRAM}/preferences", preferences()),
    (f"{SQUAT}/training-max", direct("100")),
    (f"{SQUAT}/skip", None),
]


@pytest.mark.parametrize(("path", "body"), ASKED)
def test_without_a_program_there_is_nothing_to_change(
    user: Caller, path: str, body: Json | None
) -> None:
    assert refusal(user.post(path, body)) == NO_PROGRAM


@pytest.mark.parametrize("track", ["curl", "SQUAT", "%00", "bench%20press"])
def test_a_lift_the_program_does_not_have_is_not_found(user: Caller, track: str) -> None:
    user.with_program()
    assert refusal(user.post(f"{PROGRAM}/tracks/{track}/skip")) == NOT_FOUND
    asked = user.post(f"{PROGRAM}/tracks/{track}/training-max", direct("100"))
    assert refusal(asked) == NOT_FOUND


@pytest.mark.parametrize("kind", ["user", "assistant"])
def test_a_held_lift_cannot_be_proposed_for(user: Caller, kind: SessionKind) -> None:
    user.with_program()
    holder = user.propose(f"{BENCH}/skip")
    asker = user if kind == "user" else user.assistant()
    for path, body in (
        (f"{BENCH}/skip", None),
        (f"{BENCH}/training-max", direct("100")),
        (f"{PROGRAM}/preferences", preferences()),
        (PROGRAM, DEMO),
    ):
        refused = asker.post(path, body)
        assert refusal(refused) == PENDING
        assert refused.json()["proposal_id"] == holder["id"]
    assert asker.propose(f"{SQUAT}/skip")["origin"] == kind


def test_of_several_proposals_that_hold_lifts_the_oldest_is_named(user: Caller) -> None:
    user.with_program()
    older, newer = (user.propose(f"{lift}/skip") for lift in (SQUAT, BENCH))
    for path, body in ((f"{PROGRAM}/preferences", preferences()), (PROGRAM, DEMO)):
        assert user.post(path, body).json()["proposal_id"] == older["id"]
    assert user.post(f"{BENCH}/skip").json()["proposal_id"] == newer["id"]


@pytest.mark.parametrize(
    ("changes", "fields"),
    [
        ({"program": "gzclp"}, ["program"]),
        ({"preferences": preferences(tm_ratio=91)}, ["preferences.tm_ratio"]),
        ({"training_maxes": {"squat": direct("100")}}, ["training_maxes"]),
        ({"training_maxes": four(direct("95"), squat=direct("0"))}, ["training_maxes.squat"]),
        ({"training_maxes": four(direct("95"), squat=direct("9" * 70))}, ["training_maxes.squat"]),
        ({"preferences": None}, ["preferences"]),
    ],
)
def test_a_program_that_cannot_be_planned_names_the_field(
    user: Caller, changes: Json, fields: list[str]
) -> None:
    assert refusal(user.post(PROGRAM, DEMO | changes)) == (422, ["invalid_request"], fields)
    assert user.read(PROPOSALS)["items"] == []


@pytest.mark.parametrize(
    ("changes", "fields"),
    [
        ({"tm_ratio": 91}, ["tm_ratio"]),
        ({"plates": [{"weight": weight("20"), "pairs": 2}]}, ["plates"]),
        ({"bar": weight("9" * 60)}, ["bar"]),
        ({"bar": weight("x")}, ["bar.amount"]),
        ({"plates": []}, ["plates"]),
    ],
)
def test_preferences_that_cannot_be_planned_with_name_the_field(
    user: Caller, changes: Json, fields: list[str]
) -> None:
    user.with_program()
    asked = user.post(f"{PROGRAM}/preferences", preferences(**changes))
    assert refusal(asked) == (422, ["invalid_request"], fields)


@pytest.mark.parametrize(
    ("entry", "field"),
    [
        ({"method": "guess", "weight": weight("100")}, "method"),
        ({"weight": weight("100")}, "method"),
        (direct("-1"), "direct.weight.amount"),
        (estimated("100", 0), "estimated_1rm.reps"),
        (direct("0"), "weight"),
        (direct("100", "lb"), "weight"),
        (estimated("100", 99), "reps"),
    ],
)
def test_a_training_max_that_is_refused_names_the_field(
    user: Caller, entry: Json, field: str
) -> None:
    user.with_program()
    asked = user.post(f"{SQUAT}/training-max", entry)
    assert refusal(asked) == (422, ["invalid_request"], [field])


@pytest.mark.parametrize("path", [PROGRAM, *(path for path, body in ASKED if body)])
def test_a_body_over_the_limit_is_refused(user: Caller, path: str) -> None:
    assert user.post(path, {"more": "x" * MAX_BODY_BYTES}).status_code == 413


# Listing and reading


def test_proposals_are_listed_newest_first_page_by_page(user: Caller) -> None:
    user.with_program()
    assistant = user.assistant()
    for _ in range(4):
        assistant.propose(f"{SQUAT}/skip")
    everything = [item["id"] for item in user.read(PROPOSALS)["items"]]
    assert everything == sorted(everything, key=int, reverse=True)
    assert len(everything) == 5
    pages = []
    query: Json = {"limit": 2}
    for _ in range(3):
        page = user.read(PROPOSALS, **query)
        pages.append([item["id"] for item in page["items"]])
        query["cursor"] = page["next_cursor"]
    assert query["cursor"] is None
    assert pages == [everything[:2], everything[2:4], everything[4:]]


def test_a_full_last_page_has_no_next(user: Caller) -> None:
    user.propose(PROGRAM, DEMO)
    page = user.read(PROPOSALS, limit=1)
    assert (len(page["items"]), page["next_cursor"]) == (1, None)


def test_the_list_can_be_narrowed_to_one_status(user: Caller) -> None:
    user.with_program()
    assistant = user.assistant()
    for path in (f"{SQUAT}/skip", f"{SQUAT}/skip", f"{BENCH}/skip"):
        last = assistant.propose(path)
    user.post(f"{PROPOSALS}/{last['id']}/reject")
    for status in ("pending", "applied", "rejected", "stale"):
        [only] = user.read(PROPOSALS, status=status)["items"]
        assert only["status"] == status


@pytest.mark.parametrize(
    "query",
    [{"status": "expired"}, {"limit": 0}, {"limit": 101}]
    + [{"cursor": cursor} for cursor in ("", "x", "-1", "٣", "9" * 19)],
)
def test_a_list_that_cannot_be_read_names_the_field(user: Caller, query: Json) -> None:
    assert refusal(user.get(PROPOSALS, **query)) == (422, ["invalid_request"], list(query))


def test_a_proposal_reads_the_same_after_the_program_has_moved(user: Caller) -> None:
    user.with_program()
    proposal = user.propose(f"{SQUAT}/skip")
    assert user.read(f"{PROPOSALS}/{proposal['id']}") == proposal
    user.apply(proposal)
    after = user.read(f"{PROPOSALS}/{proposal['id']}")
    assert (after["status"], after["effect"]) == ("applied", proposal["effect"])


def test_what_a_rejected_first_program_would_have_done_stays_so(user: Caller) -> None:
    proposal = user.propose(PROGRAM, DEMO)
    user.post(f"{PROPOSALS}/{proposal['id']}/reject")
    user.with_program()
    assert user.read(f"{PROPOSALS}/{proposal['id']}")["effect"] == proposal["effect"]


def test_a_proposal_that_came_to_nothing_still_says_that_it_would_have_replaced_a_routine(
    user: Caller,
) -> None:
    user.with_program()
    assistant = user.assistant()
    displaced = assistant.propose(f"{SQUAT}/skip")
    rejected = user.propose(f"{SQUAT}/skip")
    user.post(f"{PROPOSALS}/{rejected['id']}/reject")
    for proposal, status in ((displaced, "stale"), (rejected, "rejected")):
        read = user.read(f"{PROPOSALS}/{proposal['id']}")
        assert (read["status"], read["effect"]) == (status, proposal["effect"])
        assert [one["replaces"] for one in read["effect"]["routines"]] == [True]


def test_a_proposal_from_a_workout_names_the_workout(user: Caller, database: Engine) -> None:
    user.with_program()
    proposal = user.propose(f"{SQUAT}/skip")
    judged = {"kind": "workout", "origin": "workout"}
    with Session(database) as session, session.begin():
        row = session.get_one(Proposal, int(proposal["id"]))
        workout = Workout(
            account_id=row.account_id,
            source="demo",
            status="proposed",
            started_at=row.created_at,
            verdicts=[],
            attempts=0,
        )
        session.add(workout)
        session.flush()
        row.kind, row.origin, row.workout_id = "workout", "workout", workout.id
        judged["workout_id"] = str(workout.id)
    assert user.read(f"{PROPOSALS}/{proposal['id']}") == proposal | judged


@pytest.mark.parametrize("ask", ["read", "list", "reject", "program"])
def test_a_proposal_the_program_moved_under_is_stale_in_every_answer(
    user: Caller, database: Engine, ask: str
) -> None:
    user.with_program()
    path = f"{PROPOSALS}/{user.propose(f'{SQUAT}/skip')['id']}"
    with Session(database) as session, session.begin():
        session.execute(update(Program).values(version=2))
    if ask == "program":
        assert user.read(PROGRAM)["tracks"][-1]["pending_proposal_id"] is None
        return
    answers: dict[str, Callable[[], Json]] = {
        "read": lambda: user.read(path),
        "list": lambda: user.read(PROPOSALS)["items"][0],
        "reject": lambda: user.post(f"{path}/reject").json(),
    }
    answer = answers[ask]()
    assert (answer["status"], answer["decided_at"]) == ("stale", None)


def test_an_expired_proposal_is_stale_and_its_lift_free(user: Caller, database: Engine) -> None:
    user.with_program()
    proposal = user.propose(f"{SQUAT}/skip")
    with Session(database) as session, session.begin():
        session.execute(
            update(Proposal).values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    assert user.read(f"{PROPOSALS}/{proposal['id']}")["status"] == "stale"
    assert user.propose(f"{SQUAT}/skip")["status"] == "pending"


# Rejecting


def test_a_rejected_proposal_stays_rejected_and_moves_nothing(user: Caller) -> None:
    before = user.with_program().read(PROGRAM)
    path = f"{PROPOSALS}/{user.propose(f'{SQUAT}/skip')['id']}"
    first, second = user.post(f"{path}/reject"), user.post(f"{path}/reject")
    assert (first.status_code, first.json()["status"]) == (200, "rejected")
    assert first.json()["decided_at"] is not None
    assert (second.status_code, second.json()) == (200, first.json())
    assert user.read(PROGRAM) == before


def test_an_applied_proposal_cannot_be_rejected(user: Caller) -> None:
    proposal = user.propose(PROGRAM, DEMO)
    user.apply(proposal)
    refused = user.post(f"{PROPOSALS}/{proposal['id']}/reject")
    assert refusal(refused) == (409, ["proposal_applied"], [])


def test_an_assistant_rejects_its_own_and_not_the_users(user: Caller) -> None:
    user.with_program()
    assistant = user.assistant()
    own, users = assistant.propose(f"{BENCH}/skip"), user.propose(f"{SQUAT}/skip")
    assert assistant.post(f"{PROPOSALS}/{own['id']}/reject").json()["status"] == "rejected"
    assert refusal(assistant.post(f"{PROPOSALS}/{users['id']}/reject")) == FORBIDDEN
    assert user.read(f"{PROPOSALS}/{users['id']}")["status"] == "pending"


# Who sees what


def test_two_accounts_never_see_or_reject_each_others_proposals(accounts: list[Caller]) -> None:
    mine, theirs = (caller.with_program() for caller in accounts)
    own, hidden = mine.propose(f"{SQUAT}/skip"), theirs.propose(f"{SQUAT}/skip")
    assert int(own["id"]) < int(hidden["id"])
    for number in range(int(hidden["id"]) - 1, int(hidden["id"]) + 2):
        if str(number) == own["id"]:
            continue
        assert refusal(mine.get(f"{PROPOSALS}/{number}")) == NOT_FOUND
        assert refusal(mine.post(f"{PROPOSALS}/{number}/reject")) == NOT_FOUND
    assert hidden["id"] not in [item["id"] for item in mine.read(PROPOSALS)["items"]]
    assert mine.read(PROGRAM)["tracks"][-1]["pending_proposal_id"] == own["id"]
    assert theirs.read(f"{PROPOSALS}/{hidden['id']}") == hidden


@pytest.mark.parametrize("name", ["0", "x", "-1", "٣", "1.0", "9" * 18, "9" * 400, "%00"])
def test_an_id_that_names_no_proposal_is_not_found(user: Caller, name: str) -> None:
    assert refusal(user.get(f"{PROPOSALS}/{name}")) == NOT_FOUND
    assert refusal(user.post(f"{PROPOSALS}/{name}/reject")) == NOT_FOUND


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", PROGRAM),
        ("POST", PROGRAM),
        *(("POST", path) for path, _ in ASKED),
        ("GET", PROPOSALS),
        ("GET", f"{PROPOSALS}/1"),
        ("POST", f"{PROPOSALS}/1/reject"),
    ],
)
def test_without_a_session_every_operation_answers_401(
    client: TestClient, method: str, path: str
) -> None:
    bodies = {PROGRAM: DEMO} | dict(ASKED)
    body = bodies.get(path) if method == "POST" else None
    response = client.request(method, path, json=body)
    assert refusal(response) == (401, ["unauthorized"], [])


def test_no_cache_keeps_what_belongs_to_an_account(user: Caller) -> None:
    created = user.with_program().post(f"{SQUAT}/skip")
    path = f"{PROPOSALS}/{created.json()['id']}"
    answers = [user.get(PROGRAM), user.get(PROPOSALS), user.get(path), user.post(f"{path}/reject")]
    for answer in (created, *answers):
        assert answer.is_success
        assert answer.headers["cache-control"] == "no-store"


def test_of_many_requests_at_once_for_one_lift_one_is_answered_with_a_proposal(
    user: Caller, database: Engine
) -> None:
    user.with_program()
    with ThreadPoolExecutor(8) as pool:
        answers = list(pool.map(lambda _: user.post(f"{SQUAT}/skip"), range(16)))
    assert sorted(answer.status_code for answer in answers) == [201] + [409] * 15
    with Session(database) as session:
        pending = select(ProposalTrack.track).where(ProposalTrack.status == "pending")
        assert session.scalars(pending).all() == ["squat"]
