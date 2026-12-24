"""From a delivery of Hevy to a judged workout."""

import logging
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import partial

from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.hevy_access import NotConnected
from server.domain.accounts.sealing import TokenSealer
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.proposals.proposing import mark_all_stale
from server.domain.workouts.judging import judge_workout
from server.domain.workouts.models import Workout
from server.domain.workouts.queueing import Claimed, claim, defer, fail, queue_deliveries
from server.hevy import api
from server.hevy.errors import HevyError, HevyUnavailable
from server.hevy.oauth import HevyOAuth

logger = logging.getLogger(__name__)

# Each can take a connection from the pool, and one outside it while its token is refreshed.
ACCOUNTS_AT_ONCE = 4


def drain(
    sessions: sessionmaker[Session],
    oauth: HevyOAuth,
    sealer: TokenSealer,
    reads: api.HevyApi,
    now: datetime,
) -> None:
    """Judge what Hevy has announced and what waits to be judged again, as far as it is due.

    It commits by itself, and no transaction is open while Hevy answers."""
    mark_all_stale(sessions, now)
    queue_deliveries(sessions, now)
    with sessions.begin() as session:
        claimed = claim(session, now)
    by_account: dict[int, list[Claimed]] = {}
    for one in claimed:
        by_account.setdefault(one.account_id, []).append(one)
    with ThreadPoolExecutor(ACCOUNTS_AT_ONCE) as pool:
        for account_id, workouts in by_account.items():
            account = HevyAccount(account_id, sessions, oauth, sealer, reads)
            pool.submit(judge_claimed, account, workouts, now)


def judge_claimed(account: HevyAccount, claimed: Sequence[Claimed], now: datetime) -> None:
    """Nothing leaves here, or the other accounts would not be judged. What an error of ours leaves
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
                if record is not None:
                    judge_workout(session, record, workout, now)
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
