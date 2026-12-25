"""The workout operations over HTTP. How a workout is judged is in `test_judging_workouts.py`."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from ninety_engine.codec import from_json
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.plans import Advance
from ninety_engine.prefs import default_prefs
from ninety_engine.program import TrackSlug
from ninety_engine.weights import Unit
from pydantic import SecretStr
from sqlalchemy import Engine, delete, func, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from server.api.routes.programs import MAX_BODY_BYTES
from server.domain.accounts.models import SessionKind
from server.domain.accounts.removing import remove_account
from server.domain.base import Base
from server.domain.changes import automatic
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.hevy_routines.models import HevyRoutine
from server.domain.programs.reading import read_current_program
from server.domain.proposals import calculating
from server.domain.proposals.calculating import NewProgram, Skip
from server.domain.proposals.models import Proposal
from server.domain.proposals.proposing import propose
from server.domain.webhooks.models import WebhookRecording
from server.domain.workouts import counting, judging, recalculating, simulating
from server.domain.workouts.forgetting import delete_records_of_other_workouts
from server.domain.workouts.models import Workout
from server.domain.workouts.queueing import add_record
from server.domain.workouts.recalculating import look_again
from server.domain.workouts.viewing import can_recalculate
from server.hevy.api import Routine
from server.hevy.api import Workout as HevyWorkout
from server.hevy.errors import HevyError, HevyUnavailable
from server.hevy.writing_stub import HevyWritesStub
from server.tests import workouts
from server.tests.accounts import NOW, adopt, wait_for_a_blocked_query
from server.tests.test_draining_workouts import ScriptedReads
from server.tests.test_hevy_access import REFUSED, ScriptedHevy
from server.tests.test_judging_workouts import (
    count_by_hand,
    proposed,
    switch,
    table,
    turn_down,
)
from server.tests.test_program_routes import LIFTS, Json, preferences
from server.tests.test_proposal_routes import (
    FORBIDDEN,
    NO_PROGRAM,
    NOT_FOUND,
    PENDING,
    Caller,
    Refusal,
    refusal,
)
from server.tests.workouts import (
    KG,
    accept,
    connect,
    day,
    hevy_workout,
    program_state,
    proposals_of,
    record,
    start_program,
)

WORKOUTS = "/api/v1/workouts"
RECALCULATIONS = "/api/v1/recalculations"
DRY_RUNS = "/api/v1/dry-runs"
SIMULATIONS = "/api/v1/demo/workouts"
AS_PLANNED = "62.5x5, 70x5, 80x8"
BENCH, SQUAT = TrackSlug("bench_press"), TrackSlug("squat")
CLOSED: Refusal = (409, ["workout_closed"], [])
NO_WORKOUT: Refusal = (404, ["no_workout"], [])
UNAVAILABLE: Refusal = (503, ["hevy_unavailable"], [])
NOT_CONNECTED: Refusal = (403, ["hevy_not_connected"], [])


class Reads(ScriptedReads):
    """Both ways to a workout can fail, and are looked at while they are asked."""

    listing: Exception | None = None

    def newest_workouts(self, access: SecretStr) -> list[HevyWorkout]:
        self.asked.append("the newest")
        self.meanwhile()
        if self.listing is not None:
            raise self.listing
        return super().newest_workouts(access)


@pytest.fixture
def hevy() -> Reads:
    return Reads()


@pytest.fixture
def account(app: FastAPI, sessions: sessionmaker[Session], hevy: Reads) -> Iterator[HevyAccount]:
    """Connected, with the program of the rules' examples."""
    account = connect(sessions, hevy)
    app.state.hevy_door = workouts.door_of(account)
    start_program(account)
    yield account
    app.state.sessions.kw["bind"].dispose()
    with sessions.begin() as session:
        session.execute(delete(WebhookRecording))


@pytest.fixture
def user(app: FastAPI, database: Engine, account: HevyAccount) -> Caller:
    return Caller(app, database, account.account_id, "user")


def bench(name: str, on: int, sets: str = AS_PLANNED, routine: str | None = "") -> HevyWorkout:
    return hevy_workout(
        name, day(on), sets, routine="user-1-bench_press" if routine == "" else routine
    )


def deliver(account: HevyAccount, workout: HevyWorkout) -> Workout:
    """Judged now, as the routes see it, so that its proposal has not expired."""
    return workouts.deliver(account, workout, datetime.now(UTC))


def path(workout: Workout) -> str:
    return f"{WORKOUTS}/{workout.id}"


def count(
    user: Caller, workout: Workout, track: str = "bench_press", outcome: str = "complete"
) -> Any:
    return user.post(f"{path(workout)}/count", {"track": track, "outcome": outcome})


def recalculated(user: Caller, workout: Workout | None = None) -> list[Json]:
    response = user.post(RECALCULATIONS, {"workout_id": workout and str(workout.id)})
    assert response.status_code == 200, response.text
    workouts: list[Json] = response.json()["workouts"]
    return workouts


def can(user: Caller, workout: Workout) -> tuple[bool, bool]:
    read = user.read(path(workout))
    return read["can_count"], read["can_recalculate"]


def everything(database: Engine) -> dict[str, list[str]]:
    """Every row of every table, as text."""
    with Session(database) as session:
        return {
            name: sorted(session.scalars(text(f'SELECT "{name}"::text FROM "{name}"')))
            for name in Base.metadata.tables
        }


# Reading


def test_a_workout_is_read_as_the_contract_has_it(user: Caller, account: HevyAccount) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5, 70x5"))
    read = user.read(path(workout))
    assert read == {
        "id": str(workout.id),
        "source": "hevy",
        "started_at": "2026-03-03T18:00:00Z",
        "status": "held",
        "held": "partial",
        "verdicts": [
            {
                "track": "bench_press",
                "name": "Bench press",
                "outcome": None,
                "held": "partial",
                "explanation": "2 of 3 main sets logged: bench press stays in week 1",
            }
        ],
        "proposal_id": None,
        "can_count": True,
        "can_recalculate": True,
    }
    assert user.assistant().read(path(workout)) == read


def test_workouts_are_listed_the_last_recorded_first_also_without_a_start(
    user: Caller, account: HevyAccount
) -> None:
    assert user.read(WORKOUTS) == {"items": [], "next_cursor": None}
    later = deliver(account, bench("later", 5, "62.5x5"))
    unread = later.id + 1
    with account.sessions.begin() as session:
        session.add(
            Workout(
                id=unread,
                account_id=account.account_id,
                source="hevy",
                hevy_id="unread",
                status="failed",
                verdicts=[],
                attempts=0,
            )
        )
    first = user.read(WORKOUTS, limit=1)
    assert [one["id"] for one in first["items"]] == [str(unread)]
    assert first["items"][0]["started_at"] is None
    second = user.read(WORKOUTS, limit=1, cursor=first["next_cursor"])
    assert [one["id"] for one in second["items"]] == [str(later.id)]
    assert second["next_cursor"] is None
    [held] = user.read(WORKOUTS, status="held")["items"]
    assert held == user.read(path(later))


@pytest.mark.parametrize("ask", ["read", "list"])
def test_a_workout_whose_proposal_expired_is_queued_in_every_answer(
    user: Caller, account: HevyAccount, ask: str
) -> None:
    workout = deliver(account, bench("w", 1))
    with account.sessions.begin() as session:
        session.execute(update(Proposal).values(expires_at=NOW))
    answer = user.read(path(workout)) if ask == "read" else user.read(WORKOUTS)["items"][0]
    assert (answer["status"], answer["proposal_id"]) == ("queued", None)


@pytest.mark.parametrize("query", [{"status": "lost"}, {"cursor": "x"}, {"limit": 0}])
def test_a_list_that_cannot_be_read_names_the_field(user: Caller, query: Json) -> None:
    assert refusal(user.get(WORKOUTS, **query)) == (422, ["invalid_request"], list(query))


def test_nobody_reaches_the_workouts_of_somebody_else(
    app: FastAPI, database: Engine, user: Caller, account: HevyAccount
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))
    other = connect(account.sessions, account.reads, "user-2")
    start_program(other)
    stranger = Caller(app, database, other.account_id, "user")
    assert stranger.read(WORKOUTS)["items"] == []
    for workout_id in (str(workout.id), str(workout.id + 1), "x", "-1", "9" * 30):
        asked = {"workout_id": workout_id}
        counted = {"track": "bench_press", "outcome": "complete"}
        for response in (
            stranger.get(f"{WORKOUTS}/{workout_id}"),
            stranger.post(f"{WORKOUTS}/{workout_id}/count", counted),
            stranger.post(RECALCULATIONS, asked),
            stranger.post(DRY_RUNS, asked),
        ):
            assert refusal(response) == NOT_FOUND
    assert user.read(path(workout))["status"] == "held"


@pytest.mark.parametrize(
    ("operation", "body"),
    [
        (RECALCULATIONS, {"workout_id": None}),
        (SIMULATIONS, {"track": "squat", "result": "partial"}),
    ],
)
def test_an_assistant_neither_recalculates_nor_simulates(
    user: Caller, hevy: Reads, operation: str, body: Json
) -> None:
    assert refusal(user.assistant().post(operation, body)) == FORBIDDEN
    assert hevy.asked == []


def test_without_a_program_nothing_is_counted_judged_or_simulated(
    app: FastAPI, database: Engine, user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    other = connect(account.sessions, account.reads, "user-2")
    nobody = Caller(app, database, other.account_id, "user")
    for operation, body in (
        (f"{WORKOUTS}/1/count", {"track": "squat", "outcome": "complete"}),
        (RECALCULATIONS, {"workout_id": None}),
        (RECALCULATIONS, {"workout_id": "1"}),
        (DRY_RUNS, {"workout_id": None}),
        (SIMULATIONS, {"track": "squat", "result": "partial"}),
    ):
        assert refusal(nobody.post(operation, body)) == NO_PROGRAM
    assert hevy.asked == []


# What may be asked for next


def test_what_can_be_done_with_a_workout_follows_its_state(
    user: Caller, account: HevyAccount
) -> None:
    partial = deliver(account, bench("partial", 1, "62.5x5"))
    off_plan = deliver(account, bench("off-plan", 1, "60x5, 60x5, 60x5"))
    elsewhere = deliver(account, bench("elsewhere", 1, routine=None))
    stale = deliver(account, bench("stale", 0))
    assert [can(user, one) for one in (partial, off_plan, elsewhere, stale)] == [
        (True, True),
        (True, True),
        (True, True),
        (False, True),
    ]
    waiting = deliver(account, bench("proposed", 2))
    waits = deliver(account, bench("waits", 3))
    # The bench is held now, and another lift is still free for the one from elsewhere.
    assert [can(user, one) for one in (partial, elsewhere, waiting, waits)] == [
        (False, True),
        (True, True),
        (False, False),
        (False, False),
    ]
    [proposal] = proposals_of(account, waiting)
    for one in (waits, partial):
        refused = count(user, one)
        assert refusal(refused) == PENDING
        assert refused.json()["proposal_id"] == str(proposal.id)
    assert user.read(path(waiting))["proposal_id"] == str(proposal.id)
    assert accept(account, proposal, day(4))
    assert user.read(path(waiting))["proposal_id"] == str(proposal.id)
    # The bench was opened by the counted workout, after `partial` had started.
    assert [can(user, one) for one in (partial, elsewhere, waiting, waits)] == [
        (False, True),
        (True, True),
        (False, False),
        (False, True),
    ]


@pytest.mark.parametrize(
    ("change", "answer"),
    [
        ({"status": "failed", "held": None}, (False, True)),
        ({"status": "rejected", "held": None}, (False, True)),
        ({"status": "undone", "held": None}, (False, True)),
        ({"held": "paused"}, (False, True)),
        ({"held": "no_program"}, (False, True)),
        ({"held": "missed_reps"}, (False, True)),
        ({"status": "queued", "held": None, "queued_at": NOW}, (False, False)),
        ({"source": "demo", "hevy_id": None}, (True, False)),
        ({"source": "demo", "hevy_id": None, "held": "stale"}, (False, False)),
        ({"started_at": NOW}, (False, True)),
    ],
)
def test_every_other_state_of_a_workout(
    user: Caller, account: HevyAccount, change: Json, answer: tuple[bool, bool]
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))
    with account.sessions.begin() as session:
        session.execute(update(Workout).values(**change))
    assert can(user, workout) == answer
    if not answer[0]:
        assert refusal(count(user, workout)) == CLOSED
    if not answer[1]:
        assert refusal(user.post(RECALCULATIONS, {"workout_id": str(workout.id)})) == CLOSED


def test_while_the_account_is_paused_no_workout_can_be_judged_again(
    user: Caller, account: HevyAccount
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))
    switch(account, paused=True)
    assert can(user, workout) == (True, False)
    switch(account, paused=False)
    assert can(user, workout) == (True, True)


def test_a_rejected_proposal_and_an_assistants_are_not_named(
    user: Caller, account: HevyAccount
) -> None:
    judged = deliver(account, bench("judged", 1))
    [proposal] = proposals_of(account, judged)
    turn_down(account, proposal, datetime.now(UTC))
    counted = deliver(account, bench("counted", 2, "62.5x5"))
    assistants = count_by_hand(account, counted, "assistant")
    with account.sessions.begin() as session:
        session.get_one(Proposal, assistants.id).expires_at = day(1000)
    assert [user.read(path(one))["proposal_id"] for one in (judged, counted)] == [None, None]
    assert user.read(f"/api/v1/proposals/{assistants.id}")["status"] == "pending"


def test_without_a_program_a_workout_can_be_neither_counted_nor_judged_again(
    app: FastAPI, database: Engine, account: HevyAccount, hevy: Reads
) -> None:
    other = connect(account.sessions, hevy, "user-2")
    hevy.workouts.append(bench("w", 1))
    workouts.announce(account.sessions, "w", "user-2")
    workouts.drain_for(other, datetime.now(UTC))
    workout = record(other, "w")
    nobody = Caller(app, database, other.account_id, "user")
    assert nobody.read(path(workout))["held"] == "no_program"
    assert can(nobody, workout) == (False, False)


def test_of_two_proposals_for_a_workout_the_newest_is_named(
    user: Caller, account: HevyAccount
) -> None:
    workout = deliver(account, bench("w", 1))
    [first] = proposals_of(account, workout)
    assert accept(account, first, day(2))
    # As when its change was undone and it was counted again.
    second = count_by_hand(account, workout, "user", SQUAT)
    with account.sessions.begin() as session:
        waiting = session.get_one(Proposal, second.id)
        waiting.program_version, waiting.expires_at = 2, day(1000)
    assert user.read(path(workout))["proposal_id"] == str(second.id)
    assert [one.status for one in proposals_of(account, workout)] == ["applied", "pending"]


def accept_over_http(user: Caller, proposal_id: str) -> None:
    """The whole way: the program moves, and the routines are written to the stub of Hevy."""
    answer = user.post(f"/api/v1/proposals/{proposal_id}/accept")
    assert (answer.status_code, answer.json()["status"]) == (200, "applied"), answer.text


def test_an_accepted_change_closes_the_workouts_of_the_tracks_it_opens_anew_and_no_other(
    user: Caller, account: HevyAccount
) -> None:
    benched = deliver(account, bench("w1", 1, "62.5x5"))
    squatted = deliver(account, hevy_workout("w2", day(1), "80x5", "squat", "user-1-squat"))
    skip = user.propose("/api/v1/program/tracks/bench_press/skip")
    assert (can(user, benched)[0], can(user, squatted)[0]) == (False, True)
    accept_over_http(user, skip["id"])
    assert (can(user, benched)[0], can(user, squatted)[0]) == (False, True)
    # It touches every track and plans no routine anew.
    ratio = user.propose("/api/v1/program/preferences", preferences(tm_ratio=85))
    assert ratio["effect"]["routines"] == []
    assert not can(user, squatted)[0]
    accept_over_http(user, ratio["id"])
    assert can(user, squatted)[0]


def test_a_workout_names_the_same_proposal_after_another_was_accepted_and_after_its_own(
    user: Caller, account: HevyAccount
) -> None:
    workout = deliver(account, bench("w", 1))
    proposal_id = user.read(path(workout))["proposal_id"]
    accept_over_http(user, user.propose("/api/v1/program/tracks/squat/skip")["id"])
    after = user.read(path(workout))
    assert (after["status"], after["proposal_id"]) == ("proposed", proposal_id)
    accept_over_http(user, proposal_id)
    after = user.read(path(workout))
    assert (after["status"], after["proposal_id"]) == ("counted", proposal_id)


def test_after_an_accepted_workout_only_the_one_that_waited_can_be_judged_again(
    user: Caller, account: HevyAccount
) -> None:
    counted, waited = deliver(account, bench("w1", 1)), deliver(account, bench("w2", 2))
    assert (can(user, counted), can(user, waited)) == ((False, False), (False, False))
    accept_over_http(user, user.read(path(counted))["proposal_id"])
    assert user.read(path(waited))["held"] == "stale"
    assert (can(user, counted), can(user, waited)) == ((False, False), (False, True))


def test_no_answer_about_a_workout_is_kept_by_a_cache(user: Caller, account: HevyAccount) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))
    for answer in (
        user.get(WORKOUTS),
        user.get(path(workout)),
        user.post(DRY_RUNS, {"workout_id": str(workout.id)}),
    ):
        assert (answer.status_code, answer.headers["cache-control"]) == (200, "no-store")


# Counting by hand


@pytest.mark.parametrize("outcome", ["complete", "complete_missed"])
def test_a_user_counts_a_held_workout_by_hand(
    user: Caller, account: HevyAccount, outcome: str
) -> None:
    workout = deliver(account, bench("w", 1, "61.25x5, 70x5"))
    response = count(user, workout, outcome=outcome)
    assert response.status_code == 201
    proposal = response.json()
    assert (proposal["kind"], proposal["origin"], proposal["workout_id"]) == (
        "count_anyway",
        "user",
        str(workout.id),
    )
    [change] = proposal["effect"]["tracks"]
    assert change["after"]["results"] == [
        {"week": 1, "outcome": outcome, "amrap": None, "missed": None}
    ]
    read = user.read(path(workout))
    assert (read["status"], read["held"], read["proposal_id"], read["can_count"]) == (
        "proposed",
        "partial",
        proposal["id"],
        False,
    )
    [stored] = proposals_of(account, workout)
    assert stored.asked == {"track": "bench_press", "outcome": outcome}
    assert "61.25" not in str(everything(user.database))
    assert refusal(count(user, workout)) == PENDING
    assert accept(account, stored, day(2))
    assert user.read(path(workout))["status"] == "counted"
    assert refusal(count(user, workout)) == CLOSED


def test_a_count_by_hand_is_made_for_the_start_of_the_workout(
    user: Caller, account: HevyAccount
) -> None:
    """The time from which the track is open again, and not the time of the request."""
    workout = deliver(account, bench("w", 1, "62.5x5"))
    assert count(user, workout).status_code == 201
    [proposal] = proposals_of(account, workout)
    before, after = program_state(account), from_json(Advance, proposal.result).state
    assert after.track(BENCH).opened_at == workout.started_at == day(1)
    assert after.track(SQUAT) == before.track(SQUAT)


def test_an_assistants_count_leaves_the_workout_held_and_countable_by_the_user(
    user: Caller, account: HevyAccount
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))
    before = user.read(path(workout))
    assistants = count(user.assistant(), workout).json()
    assert (assistants["origin"], assistants["status"]) == ("assistant", "pending")
    assert user.read(path(workout)) == before
    assert count(user, workout).status_code == 201
    assert user.read(f"/api/v1/proposals/{assistants['id']}")["status"] == "stale"


def test_a_workout_from_elsewhere_counts_for_any_free_lift_and_only_once(
    user: Caller, account: HevyAccount
) -> None:
    workout = deliver(account, bench("w", 1, routine=None))
    skipped = proposed(account, Skip(BENCH), now=datetime.now(UTC))
    assert refusal(count(user, workout, "bench_press")) == PENDING
    own = count(user, workout, "squat")
    assert own.status_code == 201
    assert not can(user, workout)[0]
    turn_down(account, skipped, day(2))
    # Now for a lift that nothing holds, but its own proposal still waits.
    assert not can(user, workout)[0]
    refused = count(user, workout, "bench_press")
    assert refusal(refused) == PENDING
    assert refused.json()["proposal_id"] == own.json()["id"]


@pytest.mark.parametrize(
    ("body", "fields"),
    [
        ({"track": "squat", "outcome": "complete"}, ["track"]),
        ({"track": "curl", "outcome": "complete"}, ["track"]),
        ({"track": "bench_press", "outcome": "skipped"}, ["outcome"]),
        ({}, ["outcome", "track"]),
    ],
)
def test_a_count_names_a_lift_of_the_routine_and_an_outcome(
    user: Caller, account: HevyAccount, body: Json, fields: list[str]
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))
    response = user.post(f"{path(workout)}/count", body)
    assert refusal(response) == (422, ["invalid_request"], fields)


def test_a_lift_that_was_opened_after_the_workout_started_is_closed_and_another_is_not(
    user: Caller, account: HevyAccount
) -> None:
    workout = deliver(account, bench("w", 1, routine=None))
    assert accept(account, proposed(account, Skip(BENCH), now=day(2)), day(2))
    assert refusal(count(user, workout, "bench_press")) == CLOSED
    assert can(user, workout)[0]
    assert count(user, workout, "squat").status_code == 201


def test_of_two_counts_at_once_the_second_sees_the_first(
    user: Caller, account: HevyAccount
) -> None:
    """Both were told that it can be counted."""
    workout = deliver(account, bench("w", 1, routine=None))
    assert can(user, workout)[0]
    with ThreadPoolExecutor(2) as pool:
        lifts = ("squat", "bench_press")
        answers = list(pool.map(lambda lift: count(user, workout, lift).status_code, lifts))
    assert sorted(answers) == [201, 409]
    assert len(proposals_of(account, workout)) == 1


def test_the_clean_up_leaves_a_workout_that_is_being_counted(
    user: Caller, account: HevyAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Not even the assistant's proposal, which changes nothing about the record, is lost."""
    workout = deliver(account, bench("w", 1, routine=None))
    with account.sessions.begin() as session:
        session.execute(delete(WebhookRecording))
    later = datetime.now(UTC) + timedelta(days=100)

    def clean_up_first(*arguments: Any) -> Any:
        with account.sessions.begin() as session:
            # It has to go on without it, and not wait.
            session.execute(text("SET LOCAL lock_timeout = '1s'"))
            delete_records_of_other_workouts(session, later)
        return propose(*arguments)

    monkeypatch.setattr(counting, "propose", clean_up_first)
    assert count(user.assistant(), workout).status_code == 201
    with account.sessions.begin() as session:
        delete_records_of_other_workouts(session, later)
    [proposal] = proposals_of(account, workout)
    assert (proposal.origin, proposal.status) == ("assistant", "pending")


def test_a_count_by_hand_goes_on_when_another_lift_moves_and_counts_when_accepted(
    user: Caller, account: HevyAccount
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))
    proposal_id = count(user, workout).json()["id"]
    accept_over_http(user, user.propose("/api/v1/program/tracks/squat/skip")["id"])
    read = user.read(path(workout))
    assert (read["status"], read["held"], read["proposal_id"]) == (
        "proposed",
        "partial",
        proposal_id,
    )
    accept_over_http(user, proposal_id)
    read = user.read(path(workout))
    assert (read["status"], read["proposal_id"], read["can_count"]) == (
        "counted",
        proposal_id,
        False,
    )


def test_a_count_that_expired_leaves_the_workout_countable_again(
    user: Caller, account: HevyAccount
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))
    for _ in range(2):
        assert count(user, workout).status_code == 201
        with account.sessions.begin() as session:
            session.execute(update(Proposal).values(expires_at=NOW))


# Recalculating


def test_a_rejected_workout_is_judged_again_when_the_user_asks(
    user: Caller, account: HevyAccount
) -> None:
    workout = deliver(account, bench("w", 1))
    [first] = proposals_of(account, workout)
    turn_down(account, first, day(2))
    assert user.read(path(workout))["proposal_id"] is None
    [again] = recalculated(user, workout)
    assert again == user.read(path(workout))
    assert (again["status"], again["proposal_id"] != str(first.id)) == ("proposed", True)


@pytest.mark.parametrize("gone", [None, HevyError("status 400")])
def test_a_workout_hevy_does_not_give_any_more_failed(
    user: Caller, account: HevyAccount, hevy: Reads, gone: HevyError | None
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))
    hevy.workouts.clear()
    if gone:
        hevy.failures["w"] = gone
    [read] = recalculated(user, workout)
    assert (read["status"], read["held"], read["verdicts"]) == ("failed", None, [])
    hevy.failures.clear()
    hevy.workouts.append(bench("w", 1))
    assert recalculated(user, workout)[0]["status"] == "proposed"


@pytest.mark.parametrize("operation", [RECALCULATIONS, DRY_RUNS])
@pytest.mark.parametrize("named", [True, False])
def test_while_hevy_cannot_be_asked_nothing_changes(
    app: FastAPI,
    user: Caller,
    account: HevyAccount,
    hevy: Reads,
    operation: str,
    named: bool,
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))
    asked = {"workout_id": str(workout.id) if named else None}
    hevy.listing = hevy.failures["w"] = HevyUnavailable("status 503")
    before = everything(user.database)
    assert refusal(user.post(operation, asked)) == UNAVAILABLE
    assert everything(user.database) == before
    app.state.hevy_door = replace(app.state.hevy_door, oauth=ScriptedHevy(REFUSED))
    with account.sessions.begin() as session:
        session.execute(text("UPDATE hevy_connections SET access_expires_at = '2026-01-01'"))
    assert refusal(user.post(operation, asked)) == NOT_CONNECTED
    assert record(account, "w").held == "partial"


@pytest.mark.parametrize("operation", [RECALCULATIONS, DRY_RUNS])
@pytest.mark.parametrize("named", [True, False])
def test_no_connection_is_held_while_hevy_answers(
    app: FastAPI,
    user: Caller,
    account: HevyAccount,
    hevy: Reads,
    operation: str,
    named: bool,
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))
    taken: list[int] = []
    hevy.meanwhile = lambda: taken.append(app.state.sessions.kw["bind"].pool.checkedout())
    asked = {"workout_id": str(workout.id) if named else None}
    assert user.post(operation, asked).status_code == 200
    assert taken == [0]


def test_a_workout_that_somebody_else_settled_while_hevy_answered_stays_so(
    user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))

    def settle() -> None:
        with account.sessions.begin() as session:
            session.execute(update(Workout).values(status="counted", held=None))

    for gone in (False, True):
        hevy.meanwhile = settle
        if gone:
            hevy.workouts.clear()
            with account.sessions.begin() as session:
                session.execute(update(Workout).values(status="failed"))
        [read] = recalculated(user, workout)
        assert read["status"] == "counted"


def test_a_record_deleted_while_hevy_answered_is_not_found(
    user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))

    def forget() -> None:
        with account.sessions.begin() as session:
            session.execute(delete(Workout))

    hevy.meanwhile = forget
    response = user.post(RECALCULATIONS, {"workout_id": str(workout.id)})
    assert refusal(response) == NOT_FOUND


def test_an_account_removed_while_the_newest_are_listed_is_signed_out(
    user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    def remove() -> None:
        with account.sessions.begin() as session:
            remove_account(session, "user-1")

    hevy.meanwhile = remove
    answer = user.post(RECALCULATIONS, {"workout_id": None})
    assert refusal(answer) == (401, ["unauthorized"], [])


def test_the_clean_up_waits_for_a_workout_that_is_judged_again(
    user: Caller, account: HevyAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It takes no lock of the account, so the record itself is held once Hevy has answered."""
    workout = deliver(account, bench("w", 1, "62.5x5"))
    waited = []

    def forget_meanwhile(*arguments: Any) -> Any:
        with account.sessions() as session:
            session.execute(text("SET LOCAL lock_timeout = '100ms'"))
            try:
                session.execute(delete(Workout))
                waited.append(False)
            except OperationalError:
                waited.append(True)
        return can_recalculate(*arguments)

    monkeypatch.setattr(recalculating, "can_recalculate", forget_meanwhile)
    recalculated(user, workout)
    # Before Hevy is asked, nothing is held.
    assert waited == [False, True]
    with account.sessions.begin() as session:
        session.execute(update(Workout).values(status="failed", held=None))
    assert [one["held"] for one in recalculated(user)] == ["partial"]
    assert waited == [False, True, True]


def test_a_record_deleted_right_after_it_was_judged_is_not_found(
    user: Caller, account: HevyAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forget_first(*arguments: Any) -> Any:
        with account.sessions.begin() as session:
            session.execute(delete(Workout))
        return look_again(*arguments)

    workout = deliver(account, bench("w", 1, "62.5x5", routine=None))
    monkeypatch.setattr(recalculating, "look_again", forget_first)
    response = user.post(RECALCULATIONS, {"workout_id": str(workout.id)})
    assert refusal(response) == NOT_FOUND


def test_a_record_deleted_while_the_newest_are_judged_stops_no_other(
    user: Caller, hevy: Reads, monkeypatch: pytest.MonkeyPatch
) -> None:
    def add_and_forget(session: Session, account_id: int, hevy_id: str, now: datetime) -> None:
        add_record(session, account_id, hevy_id, now)
        if hevy_id == "vanishes":
            session.execute(delete(Workout))

    monkeypatch.setattr(recalculating, "add_record", add_and_forget)
    hevy.workouts += [bench("vanishes", 1), bench("w", 2)]
    assert [one["status"] for one in recalculated(user)] == ["proposed"]


def test_a_workout_the_worker_has_just_claimed_is_judged_once(
    user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    def ask_too() -> None:
        hevy.meanwhile = lambda: None
        assert [one["status"] for one in recalculated(user)] == ["proposed"]

    hevy.workouts.append(bench("w", 1))
    workouts.announce(account.sessions, "w")
    hevy.meanwhile = ask_too
    workouts.drain_for(account, datetime.now(UTC))
    workout = record(account, "w")
    assert (workout.status, workout.queued_at) == ("proposed", None)
    assert len(proposals_of(account, workout)) == 1


def test_without_a_workout_the_unjudged_ones_since_the_program_are_judged_the_oldest_first(
    user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    judged = deliver(account, bench("judged", 1, "62.5x5"))
    hevy.asked.clear()
    hevy.workouts += [
        bench("before", -1),
        bench("at", 0),
        bench("later", 3),
        bench("earlier", 2),
        replace_id(bench("x", 4), "no id/of ours"),
    ]
    first, second = recalculated(user)
    assert [first["started_at"], second["started_at"]] == [
        "2026-03-04T18:00:00Z",
        "2026-03-05T18:00:00Z",
    ]
    assert (first["status"], second["held"]) == ("proposed", "awaiting_decision")
    assert hevy.asked == ["the newest"]
    with account.sessions() as session:
        names = set(session.scalars(select(Workout.hevy_id)))
    assert names == {"judged", "earlier", "later"}
    assert user.read(path(judged))["held"] == "partial"
    assert recalculated(user) == []


def replace_id(workout: HevyWorkout, name: str) -> HevyWorkout:
    return workout.model_copy(update={"id": name})


def test_of_a_long_history_only_the_ten_newest_are_asked_for(
    user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    hevy.workouts += [bench(f"w{on}", on, "62.5x5") for on in range(1, 13)]
    assert len(recalculated(user)) == 10
    with account.sessions() as session:
        assert session.scalar(select(func.min(Workout.started_at))) == day(3)


@pytest.mark.parametrize(
    "never",
    [
        {"status": "failed", "held": None},
        {"held": "paused"},
        {"held": "no_program"},
        {"status": "queued", "held": None, "queued_at": NOW},
    ],
)
def test_what_was_recorded_and_never_judged_is_judged_too(
    user: Caller, account: HevyAccount, never: Json
) -> None:
    deliver(account, bench("w", 1, "62.5x5"))
    with account.sessions.begin() as session:
        session.execute(update(Workout).values(**never))
    [read] = recalculated(user)
    assert (read["status"], read["held"]) == ("held", "partial")


def test_while_the_account_is_paused_new_workouts_are_recorded_and_none_is_judged(
    user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    old = deliver(account, bench("old", 1, "62.5x5"))
    switch(account, paused=True)
    assert refusal(user.post(RECALCULATIONS, {"workout_id": str(old.id)})) == CLOSED
    hevy.workouts.append(bench("new", 2))
    [read] = recalculated(user)
    assert (read["held"], read["can_recalculate"]) == ("paused", False)
    assert recalculated(user) == []
    switch(account, paused=False)
    assert [one["status"] for one in recalculated(user)] == ["proposed"]


def test_a_workout_the_engine_refuses_waits_for_the_worker_and_stops_no_other(
    user: Caller, account: HevyAccount, hevy: Reads, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*arguments: Any) -> Any:
        if arguments[-1].started_at == day(1):
            raise ValueError("80 kg x 5")
        return original(*arguments)

    original = vars(judging)["advance"]
    monkeypatch.setattr(judging, "advance", refuse)
    hevy.workouts += [bench("bad", 1), bench("good", 2)]
    assert [one["status"] for one in recalculated(user)] == ["queued", "proposed"]
    assert record(account, "bad").queued_at is not None


# Dry run


@pytest.mark.parametrize("row", table("## 12."), ids=lambda row: row[1])
def test_a_dry_run_says_what_judging_would_and_stores_nothing(
    user: Caller, account: HevyAccount, hevy: Reads, row: list[str]
) -> None:
    sets, _, _, outcome, _, then = row
    hevy.workouts.append(bench("w", 1, sets))
    proposed(account, Skip(BENCH), "assistant", datetime.now(UTC))
    before = everything(user.database)
    answer = user.post(DRY_RUNS, {"workout_id": None}).json()
    assert everything(user.database) == before
    assert answer["started_at"] == "2026-03-03T18:00:00Z"
    [verdict] = answer["effect"]["verdicts"]
    if then == "week 1":
        assert (answer["held"], verdict["held"]) == (outcome, outcome)
        assert (answer["effect"]["tracks"], answer["effect"]["routines"]) == ([], [])
        return
    assert (answer["held"], verdict["outcome"]) == (None, outcome)
    # The same as what the worker then proposes.
    [proposal] = proposals_of(account, deliver(account, bench("w", 1, sets)))
    assert user.read(f"/api/v1/proposals/{proposal.id}")["effect"] == answer["effect"]


def test_a_dry_run_of_a_counted_workout_is_stale_and_an_assistant_may_ask(
    user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    workout = deliver(account, bench("w", 1))
    [proposal] = proposals_of(account, workout)
    assert accept(account, proposal, day(2))
    hevy.asked.clear()
    asked = {"workout_id": str(workout.id)}
    answer = user.assistant().post(DRY_RUNS, asked).json()
    assert (answer["held"], hevy.asked) == ("stale", ["w"])
    assert user.read(path(workout))["status"] == "counted"


def test_a_dry_run_takes_the_newest_workout_in_hevy(user: Caller, hevy: Reads) -> None:
    hevy.workouts += [bench("new", 9), bench("old", 1)]
    answer = user.post(DRY_RUNS, {"workout_id": None}).json()
    assert answer["started_at"] == "2026-03-11T18:00:00Z"


def test_a_dry_run_of_what_hevy_does_not_have_has_no_workout(
    user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    assert refusal(user.post(DRY_RUNS, {"workout_id": None})) == NO_WORKOUT
    workout = deliver(account, bench("w", 1, "62.5x5"))
    hevy.workouts.clear()
    asked = {"workout_id": str(workout.id)}
    assert refusal(user.post(DRY_RUNS, asked)) == NO_WORKOUT
    with account.sessions.begin() as session:
        session.execute(update(Workout).values(source="demo", hevy_id=None))
    hevy.asked.clear()
    assert refusal(user.post(DRY_RUNS, asked)) == NO_WORKOUT
    assert hevy.asked == []


def test_what_hevy_answers_in_another_shape_is_no_answer(user: Caller, hevy: Reads) -> None:
    hevy.listing = HevyError("status 400")
    for operation in (RECALCULATIONS, DRY_RUNS):
        assert refusal(user.post(operation, {"workout_id": None})) == UNAVAILABLE


def test_a_dry_run_reads_no_large_body(user: Caller, hevy: Reads) -> None:
    body = {"workout_id": None, "more": "x" * MAX_BODY_BYTES}
    assert user.post(DRY_RUNS, body).status_code == 413
    assert hevy.asked == []


def test_an_account_removed_during_a_dry_run_is_signed_out(
    user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    def remove() -> None:
        with account.sessions.begin() as session:
            remove_account(session, "user-1")

    hevy.workouts.append(bench("w", 1))
    hevy.meanwhile = remove
    answer = user.post(DRY_RUNS, {"workout_id": None})
    assert refusal(answer) == (401, ["unauthorized"], [])


# Demo


@pytest.fixture
def demo(account: HevyAccount) -> HevyAccount:
    with account.sessions.begin() as session:
        asked = NewProgram("531", KG, None)
        proposal = propose(session, account.account_id, "user", asked, NOW)
        assert isinstance(proposal, Proposal)
        assert adopt(session, proposal)
    return account


@pytest.mark.parametrize("track", LIFTS)
@pytest.mark.parametrize(
    ("result", "status", "outcome", "held"),
    [
        ("as_planned", "proposed", "complete", None),
        ("missed_reps", "proposed", "complete_missed", None),
        ("partial", "held", None, "partial"),
    ],
)
@pytest.mark.usefixtures("demo")
def test_a_simulated_workout_goes_the_way_of_a_real_one(
    user: Caller,
    hevy: Reads,
    track: str,
    result: str,
    status: str,
    outcome: str | None,
    held: str | None,
) -> None:
    response = user.post(SIMULATIONS, {"track": track, "result": result})
    assert response.status_code == 201
    workout = response.json()
    assert (workout["source"], workout["status"], workout["held"]) == ("demo", status, held)
    [verdict] = workout["verdicts"]
    assert (verdict["track"], verdict["outcome"], verdict["held"]) == (track, outcome, held)
    assert workout["can_recalculate"] is False
    assert workout["can_count"] is (held == "partial")
    assert workout == user.read(f"{WORKOUTS}/{workout['id']}")
    assert hevy.asked == []
    if status == "proposed":
        proposal = user.read(f"/api/v1/proposals/{workout['proposal_id']}")
        assert (proposal["origin"], proposal["workout_id"]) == ("workout", workout["id"])


def test_a_simulated_workout_in_pounds_has_the_kilograms_hevy_would_have(
    user: Caller, account: HevyAccount
) -> None:
    with account.sessions.begin() as session:
        asked = NewProgram("531", default_prefs(FIVE_THREE_ONE, Unit.LB), None)
        proposal = propose(session, account.account_id, "user", asked, NOW)
        assert isinstance(proposal, Proposal)
        assert adopt(session, proposal)
    workout = user.post(SIMULATIONS, {"track": "squat", "result": "as_planned"}).json()
    with account.sessions() as session:
        stored = session.get_one(Proposal, int(workout["proposal_id"]))
        quoted = from_json(Advance, stored.result).state.track(SQUAT).results[0].amrap
    # 205 lb is exactly 92.98643585 kg, and Hevy takes three decimals.
    assert quoted is not None and str(quoted.weight) == "92.986 kg"


def test_a_partial_simulation_leaves_out_the_last_set(demo: HevyAccount) -> None:
    with demo.sessions() as session:
        program = read_current_program(session, demo.account_id)
    assert program is not None
    whole, partial = (
        simulating.simulated_workout(program, SQUAT, result, NOW).exercises[0].sets
        for result in (simulating.SimulatedResult.AS_PLANNED, simulating.SimulatedResult.PARTIAL)
    )
    assert partial == whole[:2]


def test_a_simulation_that_waits_for_a_change_is_made_from_the_plan_after_it(
    user: Caller, demo: HevyAccount
) -> None:
    skip = proposed(demo, Skip(SQUAT), now=datetime.now(UTC))
    with ThreadPoolExecutor(1) as pool:
        with demo.sessions.begin() as session:
            assert adopt(session, session.get_one(Proposal, skip.id), datetime.now(UTC))
            asked = {"track": "squat", "result": "as_planned"}
            answer = pool.submit(user.post, SIMULATIONS, asked)
            wait_for_a_blocked_query(user.database)
        workout = answer.result(timeout=10).json()
    # The sets of the week before are too light for this one.
    assert workout["status"] == "proposed"


def test_only_a_demo_program_takes_a_simulated_workout(user: Caller, account: HevyAccount) -> None:
    asked = {"track": "squat", "result": "as_planned"}
    assert refusal(user.post(SIMULATIONS, asked)) == (409, ["not_demo"], [])
    assert user.read(WORKOUTS)["items"] == []


@pytest.mark.usefixtures("demo")
def test_a_simulated_workout_is_of_a_lift_of_the_program(user: Caller) -> None:
    assert refusal(user.post(SIMULATIONS, {"track": "curl", "result": "partial"})) == NOT_FOUND
    refused = user.post(SIMULATIONS, {"track": "squat", "result": "great"})
    assert refusal(refused) == (422, ["invalid_request"], ["result"])


def test_nothing_kept_of_a_simulated_workout_but_what_the_program_quotes(
    user: Caller, demo: HevyAccount
) -> None:
    before = everything(user.database)
    user.post(SIMULATIONS, {"track": "squat", "result": "partial"})
    after = everything(user.database)
    assert {name for name in after if after[name] != before[name]} == {"workouts"}


def test_the_engines_refusal_to_count_is_not_an_error(
    user: Caller, account: HevyAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: Any) -> Any:
        raise ValueError("too long a line")

    workout = deliver(account, bench("w", 1, "62.5x5"))
    monkeypatch.setattr(calculating, "count_anyway", refuse)
    assert refusal(count(user, workout)) == (422, ["invalid_request"], ["track"])
    assert user.read(path(workout))["status"] == "held"


# Automatic mode


def switched_on(user: Caller, account: HevyAccount) -> None:
    """After a change the user accepted, which wrote to Hevy for the first time."""
    accept_over_http(user, user.propose("/api/v1/program/tracks/deadlift/skip")["id"])
    switch(account, automatic=True)


def last_change(user: Caller) -> tuple[str, str, str | None]:
    change = user.read("/api/v1/changes")["items"][0]
    return change["kind"], change["applied_by"], change["workout_id"]


def test_recalculating_accepts_what_it_judges_in_automatic_mode(
    user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    switched_on(user, account)
    # The routines Ninety knows of are in Hevy too, so they keep their IDs when they are written.
    names = {"exercises": (), "created_at": NOW, "updated_at": NOW}
    hevy.stored_routines += [
        Routine(id=f"user-1-{lift}", title=lift, **names) for lift in (BENCH, SQUAT)
    ]
    hevy.workouts += [
        bench("w1", 1),
        bench("w2", 2),
        hevy_workout("w3", day(3), "80x5, 92.5x5, 105x5", "squat", "user-1-squat"),
    ]
    taken: list[int] = []
    hevy.meanwhile = lambda: taken.append(user.app.state.sessions.kw["bind"].pool.checkedout())
    first, second, third = recalculated(user)
    assert [(one["status"], one["held"]) for one in (first, second, third)] == [
        ("counted", None),
        ("held", "stale"),
        ("counted", None),
    ]
    assert last_change(user) == ("workout", "ninety", third["id"])
    assert taken == [0]


def test_a_workout_the_user_asks_for_again_is_accepted_although_it_was_judged_before(
    user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))
    hevy.workouts[:] = [bench("w", 1)]
    switched_on(user, account)
    # What was rejected for another workout says nothing about this one.
    other = deliver(account, hevy_workout("x", day(1), "80x5", "squat", "user-1-squat"))
    rejected = count(user, other, "squat").json()
    assert user.post(f"/api/v1/proposals/{rejected['id']}/reject").status_code == 200
    [read] = recalculated(user, workout)
    assert read["status"] == "counted"
    assert last_change(user) == ("workout", "ninety", str(workout.id))


def test_a_workout_the_user_has_rejected_is_never_accepted_by_ninety(
    user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    workout = deliver(account, bench("w", 1))
    [proposal] = proposals_of(account, workout)
    switched_on(user, account)
    before = last_change(user)
    assert user.post(f"/api/v1/proposals/{proposal.id}/reject").status_code == 200
    # Also when it is held in between, and is `rejected` no more.
    hevy.workouts[:] = [bench("w", 1, "62.5x5")]
    assert recalculated(user, workout)[0]["held"] == "partial"
    hevy.workouts[:] = [bench("w", 1)]
    [read] = recalculated(user, workout)
    assert read["status"] == "proposed"
    assert user.read(f"/api/v1/proposals/{read['proposal_id']}")["status"] == "pending"
    assert last_change(user) == before
    accept_over_http(user, read["proposal_id"])
    assert last_change(user) == ("workout", "user", str(workout.id))


@pytest.mark.parametrize("by", ["user", "assistant"])
def test_a_rejected_count_by_an_assistant_keeps_ninety_from_accepting_the_workout(
    user: Caller, account: HevyAccount, hevy: Reads, by: SessionKind
) -> None:
    """Whoever rejected it, because nothing says who did."""
    workout = deliver(account, bench("w", 1, "62.5x5"))
    switched_on(user, account)
    before = last_change(user)
    assistant = user.assistant()
    proposal = count(assistant, workout).json()
    rejects = user if by == "user" else assistant
    assert rejects.post(f"/api/v1/proposals/{proposal['id']}/reject").status_code == 200
    hevy.workouts[:] = [bench("w", 1)]
    [read] = recalculated(user, workout)
    assert read["status"] == "proposed"
    assert user.read(f"/api/v1/proposals/{read['proposal_id']}")["status"] == "pending"
    assert last_change(user) == before


def test_an_error_of_ours_while_accepting_leaves_the_answer_and_the_proposal(
    user: Caller, account: HevyAccount, hevy: Reads, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: Any) -> Any:
        raise ValueError("80 kg x 5")

    switched_on(user, account)
    monkeypatch.setattr(automatic, "accept", fail)
    hevy.workouts.append(bench("w", 1))
    [read] = recalculated(user)
    assert read["status"] == "proposed"
    assert user.read(f"/api/v1/proposals/{read['proposal_id']}")["status"] == "pending"


def test_a_dry_run_accepts_nothing_in_automatic_mode(
    user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    switched_on(user, account)
    hevy.workouts.append(bench("w", 1))
    before = everything(user.database)
    assert user.post(DRY_RUNS, {"workout_id": None}).json()["held"] is None
    assert everything(user.database) == before


def test_a_simulated_workout_is_accepted_and_written_in_automatic_mode(
    user: Caller, demo: HevyAccount, hevy: Reads
) -> None:
    switched_on(user, demo)
    for _ in range(2):
        workout = user.post(SIMULATIONS, {"track": "squat", "result": "as_planned"}).json()
        assert (workout["status"], workout["can_count"]) == ("counted", False)
        assert last_change(user) == ("workout", "ninety", workout["id"])
    assert program_state(demo).track(SQUAT).week == 3
    titles = {one.title: one for one in hevy.stored_routines}
    assert titles["Squat"].exercises[0].pinned_notes[0].content.startswith("Cycle 1, week 3")
    assert hevy.workouts == []


def test_nothing_is_open_while_a_simulated_workout_is_written(
    user: Caller, demo: HevyAccount, hevy: Reads, monkeypatch: pytest.MonkeyPatch
) -> None:
    switched_on(user, demo)
    pool, taken = user.app.state.sessions.kw["bind"].pool, []
    send = HevyWritesStub.update_routine

    def look(*arguments: Any) -> None:
        with Session(user.database) as session:
            idle = "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
            idle += " AND state LIKE 'idle in transaction%'"
            taken.append((pool.checkedout(), session.scalar(text(idle))))
        send(*arguments)

    monkeypatch.setattr(HevyWritesStub, "update_routine", look)
    workout = user.post(SIMULATIONS, {"track": "squat", "result": "as_planned"}).json()
    assert workout["status"] == "counted"
    assert taken == [(0, 0)] * len(taken) and taken


def test_a_change_by_ninety_that_the_user_has_undone_is_never_made_again_by_ninety(
    user: Caller, account: HevyAccount
) -> None:
    switched_on(user, account)
    workout = deliver(account, bench("w", 1))
    [change] = [
        one for one in user.read("/api/v1/changes")["items"] if one["applied_by"] == "ninety"
    ]
    assert (user.read(path(workout))["status"], change["can_undo"]) == ("counted", True)
    undone = user.post(f"/api/v1/changes/{change['id']}/undo")
    assert (undone.status_code, undone.json()["applied_by"]) == (201, "user")
    assert program_state(account).track(BENCH).week == 1
    workouts.announce(account.sessions, "w")
    for _ in range(3):
        workouts.drain_for(account, datetime.now(UTC))
    assert user.read(path(workout))["status"] == "undone"
    assert last_change(user) == ("undo", "user", str(workout.id))
    with account.sessions.begin() as session:
        # Undoing wrote the routine as a new one, because Hevy did not have the one of the workout.
        session.execute(
            update(HevyRoutine)
            .where(HevyRoutine.session == BENCH)
            .values(hevy_id="user-1-bench_press")
        )
    [again] = recalculated(user, workout)
    assert again["status"] == "proposed"
    assert last_change(user) == ("undo", "user", str(workout.id))
    accept_over_http(user, again["proposal_id"])
    assert last_change(user) == ("workout", "user", str(workout.id))


@pytest.mark.parametrize("on", [True, False])
def test_a_simulation_before_anything_was_written_or_with_the_switch_off_waits_for_the_user(
    user: Caller, demo: HevyAccount, on: bool
) -> None:
    if on:
        switch(demo, automatic=True)
    else:
        switched_on(user, demo)
        switch(demo)
    workout = user.post(SIMULATIONS, {"track": "squat", "result": "as_planned"}).json()
    assert workout["status"] == "proposed"
    proposal = user.read(f"/api/v1/proposals/{workout['proposal_id']}")
    assert (proposal["status"], proposal["change_id"]) == ("pending", None)
