"""Deleting an account: nothing is left, whatever is going on, and nobody else is touched."""

import logging
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, delete, func, inspect, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts import removing, signing_in
from server.domain.accounts.locking import AccountGone
from server.domain.accounts.models import Account, AccountSession, HevyConnection, SignIn
from server.domain.accounts.removing import delete_account, remove_account
from server.domain.accounts.sessions import find_session
from server.domain.changes.undoing import undo
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.hevy_routines.describing import exercises_of
from server.domain.proposals.calculating import Skip
from server.domain.settings.switches import Switches, replace_switches
from server.domain.webhooks.models import WebhookRecording
from server.domain.webhooks.recording import record_webhook
from server.hevy.contents import RoutineContent
from server.hevy.oauth_stub import HevyOAuthStub
from server.tests.accounts import add_account, add_token, wait_for_a_blocked_query
from server.tests.test_accepting import BENCH, DEMO, MINUTE, SQUAT, World
from server.tests.test_assistants import approved, connected
from server.tests.test_hevy_access import SEALER
from server.tests.test_workouts_and_changes import done_as_planned
from server.tests.workouts import drain_for
from server.worker import clean_up

ACCOUNT = "/api/v1/account"
DAY = timedelta(days=1)
VERIFIER = "v" * 43


@pytest.fixture(autouse=True)
def nothing_left(sessions: sessionmaker[Session]) -> None:
    """The recordings of the tests before, which belong to nobody."""
    with sessions.begin() as session:
        session.execute(delete(WebhookRecording))


def rows(sessions: sessionmaker[Session]) -> dict[str, set[str]]:
    """Every row of every table there is in the database, whether a model declares it or not."""
    with sessions() as session:
        tables = inspect(session.connection()).get_table_names()
        return {
            table: set(session.scalars(text(f'SELECT "{table}"::text FROM "{table}"')))
            for table in tables
            if table != "alembic_version"
        }


def start_sign_in(sessions: sessionmaker[Session], user: str) -> str:
    """As far as Hevy's callback goes. Returns the code for the session."""
    now, hevy = datetime.now(UTC), HevyOAuthStub("http://hevy.test")
    with sessions.begin() as session:
        url = signing_in.start_sign_in(
            session, hevy, signing_in.challenge_of(VERIFIER), now
        ).consent_url
    state = url.partition("state=")[2]
    code = signing_in.complete_authorization(
        sessions, hevy, SEALER, now, state=state, code=hevy.approve(user), error=None
    )
    assert isinstance(code, SecretStr)
    return code.get_secret_value()


def everything(sessions: sessionmaker[Session], user: str) -> World:
    """An account with a row in every table. A table that is new needs one here, and is then deleted
    with the account or fails the tests below."""
    world = World(sessions, user).with_program()
    account = world.gate.account
    world.now += timedelta(hours=1)
    done = done_as_planned(world, SQUAT, "Squat", world.now - MINUTE, name=f"{user}-w")
    world.hevy.workouts.append(done)
    with sessions.begin() as session:
        body = f'{{"workoutId": "{done.id}", "userId": "{user}"}}'.encode()
        record_webhook(session, body, [], True)
    drain_for(account, world.now)
    assert world.accept(world.propose(Skip(BENCH))) is None
    with sessions.begin() as session:
        add_token(session, world.account)
        add_token(session, world.account, "assistant")
        replace_switches(session, world.account, Switches(paused=True))
    start_sign_in(sessions, user)
    # An assistant that is connected, and an approval whose code nobody has exchanged yet.
    connected(sessions, world.account)
    approved(sessions, world.account)
    return world


def test_nothing_of_the_account_is_left_in_any_table_and_every_other_row_is(
    sessions: sessionmaker[Session],
) -> None:
    mine = everything(sessions, "user-1")
    before = rows(sessions)
    empty = [table for table, found in before.items() if not found]
    assert empty == [], "Give the account of `everything` a row in each table"
    everything(sessions, "user-2")
    both = rows(sessions)
    delete_account(sessions, mine.account)
    assert rows(sessions) == {table: both[table] - before[table] for table in both}


def test_a_deletion_that_fails_deletes_nothing(sessions: sessionmaker[Session]) -> None:
    world = everything(sessions, "user-1")
    before = rows(sessions)
    with pytest.raises(ZeroDivisionError), sessions.begin() as session:
        remove_account(session, world.account)
        raise ZeroDivisionError
    assert rows(sessions) == before


def test_hevy_keeps_everything_and_is_not_asked(sessions: sessionmaker[Session]) -> None:
    world = World(sessions).with_program()
    routines, folders = list(world.hevy.stored_routines), list(world.hevy.folders)
    world.hevy.before = lambda: pytest.fail("Hevy must not be asked")
    delete_account(sessions, world.account)
    assert world.writes.calls == []
    assert (world.hevy.stored_routines, world.hevy.folders) == (routines, folders)


def test_signing_in_again_makes_a_new_and_empty_account(sessions: sessionmaker[Session]) -> None:
    world = everything(sessions, "user-1")
    delete_account(sessions, world.account)
    code = start_sign_in(sessions, "user-1")
    with sessions.begin() as session:
        issued = signing_in.finish_sign_in(session, code, VERIFIER, datetime.now(UTC))
        assert issued is not None
        assert issued.session.account_id != world.account
    filled = {table for table, found in rows(sessions).items() if found}
    assert filled == {"accounts", "hevy_connections", "sessions"}


def test_what_hevy_announces_afterwards_is_not_recorded(sessions: sessionmaker[Session]) -> None:
    world = World(sessions)
    delete_account(sessions, world.account)
    with sessions.begin() as session:
        record_webhook(session, b'{"workoutId": "x", "userId": "user-1"}', [], True)
    assert not any(rows(sessions).values())


# While something is going on


def deleting(threads: ThreadPoolExecutor, world: World, engine: Engine) -> "Future[None]":
    """Begin a deletion that has to wait."""
    running = threads.submit(delete_account, world.sessions, world.account)
    wait_for_a_blocked_query(engine)
    assert not running.done()
    return running


@pytest.mark.parametrize("call", ["folder", "create", "update"])
def test_a_write_that_is_on_its_way_ends_before_the_deletion_and_none_follows(
    sessions: sessionmaker[Session], database: Engine, call: str
) -> None:
    world = World(sessions)
    proposal = world.propose(DEMO)
    waiting: list[Future[None]] = []

    with ThreadPoolExecutor(1) as threads:

        def delete_now(name: str) -> None:
            if name == call and not waiting:
                waiting.append(deleting(threads, world, database))

        world.writes.meanwhile = delete_now
        with pytest.raises(AccountGone):
            world.accept(proposal)
        waiting[0].result(30)
    # The one that had begun is the last.
    assert world.writes.calls[-1] == call
    assert world.writes.calls.count(call) == 1
    assert not any(rows(sessions).values())


def test_a_routine_read_while_the_account_is_deleted_is_not_written(
    sessions: sessionmaker[Session],
) -> None:
    world = World(sessions).with_program()
    proposal = world.propose(Skip(SQUAT))
    world.accept(proposal)
    change = world.change(proposal).id
    world.writes.calls.clear()
    reads = iter(range(10))

    def delete_at_the_second() -> None:
        # The first says that Hevy can be reached, the second what the routine holds.
        if next(reads) == 1:
            delete_account(sessions, world.account)

    world.hevy.before = delete_at_the_second
    with pytest.raises(AccountGone):
        undo(world.gate, change, "user", world.clock)
    assert world.writes.calls == []
    assert not any(rows(sessions).values())


def test_a_write_is_checked_after_whatever_takes_time_before_it(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World(sessions).with_program()
    gate, routine, ask = world.gate, world.ours()["Squat"], HevyAccount.ask
    assert routine.folder_id is not None
    content = RoutineContent("Squat", routine.folder_id, exercises_of(routine))

    def ask_late(account: HevyAccount, now: datetime, question: Any) -> Any:
        """Refreshing a token can take half a minute."""

        def late(access: SecretStr) -> Any:
            delete_account(sessions, world.account)
            return question(access)

        return ask(account, now, late)

    monkeypatch.setattr(HevyAccount, "ask", ask_late)
    with pytest.raises(AccountGone):
        gate.rewrite_routine(routine.id, content, world.now)
    assert world.writes.calls == []


def test_two_writes_for_one_account_do_not_wait_for_each_other(
    sessions: sessionmaker[Session],
) -> None:
    world = World(sessions).with_program()
    bench = world.ours()["Bench press"]
    assert bench.folder_id is not None
    content = RoutineContent("Bench press", bench.folder_id, exercises_of(bench))

    def another(_: str) -> None:
        world.writes.meanwhile = lambda _: None
        world.gate.rewrite_routine(bench.id, content, world.now)

    world.writes.meanwhile = another
    proposal = world.propose(Skip(SQUAT))
    assert world.accept(proposal) is None
    assert world.ended(proposal) == {SQUAT: ("written", None)}


def test_a_write_that_finds_a_deletion_under_way_waits_for_how_it_ends(
    sessions: sessionmaker[Session],
) -> None:
    world = World(sessions).with_program()
    proposal = world.propose(Skip(SQUAT))
    with sessions() as deletion:
        name = {"name": removing.lock_name(world.account)}
        deletion.execute(removing.NO_WRITE_IS_SENT, name)
        assert world.accept(proposal) is None
        deletion.rollback()
    assert (world.writes.calls, world.ended(proposal)) == ([], {SQUAT: ("pending", None)})
    assert world.accept(proposal) is None
    assert world.ended(proposal) == {SQUAT: ("written", None)}


def test_a_write_for_one_account_holds_up_the_deletion_of_no_other(
    sessions: sessionmaker[Session],
) -> None:
    writing, leaving = World(sessions), World(sessions, "user-2")
    with (
        ThreadPoolExecutor(1) as threads,
        removing.sending_a_write(sessions, writing.account),
    ):
        threads.submit(delete_account, sessions, leaving.account).result(5)
    with sessions() as session:
        assert session.scalars(select(Account.id)).all() == [writing.account]


def test_a_delivery_that_is_being_recorded_goes_with_the_account(
    sessions: sessionmaker[Session], database: Engine
) -> None:
    world = World(sessions)
    with ThreadPoolExecutor(1) as threads:
        with sessions.begin() as session:
            record_webhook(session, b'{"workoutId": "x", "userId": "user-1"}', [], True)
            waiting = deleting(threads, world, database)
        waiting.result(30)
    assert not any(rows(sessions).values())


def test_a_sign_in_that_is_being_finished_goes_with_the_account(
    sessions: sessionmaker[Session], database: Engine
) -> None:
    world = World(sessions)
    code = start_sign_in(sessions, "user-1")
    now = datetime.now(UTC)
    with ThreadPoolExecutor(1) as threads:
        with sessions.begin() as session:
            issued = signing_in.finish_sign_in(session, code, VERIFIER, now)
            assert issued is not None
            waiting = deleting(threads, world, database)
        waiting.result(30)
    with sessions() as session:
        assert find_session(session, issued.token.get_secret_value(), now) is None
    assert not any(rows(sessions).values())


def test_two_deletions_at_once_are_one_and_leave_a_new_account_alone(
    sessions: sessionmaker[Session], database: Engine
) -> None:
    world = World(sessions)
    with ThreadPoolExecutor(1) as threads:
        with sessions.begin() as session:
            remove_account(session, world.account)
            second = deleting(threads, world, database)
        with pytest.raises(AccountGone):
            second.result(30)
    with sessions.begin() as session:
        again = add_account(session, "user-1")
    with pytest.raises(AccountGone):
        delete_account(sessions, world.account)
    with sessions() as session:
        assert session.scalars(select(Account.id)).all() == [again]


# After 30 days without access


def test_the_clean_up_deletes_an_account_30_days_after_access_was_lost(
    sessions: sessionmaker[Session], caplog: pytest.LogCaptureFixture
) -> None:
    now = datetime.now(UTC)
    worlds = [World(sessions, f"user-{number}") for number in range(3)]
    nothing = {"sealed_tokens": None, "key_id": None, "access_expires_at": None}
    for world, lost in zip(worlds, (30 * DAY, 30 * DAY - MINUTE, None), strict=True):
        if lost is not None:
            with sessions.begin() as session:
                session.execute(
                    update(HevyConnection)
                    .where(HevyConnection.account_id == world.account)
                    .values(**nothing, lost_at=now - lost)
                )
    clean_up.main()
    with sessions() as session:
        left = session.scalars(select(Account.id).order_by(Account.id)).all()
    assert left == [world.account for world in worlds[1:]]
    assert f"Account {worlds[0].account} was deleted: Hevy access was lost" in caplog.text


def test_an_account_that_is_gone_does_not_keep_the_clean_up_from_the_others(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime.now(UTC)
    worlds = [World(sessions, f"user-{number}") for number in range(2)]
    nothing = {"sealed_tokens": None, "key_id": None, "access_expires_at": None}
    with sessions.begin() as session:
        session.execute(update(HevyConnection).values(**nothing, lost_at=now - 31 * DAY))
    left = [world.account for world in worlds]

    def deleted_just_before(session: Session, account_id: int, **asked: Any) -> None:
        if len(left) == 2:
            left.remove(account_id)
            delete_account(sessions, account_id)
        remove_account(session, account_id, **asked)

    monkeypatch.setattr(removing, "remove_account", deleted_just_before)
    removing.delete_abandoned_accounts(sessions, now)
    with sessions() as session:
        assert session.scalars(select(Account.id)).all() == []


def test_an_account_that_signs_in_while_it_is_cleaned_up_stays(
    sessions: sessionmaker[Session], database: Engine
) -> None:
    world = World(sessions)
    now = datetime.now(UTC)
    nothing = {"sealed_tokens": None, "key_id": None, "access_expires_at": None}
    with sessions.begin() as session:
        session.execute(update(HevyConnection).values(**nothing, lost_at=now - 31 * DAY))
    code = start_sign_in(sessions, "user-1")
    with ThreadPoolExecutor(1) as threads:
        with sessions.begin() as session:
            assert signing_in.finish_sign_in(session, code, VERIFIER, now) is not None
            cleaning = threads.submit(clean_up.main)
            wait_for_a_blocked_query(database)
        cleaning.result(30)
    with sessions() as session:
        assert session.scalars(select(Account.id)).all() == [world.account]
        assert session.scalar(select(HevyConnection.lost_at)) is None
        assert session.scalar(select(func.count()).select_from(AccountSession)) == 1


def test_a_clean_up_never_waits_for_a_deletion_that_waits_for_it(
    sessions: sessionmaker[Session], database: Engine
) -> None:
    """Both delete the expired recording and the expired sign-in of one user."""
    world = World(sessions)
    old = datetime.now(UTC) - 20 * DAY
    start_sign_in(sessions, "user-1")
    with sessions.begin() as session:
        recording = WebhookRecording(body=b"", headers=[], hevy_user_id="user-1", received_at=old)
        session.add(recording)
        session.execute(update(SignIn).values(expires_at=old))
    with ThreadPoolExecutor(1) as threads:
        with sessions.begin() as session:
            # The deletion has the sign-in, and goes for the recording next.
            session.execute(delete(SignIn))
            cleaning = threads.submit(clean_up.main)
            wait_for_a_blocked_query(database)
            session.execute(text("SET LOCAL lock_timeout = '2s'"))
            session.execute(delete(WebhookRecording))
            session.execute(delete(Account).where(Account.id == world.account))
        cleaning.result(30)
    assert not any(rows(sessions).values())


# Over HTTP


@pytest.fixture
def account(app: FastAPI, sessions: sessionmaker[Session]) -> tuple[int, dict[str, TestClient]]:
    with sessions.begin() as session:
        account_id = add_account(session)
        tokens = {
            "user": add_token(session, account_id),
            "assistant": add_token(session, account_id, "assistant"),
        }
    clients = {
        kind: TestClient(app, headers={"Authorization": f"Bearer {token}"})
        for kind, token in tokens.items()
    }
    return account_id, clients


def test_a_user_deletes_the_account_and_every_token_is_refused_from_then_on(
    account: tuple[int, dict[str, TestClient]],
    sessions: sessionmaker[Session],
    caplog: pytest.LogCaptureFixture,
) -> None:
    account_id, clients = account
    answer = clients["user"].delete(ACCOUNT)
    assert (answer.status_code, answer.content) == (204, b"")
    assert not any(rows(sessions).values())
    for client in clients.values():
        again = client.delete(ACCOUNT)
        assert (again.status_code, again.json()["codes"]) == (401, ["unauthorized"])
    messages = [one.getMessage() for one in caplog.records if one.name.startswith("server")]
    # The server's log begins at warnings.
    assert messages == [f"Account {account_id} was deleted"]
    assert caplog.records[0].levelno >= logging.WARNING


def test_an_assistant_and_a_stranger_delete_nothing(
    account: tuple[int, dict[str, TestClient]], sessions: sessionmaker[Session], app: FastAPI
) -> None:
    before = rows(sessions)
    refused = account[1]["assistant"].delete(ACCOUNT)
    assert (refused.status_code, refused.json()["codes"]) == (403, ["assistant_not_allowed"])
    assert TestClient(app).delete(ACCOUNT).status_code == 401
    assert rows(sessions) == before


@pytest.mark.parametrize(
    ("operation", "path"),
    [
        ("proposals.accept", "/api/v1/proposals/1/accept"),
        ("changes.undo", "/api/v1/changes/1/undo"),
    ],
)
def test_an_account_deleted_right_after_a_change_is_signed_out(
    account: tuple[int, dict[str, TestClient]],
    sessions: sessionmaker[Session],
    monkeypatch: pytest.MonkeyPatch,
    operation: str,
    path: str,
) -> None:
    def done(*_: object) -> int | None:
        delete_account(sessions, account[0])
        return 1 if operation == "changes.undo" else None

    monkeypatch.setattr(f"server.api.routes.{operation}", done)
    answer = account[1]["user"].post(path)
    assert (answer.status_code, answer.json()["codes"]) == (401, ["unauthorized"])


def test_an_account_deleted_during_the_request_is_answered_like_one_without_a_session(
    account: tuple[int, dict[str, TestClient]], monkeypatch: pytest.MonkeyPatch
) -> None:
    def gone(*_: object) -> None:
        raise AccountGone

    monkeypatch.setattr("server.api.routes.account.delete_everything", gone)
    assert account[1]["user"].delete(ACCOUNT).status_code == 401
