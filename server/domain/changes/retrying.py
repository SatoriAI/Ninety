"""Finishing what a change owes without being asked, for 24 hours."""

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.locking import AccountGone, lock_account
from server.domain.changes.finishing import Clock, finish_routine
from server.domain.changes.models import ChangeRoutine
from server.domain.changes.waiting import GIVE_UP_AFTER, hevy_answers, is_due, nobody_writes_it
from server.domain.hevy_routines.gate import WriteGate
from server.domain.programs.models import ProgramRoutine

logger = logging.getLogger(__name__)

type GateFor = Callable[[sessionmaker[Session], int], WriteGate]

# Each can take a connection from the pool, and one outside it while its token is refreshed.
ACCOUNTS_AT_ONCE = 4
# One routine of each account, so that nobody's four are ahead of somebody else's one.
MOST_IN_A_ROUND = 20

SAME_ROUTINE = and_(
    ProgramRoutine.account_id == ChangeRoutine.account_id,
    ProgramRoutine.session == ChangeRoutine.session,
)


def finish_what_waits(sessions: sessionmaker[Session], gate_for: GateFor, clock: Clock) -> None:
    """One round. It commits by itself, and no transaction is open while Hevy answers.

    No switch is asked: the user or, where the settings let it, an assistant accepted the change,
    and what is left of it is only to be finished."""
    end_what_is_over(sessions, clock())
    with sessions.begin() as session:
        due = due_routines(session, clock())
    with ThreadPoolExecutor(ACCOUNTS_AT_ONCE) as pool:
        for entry in due:
            gate = gate_for(sessions, entry.account_id)
            pool.submit(try_again, gate, entry.change_id, entry.session, clock)


@dataclass(frozen=True)
class DueRoutine:
    account_id: int
    change_id: int
    session: str


def due_routines(session: Session, now: datetime) -> list[DueRoutine]:
    """The one that was tried longest ago of each account, and the accounts in the same order."""
    last = func.coalesce(ChangeRoutine.tried_at, ChangeRoutine.pending_since).label("last")
    one_each = (
        select(ChangeRoutine.account_id, ChangeRoutine.change_id, ChangeRoutine.session, last)
        .join(ProgramRoutine, SAME_ROUTINE)
        .where(
            ChangeRoutine.hevy == "pending",
            is_due(now),
            nobody_writes_it(now),
            hevy_answers(now),
        )
        .ext(distinct_on(ChangeRoutine.account_id))
        .order_by(ChangeRoutine.account_id, last)
        .subquery()
    )
    found = select(one_each.c.account_id, one_each.c.change_id, one_each.c.session)
    in_turn = found.order_by(one_each.c.last).limit(MOST_IN_A_ROUND)
    return [DueRoutine(*row) for row in session.execute(in_turn)]


def try_again(gate: WriteGate, change_id: int, slug: str, clock: Clock) -> None:
    """Nothing leaves here: the other accounts have nothing to do with it. After an error of ours
    the hold stays, so the routine is tried again when that has run out."""
    account_id = gate.account.account_id
    try:
        result = finish_routine(gate, change_id, slug, clock, only_when_due=True)
    except AccountGone:
        return
    except Exception as error:
        # Its message can quote the routine.
        logger.error(
            "Finishing the routine %s of account %s: %s", slug, account_id, type(error).__name__
        )
        return
    if result is not None:
        ended = result.failure or result.hevy
        logger.info("Finishing the routine %s of account %s: %s", slug, account_id, ended)


def end_what_is_over(sessions: sessionmaker[Session], now: datetime) -> None:
    """Nothing says `pending` that nobody will write any more: what waited for 24 hours, and what a
    newer change took over. The contract has no word for the second. Hevy did not answer for it as
    long as it was this change's to write, which is `hevy_unavailable`."""
    with sessions.begin() as session:
        accounts = session.scalars(
            select(ChangeRoutine.account_id)
            .join(ProgramRoutine, SAME_ROUTINE)
            .where(is_over(now))
            .distinct()
        ).all()
    for account_id in accounts:
        with suppress(AccountGone), sessions.begin() as session:
            end_for(session, account_id, now)


def end_for(session: Session, account_id: int, now: datetime) -> None:
    lock_account(session, account_id)
    over = session.execute(
        select(ChangeRoutine, ProgramRoutine)
        .join(ProgramRoutine, SAME_ROUTINE)
        .where(ChangeRoutine.account_id == account_id, is_over(now))
    )
    for entry, row in over.all():
        entry.hevy, entry.failure, entry.pending_since = "failed", "hevy_unavailable", None
        if row.change_id == entry.change_id:
            row.hevy, row.failure, row.writing_since = "failed", "hevy_unavailable", None
        logger.info("The routine %s of account %s is not tried any more", row.session, account_id)


def is_over(now: datetime) -> ColumnElement[bool]:
    return and_(
        ChangeRoutine.hevy == "pending",
        nobody_writes_it(now),
        or_(
            ProgramRoutine.change_id != ChangeRoutine.change_id,
            ChangeRoutine.pending_since <= now - GIVE_UP_AFTER,
        ),
    )
