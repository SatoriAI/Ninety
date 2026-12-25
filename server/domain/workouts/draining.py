"""From a delivery of Hevy to a judged workout."""

import logging
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from enum import Enum
from functools import partial

from sqlalchemy import and_, exists, select
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.hevy_access import NotConnected
from server.domain.accounts.models import HevyConnection
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.proposals.proposing import mark_all_stale
from server.domain.workouts.judging import Accept, judge_workout
from server.domain.workouts.models import Workout
from server.domain.workouts.queueing import (
    Claimed,
    claim,
    claim_for,
    defer,
    fail,
    queue_deliveries,
    waits_for,
)
from server.hevy import api
from server.hevy.errors import HevyError, HevyUnavailable

logger = logging.getLogger(__name__)

# Each can take a connection from the pool, and one outside it while its token is refreshed.
ACCOUNTS_AT_ONCE = 4
# How many workouts one request waits for. What is beyond stays for the worker and the next request.
MOST_BEFORE_A_CHANGE = 10


def drain(
    sessions: sessionmaker[Session],
    account_of: Callable[[sessionmaker[Session], int], HevyAccount],
    accept_for: Callable[[sessionmaker[Session], int], Accept],
    now: datetime,
) -> None:
    """Judge what Hevy has announced and what waits to be judged again, as far as it is due.

    `account_of` is the way to read Hevy for an account, and `accept_for` all that can come of a
    workout there: one of the account's proposals is accepted, where the settings let it be. It
    commits by itself, and no transaction is open while Hevy answers."""
    mark_all_stale(sessions, now)
    queue_deliveries(sessions, now)
    with sessions.begin() as session:
        claimed = claim(session, now)
    by_account: dict[int, list[Claimed]] = {}
    for one in claimed:
        by_account.setdefault(one.account_id, []).append(one)
    with ThreadPoolExecutor(ACCOUNTS_AT_ONCE) as pool:
        for account_id, workouts in by_account.items():
            account, accept = account_of(sessions, account_id), accept_for(sessions, account_id)
            pool.submit(judge_claimed, account, workouts, now, accept)


class Unjudged(Enum):
    HEVY_NOT_CONNECTED = "hevy_not_connected"
    # Others can have been judged, unlike when Hevy was not reached at all.
    SOME = "workouts_unjudged"


def judge_waiting(account: HevyAccount, now: datetime) -> Unjudged | None:
    """Judge what one account still has in the queue, as `drain` does, before a change moves its
    program. `None` when nothing is left that a change could make stale unjudged.

    One that could not be read has left the queue as `failed`. It counts as unjudged this once, and
    does not stand in the way of the next request."""
    account_id, sessions = account.account_id, account.sessions
    queue_deliveries(sessions, now, account_id)
    with sessions.begin() as session:
        claimed = claim_for(session, account_id, now, MOST_BEFORE_A_CHANGE)
    if not claimed:
        return None
    # Whoever asks is deciding right now, so what these workouts move is left to the user as well.
    judge_claimed(account, claimed, now, accept=None)
    failed = and_(Workout.id.in_([one.id for one in claimed]), Workout.status == "failed")
    with sessions.begin() as session:
        unjudged = session.scalar(select(waits_for(account_id).exists() | exists().where(failed)))
        if not unjudged:
            return None
        lost = session.scalar(
            select(HevyConnection.lost_at).where(HevyConnection.account_id == account_id)
        )
    return Unjudged.HEVY_NOT_CONNECTED if lost else Unjudged.SOME


def judge_claimed(
    account: HevyAccount, claimed: Sequence[Claimed], now: datetime, accept: Accept | None
) -> None:
    """One after the other, each accepted before the next is judged, because accepting moves the
    program.

    Nothing leaves here, or the other accounts would not be judged. What an error of ours leaves
    behind is claimed again later."""
    try:
        read = read_claimed(account, claimed, now)
    except Exception as error:
        logger.error("Reading workouts failed: %s", type(error).__name__)
        return
    # The oldest first: it is the one that moves the track when two were trained for the same week.
    for one, workout in sorted(read, key=lambda pair: pair[1].start_time):
        try:
            with account.sessions.begin() as session:
                record = session.get(Workout, one.id)
                # Gone when the account was removed while Hevy answered.
                proposal_id = (
                    None if record is None else judge_workout(session, record, workout, now)
                )
            if accept is not None and proposal_id is not None:
                accept(proposal_id)
        except Exception as error:
            # Its message can quote the workout.
            logger.error("Judging a workout failed: %s", type(error).__name__)


def read_claimed(
    account: HevyAccount, claimed: Sequence[Claimed], now: datetime
) -> list[tuple[Claimed, api.Workout]]:
    """The workouts Hevy gave. The others have left the queue or wait in it for longer."""
    read = []
    for number, one in enumerate(claimed):
        question = partial(account.reads.workout, workout_id=one.hevy_id)
        try:
            workout = account.ask(now, question)
        except HevyUnavailable as failure:
            logger.warning("Reading a workout is put off: %s", failure)
            with account.sessions.begin() as session:
                for waiting in claimed[number:]:
                    defer(session, waiting, failure.wait, now)
            break
        except NotConnected:
            with account.sessions.begin() as session:
                for unread in claimed[number:]:
                    fail(session, unread.id)
            break
        except HevyError as failure:
            logger.warning("Reading a workout failed: %s", failure)
            workout = None
        if workout is None:
            with account.sessions.begin() as session:
                fail(session, one.id)
        else:
            read.append((one, workout))
    return read
