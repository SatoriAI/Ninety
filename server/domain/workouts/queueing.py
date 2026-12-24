"""The workouts that wait to be judged: how they get into the queue, are claimed, and leave it
without having been judged."""

from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, Select, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.locking import AccountGone, lock_account
from server.domain.accounts.models import Account
from server.domain.webhooks.models import WebhookRecording
from server.domain.workouts.following import NOT_QUEUED
from server.domain.workouts.models import Workout
from server.hevy.api import PATH_ID

# How many workouts one claim takes, so that a crowd of them is not kept from the next process.
MOST_AT_ONCE = 20
# When a claimed workout is free again if nobody settled it: its process died, or an error of ours
# stopped it. Longer than reading `MOST_AT_ONCE` workouts takes.
CLAIM_LASTS = timedelta(minutes=10)
# How often it is claimed before it counts as one that cannot be read.
MOST_ATTEMPTS = 5
# While Hevy does not answer, a workout waits as long again as it has already, within these.
SHORTEST_WAIT = timedelta(minutes=1)
LONGEST_WAIT = timedelta(hours=1)
# After this, only the user asks for it again.
GIVE_UP_AFTER = timedelta(hours=24)


@dataclass(frozen=True)
class Claimed:
    id: int
    account_id: int
    hevy_id: str
    queued_at: datetime


def queue_deliveries(
    sessions: sessionmaker[Session], now: datetime, account_id: int | None = None
) -> None:
    """Make a record of each workout Hevy has announced and Ninety does not know, for one account or
    for all. The record is what says that a delivery was handled, so the recording stays as it is
    until it is 14 days old."""
    recorded = exists().where(
        Workout.account_id == Account.id, Workout.hevy_id == WebhookRecording.hevy_workout_id
    )
    announced = (
        select(Account.id, WebhookRecording.hevy_workout_id)
        .join(Account, Account.hevy_user_id == WebhookRecording.hevy_user_id)
        # Any other text is no workout, and cannot be asked for.
        .where(WebhookRecording.hevy_workout_id.regexp_match(f"^{PATH_ID.pattern}$"), ~recorded)
        .group_by(Account.id, WebhookRecording.hevy_workout_id)
        .order_by(func.min(WebhookRecording.id))
    )
    if account_id is not None:
        announced = announced.where(Account.id == account_id)
    with sessions.begin() as session:
        deliveries = session.execute(announced).all()
    for owner, hevy_id in deliveries:
        with suppress(AccountGone), sessions.begin() as session:
            lock_account(session, owner)
            assert hevy_id is not None  # For the type checker: null matches no pattern.
            add_record(session, owner, hevy_id, now)


def add_record(session: Session, account_id: int, hevy_id: str, now: datetime) -> None:
    """`queued`, unless there is a record of the workout already. The account is locked."""
    session.execute(
        insert(Workout)
        .values(
            account_id=account_id,
            source="hevy",
            hevy_id=hevy_id,
            status="queued",
            verdicts=[],
            recorded_at=now,
            queued_at=now,
            attempts=0,
        )
        .on_conflict_do_nothing(constraint="one_record_per_workout")
    )


def claim(session: Session, now: datetime) -> list[Claimed]:
    """Take the workouts that are due, for one process alone while the claim lasts."""
    due = (
        select(Workout)
        .where(
            Workout.status == "queued",
            # A simulated workout is judged by whoever made it. There is nothing to read.
            Workout.source == "hevy",
            or_(Workout.not_before.is_(None), Workout.not_before <= now),
        )
        # Those that were read before, the oldest first; then the new ones as they were announced.
        .order_by(Workout.started_at, Workout.id)
        .limit(MOST_AT_ONCE)
        .with_for_update(skip_locked=True)
    )
    claimed = []
    for row in session.scalars(due).all():
        if row.attempts >= MOST_ATTEMPTS:
            fail(session, row.id)
            continue
        claimed.append(take(row, now))
    return claimed


def claim_for(session: Session, account_id: int, now: datetime, most: int) -> list[Claimed]:
    """Take what waits for one account, the oldest first, also what is not due yet or is with the
    worker at this moment: whoever judges it first has judged it."""
    # Whatever puts an account's workouts back into the queue has this lock while it does.
    lock_account(session, account_id)
    waiting = waits_for(account_id).order_by(Workout.started_at, Workout.id).limit(most)
    return [take(row, now) for row in session.scalars(waiting.with_for_update()).all()]


def waits_for(account_id: int) -> Select[Workout]:
    return select(Workout).where(
        Workout.account_id == account_id, Workout.status == "queued", Workout.source == "hevy"
    )


def take(row: Workout, now: datetime) -> Claimed:
    row.attempts += 1
    row.not_before = now + CLAIM_LASTS
    # For the type checker: the constraints of the table keep both.
    assert row.hevy_id is not None and row.queued_at is not None
    return Claimed(row.id, row.account_id, row.hevy_id, row.queued_at)


def defer(session: Session, claimed: Claimed, wait: timedelta | None, now: datetime) -> None:
    """Hevy did not answer. That spends no attempt, but it does not go on for ever."""
    waited = now - claimed.queued_at
    if waited >= GIVE_UP_AFTER:
        return fail(session, claimed.id)
    pause = max(min(max(waited, SHORTEST_WAIT), LONGEST_WAIT), wait or SHORTEST_WAIT)
    session.execute(
        update(Workout)
        .where(still_queued(claimed.id))
        .values(not_before=now + pause, attempts=Workout.attempts - 1)
    )


def fail(session: Session, workout_id: int) -> None:
    """It could not be read. The user can ask for it again."""
    session.execute(
        update(Workout).where(still_queued(workout_id)).values(status="failed", **NOT_QUEUED)
    )


def still_queued(workout_id: int) -> ColumnElement[bool]:
    return (Workout.id == workout_id) & (Workout.status == "queued")
