"""The workout operations over HTTP. How a workout is judged is in `test_judging_workouts.py`."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from ninety_engine.program import TrackSlug
from pydantic import SecretStr
from sqlalchemy import Engine, delete, text, update
from sqlalchemy.orm import Session, sessionmaker

from server.api.routes.programs import MAX_BODY_BYTES
from server.domain.accounts.removing import remove_account
from server.domain.base import Base
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.proposals.calculating import Skip
from server.domain.proposals.models import Proposal
from server.domain.webhooks.models import WebhookRecording
from server.domain.workouts.models import Workout
from server.hevy.api import Workout as HevyWorkout
from server.hevy.errors import HevyError, HevyUnavailable
from server.tests import workouts
from server.tests.accounts import NOW
from server.tests.test_draining_workouts import ScriptedReads
from server.tests.test_hevy_access import REFUSED, ScriptedHevy
from server.tests.test_judging_workouts import (
    count_by_hand,
    proposed,
    switch,
    table,
    turn_down,
)
from server.tests.test_program_routes import Json, preferences
from server.tests.test_proposal_routes import (
    NO_PROGRAM,
    NOT_FOUND,
    Caller,
    Refusal,
    refusal,
)
from server.tests.workouts import (
    accept,
    connect,
    day,
    hevy_workout,
    proposals_of,
    record,
    start_program,
)

WORKOUTS = "/api/v1/workouts"
DRY_RUNS = "/api/v1/dry-runs"
AS_PLANNED = "62.5x5, 70x5, 80x8"
BENCH, SQUAT = TrackSlug("bench_press"), TrackSlug("squat")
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
        for response in (
            stranger.get(f"{WORKOUTS}/{workout_id}"),
            stranger.post(DRY_RUNS, asked),
        ):
            assert refusal(response) == NOT_FOUND
    assert user.read(path(workout))["status"] == "held"


def test_without_a_program_nothing_is_judged(
    app: FastAPI, database: Engine, user: Caller, account: HevyAccount, hevy: Reads
) -> None:
    other = connect(account.sessions, account.reads, "user-2")
    nobody = Caller(app, database, other.account_id, "user")
    for workout_id in (None, "1"):
        assert refusal(nobody.post(DRY_RUNS, {"workout_id": workout_id})) == NO_PROGRAM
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
        ({"status": "proposed"}, (False, False)),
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


# Dry run


@pytest.mark.parametrize("named", [True, False])
def test_while_hevy_cannot_be_asked_nothing_changes(
    app: FastAPI,
    user: Caller,
    account: HevyAccount,
    hevy: Reads,
    named: bool,
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))
    asked = {"workout_id": str(workout.id) if named else None}
    hevy.listing = hevy.failures["w"] = HevyUnavailable("status 503")
    before = everything(user.database)
    assert refusal(user.post(DRY_RUNS, asked)) == UNAVAILABLE
    assert everything(user.database) == before
    app.state.hevy_door = replace(app.state.hevy_door, oauth=ScriptedHevy(REFUSED))
    with account.sessions.begin() as session:
        session.execute(text("UPDATE hevy_connections SET access_expires_at = '2026-01-01'"))
    assert refusal(user.post(DRY_RUNS, asked)) == NOT_CONNECTED
    assert record(account, "w").held == "partial"


@pytest.mark.parametrize("named", [True, False])
def test_no_connection_is_held_while_hevy_answers(
    app: FastAPI,
    user: Caller,
    account: HevyAccount,
    hevy: Reads,
    named: bool,
) -> None:
    workout = deliver(account, bench("w", 1, "62.5x5"))
    taken: list[int] = []
    hevy.meanwhile = lambda: taken.append(app.state.sessions.kw["bind"].pool.checkedout())
    asked = {"workout_id": str(workout.id) if named else None}
    assert user.post(DRY_RUNS, asked).status_code == 200
    assert taken == [0]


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
    assert refusal(user.post(DRY_RUNS, {"workout_id": None})) == UNAVAILABLE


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
