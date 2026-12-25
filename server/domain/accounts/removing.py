"""Removing an account: the one way, whoever asks for it."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import datetime

from sqlalchemy import ColumnElement, delete, select, text
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.advisory_locks import Taken, try_advisory_lock
from server.domain.accounts.connections import DELETION_DELAY
from server.domain.accounts.locking import AccountGone
from server.domain.accounts.models import Account, HevyConnection, SignIn
from server.domain.webhooks.models import WebhookRecording
from server.hevy.errors import HevyUnavailable

# As warnings, because that is where the log of the API begins.
logger = logging.getLogger(__name__)

NO_WRITE_IS_SENT = text("SELECT pg_advisory_xact_lock(hashtextextended(:name, 0))")


def delete_account(sessions: sessionmaker[Session], account_id: int) -> None:
    """It commits by itself. Raises `AccountGone` when somebody else has deleted it."""
    with sessions.begin() as session:
        remove_account(session, account_id)
    logger.warning("Account %s was deleted", account_id)


def delete_abandoned_accounts(sessions: sessionmaker[Session], now: datetime) -> None:
    """Those whose user did not sign in again for 30 days after Hevy access was lost."""
    lost = HevyConnection.lost_at <= now - DELETION_DELAY
    with sessions.begin() as session:
        abandoned = session.scalars(select(HevyConnection.account_id).where(lost)).all()
    for account_id in abandoned:
        with suppress(AccountGone, SignedInAgain):
            with sessions.begin() as session:
                remove_account(session, account_id, only_if=lost)
            logger.warning("Account %s was deleted: Hevy access was lost", account_id)


class SignedInAgain(Exception):
    """The account is in use again, and stays."""


def remove_account(
    session: Session, account_id: int, *, only_if: ColumnElement[bool] | None = None
) -> None:
    """Delete everything stored about a user. Tables that reference the account go with it.

    First it waits for the write to Hevy that is on its way, which takes 20 seconds at most, and
    lets no other begin until this transaction ends: see `sending_a_write`.

    A sign-in and a recording exist without an account, so they are found by the Hevy user ID. The
    sign-ins go before the account is locked, because one that is being finished right now locks
    them in this order. The recordings go after, because one that is being made holds the account.

    `only_if` is asked of the connection to Hevy with the account locked. A sign-in that comes then
    waits, and makes a new account."""
    session.execute(NO_WRITE_IS_SENT, {"name": lock_name(account_id)})
    user = select(Account.hevy_user_id).where(Account.id == account_id)
    hevy_user_id = session.scalar(user)
    session.execute(delete(SignIn).where(SignIn.hevy_user_id == hevy_user_id))
    if session.scalar(user.with_for_update()) is None:
        # By its ID and not by the user's: the same user can have a new account by now.
        raise AccountGone
    if only_if is not None:
        kept = select(HevyConnection.account_id).where(HevyConnection.account_id == account_id)
        if session.scalar(kept.where(only_if)) is None:
            raise SignedInAgain
    session.execute(delete(WebhookRecording).where(WebhookRecording.hevy_user_id == hevy_user_id))
    session.execute(delete(Account).where(Account.id == account_id))


@contextmanager
def sending_a_write(sessions: sessionmaker[Session], account_id: int) -> Iterator[None]:
    """Around each request that changes something in Hevy, and around the check before it. A removal
    either sees the end of it, or has begun and lets nothing be sent."""
    try:
        with try_advisory_lock(sessions.kw["bind"], lock_name(account_id), shared=True):
            yield
            return
    except Taken:
        pass  # Raised below, so that the error does not keep this one in it.
    raise HevyUnavailable("The account is being removed")


def lock_name(account_id: int) -> str:
    return f"hevy writes {account_id}"
