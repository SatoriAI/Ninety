"""From a recorded delivery to a judged workout, when Hevy, the database or Ninety fails, too."""

import logging
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier, BrokenBarrierError, Event, Lock

import pytest
from ninety_engine.program import TrackSlug
from pydantic import SecretStr
from sqlalchemy import Engine, delete, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from server.api.app import hevy_door_for, hevy_for
from server.config.settings import REPOSITORY_ROOT, Settings
from server.domain.accounts.locking import lock_account
from server.domain.accounts.models import Account
from server.domain.accounts.removing import remove_account
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.webhooks.models import WebhookRecording
from server.domain.webhooks.recording import RETENTION
from server.domain.workouts import judging, queueing
from server.domain.workouts.draining import ACCOUNTS_AT_ONCE
from server.domain.workouts.forgetting import delete_records_of_other_workouts
from server.domain.workouts.mapping import as_result
from server.domain.workouts.models import Workout
from server.domain.workouts.queueing import (
    CLAIM_LASTS,
    GIVE_UP_AFTER,
    MOST_AT_ONCE,
    MOST_ATTEMPTS,
    claim,
    claim_for,
    fail,
    queue_deliveries,
)
from server.hevy.api import HevyApi, HevyApiClient
from server.hevy.api import Workout as HevyWorkout
from server.hevy.api_stub import HevyApiStub
from server.hevy.errors import HevyError, HevyUnavailable
from server.tests.accounts import wait_for_a_blocked_query
from server.tests.test_hevy_access import REFUSED, SEALER, ScriptedHevy
from server.tests.test_judging_workouts import count_by_hand, turn_down
from server.tests.workouts import (
    announce,
    connect,
    day,
    drain_for,
    hevy_workout,
    proposals_of,
    record,
    start_program,
)
from server.worker import clean_up, judge_workouts

AS_PLANNED = "62.5x5, 70x5, 80x8"
MINUTE = timedelta(minutes=1)
NOW = day(2)


class ScriptedReads(HevyApiStub):
    """The stub, that can fail for one workout, and does something while the caller waits."""

    def __init__(self) -> None:
        super().__init__()
        self.asked: list[str] = []
        self.failures: dict[str, Exception] = {}
        self.meanwhile: Callable[[], object] = lambda: None

    def workout(self, access: SecretStr, workout_id: str) -> HevyWorkout | None:
        self.asked.append(workout_id)
        self.meanwhile()
        if workout_id in self.failures:
            raise self.failures[workout_id]
        return super().workout(access, workout_id)


@pytest.fixture
def hevy() -> ScriptedReads:
    return ScriptedReads()


@pytest.fixture
def account(sessions: sessionmaker[Session], hevy: ScriptedReads) -> Iterator[HevyAccount]:
    account = connect(sessions, hevy)
    start_program(account)
    yield account
    with sessions.begin() as session:
        session.execute(delete(WebhookRecording))


def train(account: HevyAccount, workout_id: str, on: int = 1, sets: str = AS_PLANNED) -> None:
    """Hevy has it and has announced it."""
    assert isinstance(account.reads, HevyApiStub)
    account.reads.workouts.append(hevy_workout(workout_id, day(on), sets))
    announce(account.sessions, workout_id)


def statuses(sessions: sessionmaker[Session]) -> dict[str | None, str]:
    with sessions() as session:
        return {row.hevy_id: row.status for row in session.scalars(select(Workout))}


# What gets into the queue


@pytest.mark.usefixtures("account")
@pytest.mark.parametrize(
    ("workout_id", "user"),
    [("w", "user-2"), ("a/b", "user-1"), ("w" * 65, "user-1"), ("w w", "user-1")],
)
def test_a_delivery_about_nobody_or_about_no_workout_ends_there(
    sessions: sessionmaker[Session], account: HevyAccount, workout_id: str, user: str
) -> None:
    announce(sessions, workout_id, user)
    train(account, "good")
    drain_for(account, NOW)
    assert statuses(sessions) == {"good": "proposed"}


def test_a_recording_outlives_its_handling_and_the_record_outlives_the_recording(
    account: HevyAccount, hevy: ScriptedReads
) -> None:
    train(account, "w")
    for _ in range(3):
        drain_for(account, NOW)
    assert hevy.asked == ["w"]
    with account.sessions.begin() as session:
        assert len(session.scalars(select(WebhookRecording)).all()) == 1
        session.execute(update(WebhookRecording).values(received_at=day(-300)))
    clean_up.main()
    with account.sessions() as session:
        assert session.scalars(select(WebhookRecording)).all() == []
    assert record(account, "w").status == "proposed"


def test_a_delivery_that_another_process_queues_first_is_queued_once_and_not_looked_at_again(
    account: HevyAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    visits = 0

    def queue_first(session: Session, account_id: int) -> None:
        nonlocal visits
        visits += 1
        lock_account(session, account_id)
        waiting = {"source": "hevy", "status": "queued", "queued_at": NOW}
        session.add(Workout(account_id=account_id, hevy_id="w", verdicts=[], attempts=0, **waiting))
        session.flush()

    monkeypatch.setattr(queueing, "lock_account", queue_first)
    train(account, "w")
    for _ in range(2):
        queue_deliveries(account.sessions, NOW)
    assert (statuses(account.sessions), visits) == ({"w": "queued"}, 1)


def test_an_account_removed_while_its_delivery_is_queued_leaves_nothing(
    account: HevyAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    train(account, "w")

    def remove_first(session: Session, account_id: int) -> None:
        remove_account(session, "user-1")
        lock_account(session, account_id)

    monkeypatch.setattr(queueing, "lock_account", remove_first)
    queue_deliveries(account.sessions, NOW)
    assert statuses(account.sessions) == {}


def test_the_records_of_workouts_that_are_not_ninetys_go_after_14_days_and_the_others_stay(
    account: HevyAccount, hevy: ScriptedReads
) -> None:
    hevy.workouts += [
        hevy_workout("elsewhere", day(1), AS_PLANNED, routine=None),
        hevy_workout("counted", day(1), AS_PLANNED, routine=None),
        hevy_workout("before", day(-1), AS_PLANNED),
        hevy_workout("partial", day(1), "62.5x5"),
        hevy_workout("proposed", day(1), AS_PLANNED),
    ]
    names = {"elsewhere", "counted", "before", "partial", "proposed", "gone", "gone-since"}
    for name in names - {"gone-since"}:
        announce(account.sessions, name)
    drain_for(account, NOW)
    # A proposal to count it was made and expired.
    count_by_hand(account, record(account, "counted"), "assistant", TrackSlug("squat"))

    with account.sessions.begin() as session:
        # Read once, asked for again, and not in Hevy any more.
        session.add(
            Workout(
                account_id=account.account_id,
                source="hevy",
                hevy_id="gone-since",
                started_at=day(1),
                status="failed",
                session="squat",
                verdicts=[],
                recorded_at=NOW,
                attempts=0,
            )
        )

    def clean(now: datetime) -> set[str | None]:
        with account.sessions.begin() as session:
            delete_records_of_other_workouts(session, now)
        return set(statuses(account.sessions))

    late = NOW + RETENTION + MINUTE
    # A delivery that is still recorded would be read again.
    assert clean(late) == names
    with account.sessions.begin() as session:
        session.execute(delete(WebhookRecording))
    assert clean(NOW + RETENTION) == names
    assert clean(late) == names - {"elsewhere", "before", "gone"}


def test_the_daily_clean_up_deletes_the_recording_and_the_record_in_one_run(
    account: HevyAccount, hevy: ScriptedReads
) -> None:
    hevy.workouts.append(hevy_workout("w", day(1), AS_PLANNED, routine=None))
    announce(account.sessions, "w")
    drain_for(account, NOW)
    clean_up.main()
    assert statuses(account.sessions) == {"w": "held"}
    with account.sessions.begin() as session:
        session.execute(update(WebhookRecording).values(received_at=day(-300)))
    clean_up.main()
    assert statuses(account.sessions) == {}


def test_workouts_that_were_read_before_are_claimed_the_oldest_first(
    account: HevyAccount, hevy: ScriptedReads, monkeypatch: pytest.MonkeyPatch
) -> None:
    for on in (4, 3, 2, 1):
        train(account, f"w{on}", on)
    drain_for(account, NOW)
    [proposal] = proposals_of(account, record(account, "w1"))
    turn_down(account, proposal, NOW)
    # As when a backlog is longer than one claim.
    monkeypatch.setattr(queueing, "MOST_AT_ONCE", 1)
    for _ in range(3):
        drain_for(account, NOW)
    assert hevy.asked[4:] == ["w2", "w3", "w4"]
    assert statuses(account.sessions) == {
        "w1": "rejected",
        "w2": "proposed",
        "w3": "held",
        "w4": "held",
    }


# When Hevy fails


def test_a_workout_waits_as_long_again_while_hevy_does_not_answer(
    account: HevyAccount, hevy: ScriptedReads
) -> None:
    train(account, "w")
    hevy.failures["w"] = HevyUnavailable("status 503")
    now, waits = NOW, []
    # More rounds than there are waits in 24 hours.
    for _ in range(40):
        drain_for(account, now)
        waiting = record(account, "w")
        if waiting.not_before is None:
            break
        assert (waiting.status, waiting.attempts) == ("queued", 0)
        waits.append(waiting.not_before - now)
        drain_for(account, waiting.not_before - timedelta(seconds=1))
        assert len(hevy.asked) == len(waits)
        now = waiting.not_before
    assert waiting.status == "failed"
    assert waits[:7] == [MINUTE * minutes for minutes in (1, 1, 2, 4, 8, 16, 32)]
    assert set(waits[7:]) == {timedelta(hours=1)}
    assert now - NOW >= GIVE_UP_AFTER
    drain_for(account, now + timedelta(days=1))
    assert len(hevy.asked) == len(waits) + 1


def test_a_rate_limit_is_waited_for_and_nothing_else_of_the_account_is_asked(
    account: HevyAccount, hevy: ScriptedReads
) -> None:
    for name in ("w1", "w2", "w3"):
        train(account, name)
    hevy.failures["w2"] = HevyUnavailable("status 429", wait=5 * MINUTE)
    drain_for(account, NOW)
    assert hevy.asked == ["w1", "w2"]
    assert statuses(account.sessions) == {"w1": "proposed", "w2": "queued", "w3": "queued"}
    assert {record(account, name).not_before for name in ("w2", "w3")} == {NOW + 5 * MINUTE}
    del hevy.failures["w2"]
    drain_for(account, NOW + 5 * MINUTE)
    assert statuses(account.sessions) == {"w1": "proposed", "w2": "held", "w3": "held"}


@pytest.mark.parametrize("failure", [HevyError("status 400"), None])
def test_a_workout_hevy_refuses_or_does_not_have_failed_and_the_next_is_read(
    account: HevyAccount, hevy: ScriptedReads, failure: HevyError | None
) -> None:
    if failure is not None:
        hevy.failures["gone"] = failure
    announce(account.sessions, "gone")
    train(account, "w")
    drain_for(account, NOW)
    assert statuses(account.sessions) == {"gone": "failed", "w": "proposed"}
    gone = record(account, "gone")
    assert (gone.started_at, gone.held, gone.verdicts) == (None, None, [])
    drain_for(account, NOW + timedelta(days=1))
    assert hevy.asked == ["gone", "w"]


def test_without_access_to_hevy_every_workout_failed_and_hevy_is_asked_nothing(
    sessions: sessionmaker[Session], account: HevyAccount, hevy: ScriptedReads
) -> None:
    lost = HevyAccount(
        account.account_id, sessions, ScriptedHevy(REFUSED), account.sealer, account.reads
    )
    with sessions.begin() as session:
        session.execute(text("UPDATE hevy_connections SET access_expires_at = '2026-01-01'"))
    for name in ("w1", "w2"):
        train(account, name)
    drain_for(lost, NOW)
    assert (statuses(sessions), hevy.asked) == ({"w1": "failed", "w2": "failed"}, [])


# When Ninety fails


def test_an_error_of_ours_is_tried_again_a_few_times_and_stops_nothing_else(
    account: HevyAccount,
    hevy: ScriptedReads,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def break_at_the_bad_one(read: HevyWorkout, *others: object) -> object:
        if read.id == "bad":
            raise ValueError("80 kg x 5")
        return as_result(read, *others)  # type: ignore[arg-type]

    monkeypatch.setattr(judging, "as_result", break_at_the_bad_one)
    train(account, "bad")
    train(account, "good", on=2)
    now = day(3)
    for attempt in range(1, MOST_ATTEMPTS + 1):
        drain_for(account, now)
        bad = record(account, "bad")
        assert (bad.status, bad.attempts, bad.not_before) == ("queued", attempt, now + CLAIM_LASTS)
        now += CLAIM_LASTS
    assert record(account, "good").status == "proposed"
    drain_for(account, now)
    assert record(account, "bad").status == "failed"
    assert hevy.asked.count("bad") == MOST_ATTEMPTS
    assert "Judging a workout failed: ValueError" in caplog.text
    assert "80 kg" not in caplog.text


def test_an_account_whose_tokens_do_not_open_does_not_stop_the_others(
    account: HevyAccount, hevy: ScriptedReads, caplog: pytest.LogCaptureFixture
) -> None:
    broken = connect(account.sessions, hevy, "user-2")
    with account.sessions.begin() as session:
        damage = "UPDATE hevy_connections SET sealed_tokens = 'x' WHERE account_id = :account"
        session.execute(text(damage), {"account": broken.account_id})
    announce(account.sessions, "theirs", "user-2")
    train(account, "w")
    with caplog.at_level(logging.ERROR):
        drain_for(account, NOW)
    assert statuses(account.sessions) == {"theirs": "queued", "w": "proposed"}
    assert "Reading workouts failed: DamagedTokens" in caplog.text


# How it goes about it


def test_no_transaction_is_open_while_hevy_answers(
    account: HevyAccount, hevy: ScriptedReads
) -> None:
    taken: list[int] = []
    hevy.meanwhile = lambda: taken.append(account.sessions.kw["bind"].pool.checkedout())
    train(account, "w")
    drain_for(account, NOW)
    assert taken == [0]


def test_only_so_many_accounts_are_read_at_once(
    sessions: sessionmaker[Session], account: HevyAccount, hevy: ScriptedReads
) -> None:
    for number in range(ACCOUNTS_AT_ONCE * 2):
        connect(sessions, hevy, f"crowd-{number}")
        announce(sessions, "w", f"crowd-{number}")
    lock, full = Lock(), Barrier(ACCOUNTS_AT_ONCE)
    now_reading, most = 0, 0

    def look() -> None:
        nonlocal now_reading, most
        with lock:
            now_reading += 1
            most = max(most, now_reading)
        try:
            full.wait(timeout=5)
            # Long enough for one more to come in, if it could.
            time.sleep(0.05)
        except BrokenBarrierError:
            pass
        with lock:
            now_reading -= 1

    hevy.meanwhile = look
    drain_for(account, NOW)
    assert (most, len(hevy.asked)) == (ACCOUNTS_AT_ONCE, ACCOUNTS_AT_ONCE * 2)


def test_what_one_process_claims_no_other_gets_until_the_claim_is_over(
    account: HevyAccount,
) -> None:
    for number in range(MOST_AT_ONCE + 1):
        announce(account.sessions, f"w{number}")
    queue_deliveries(account.sessions, NOW)
    with account.sessions.begin() as one, account.sessions.begin() as other:
        other.execute(text("SET LOCAL lock_timeout = '1s'"))
        first, second = claim(one, NOW), claim(other, NOW)
    # In the order they were announced in.
    assert [row.hevy_id for row in first] == [f"w{number}" for number in range(MOST_AT_ONCE)]
    assert [row.hevy_id for row in second] == [f"w{MOST_AT_ONCE}"]
    with account.sessions.begin() as session:
        assert claim(session, NOW + CLAIM_LASTS - MINUTE) == []
        assert claim(session, NOW + CLAIM_LASTS) == first


def test_what_waits_for_an_account_is_taken_as_it_is_once_others_have_let_go_of_it(
    account: HevyAccount, database: Engine
) -> None:
    for name in ("back-in-the-queue", "just-failed"):
        announce(account.sessions, name)
    queue_deliveries(account.sessions, NOW)
    back, failed = (record(account, name) for name in ("back-in-the-queue", "just-failed"))
    with account.sessions.begin() as session:
        fail(session, back.id)

    def take() -> list[int]:
        with account.sessions.begin() as session:
            return [one.id for one in claim_for(session, account.account_id, NOW, 10)]

    with ThreadPoolExecutor(1) as pool:
        with account.sessions.begin() as session:
            # As when a proposal ends that it waited for.
            lock_account(session, account.account_id)
            again = {"status": "queued", "queued_at": NOW}
            session.execute(update(Workout).where(Workout.id == back.id).values(**again))
            taken = pool.submit(take)
            wait_for_a_blocked_query(database)
        assert taken.result(timeout=10) == [back.id, failed.id]
        with account.sessions.begin() as session:
            # The worker says so without the lock of the account.
            fail(session, failed.id)
            taken = pool.submit(take)
            wait_for_a_blocked_query(database)
        assert taken.result(timeout=10) == [back.id]


def test_a_simulated_workout_is_never_asked_of_hevy(
    account: HevyAccount, hevy: ScriptedReads
) -> None:
    with account.sessions.begin() as session:
        simulated = {"source": "demo", "status": "queued", "queued_at": NOW, "started_at": NOW}
        session.add(Workout(account_id=account.account_id, verdicts=[], attempts=0, **simulated))
    drain_for(account, NOW)
    with account.sessions.begin() as session:
        assert claim_for(session, account.account_id, NOW, 10) == []
    assert hevy.asked == []


def test_a_workout_settled_while_hevy_was_failing_stays_settled(
    account: HevyAccount, hevy: ScriptedReads
) -> None:
    def settle() -> None:
        values = {"status": "counted", "queued_at": None, "not_before": None}
        with account.sessions.begin() as session:
            session.execute(update(Workout).values(started_at=NOW, attempts=0, **values))

    train(account, "w")
    hevy.meanwhile = settle
    for failure in (HevyUnavailable("status 503"), HevyError("status 400")):
        hevy.failures["w"] = failure
        with account.sessions.begin() as session:
            session.execute(update(Workout).values(status="queued", queued_at=NOW))
        drain_for(account, NOW)
        assert record(account, "w").status == "counted"


def test_an_account_removed_while_hevy_answers_leaves_nothing(
    account: HevyAccount, hevy: ScriptedReads, caplog: pytest.LogCaptureFixture
) -> None:
    def remove() -> None:
        with account.sessions.begin() as session:
            remove_account(session, "user-1")

    train(account, "w")
    hevy.meanwhile = remove
    drain_for(account, NOW)
    with account.sessions() as session:
        assert session.scalars(select(Account)).all() == []
    assert [one for one in caplog.records if one.levelno >= logging.ERROR] == []


# The process


def test_the_worker_goes_on_after_the_database_failed_and_stops_when_told(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(judge_workouts, "PAUSE_SECONDS", 0)
    stop, calls = Event(), []

    def work(now: datetime) -> None:
        calls.append(now)
        if len(calls) == 1:
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))
        stop.set()

    judge_workouts.run(work, stop)
    assert len(calls) == 2
    assert "The database failed the worker: OperationalError" in caplog.text


def test_the_worker_process_judges_and_stops_cleanly_on_sigterm(account: HevyAccount) -> None:
    announce(account.sessions, "w")
    # Without the ID of an OAuth app it has a stand-in for Hevy, which has no workout.
    environment = {**os.environ, "ENVIRONMENT": "local", "HEVY_CLIENT_ID": ""}
    worker = subprocess.Popen(
        [sys.executable, "-m", "server.worker.judge_workouts"],
        cwd=REPOSITORY_ROOT,
        env=environment,
    )
    try:
        deadline = time.monotonic() + 30
        while not statuses(account.sessions):
            assert worker.poll() is None and time.monotonic() < deadline
            time.sleep(0.05)
        worker.send_signal(signal.SIGTERM)
        assert worker.wait(timeout=30) == 0
    finally:
        worker.kill()


def reads_of(settings: Settings) -> HevyApi:
    return hevy_door_for(hevy_for(settings), SEALER).reads(1)


def test_only_a_run_with_an_oauth_app_asks_the_real_hevy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("ENVIRONMENT", "local")
    monkeypatch.delenv("HEVY_CLIENT_ID", raising=False)
    assert isinstance(reads_of(Settings()), HevyApiStub)
    monkeypatch.setenv("HEVY_CLIENT_ID", "made-up-id")
    monkeypatch.setenv("HEVY_CLIENT_SECRET", "made-up-secret")
    assert isinstance(reads_of(Settings()), HevyApiClient)
