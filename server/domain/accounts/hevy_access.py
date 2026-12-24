"""The access token of an account, refreshed by one caller at a time."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from time import monotonic, sleep

from pydantic import SecretStr
from sqlalchemy import Connection, Engine, select, text, update
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.models import Account, HevyConnection
from server.domain.accounts.sealing import SealedTokens, TokenSealer
from server.hevy.errors import HevyAccessRefused, HevyError, HevyUnavailable
from server.hevy.oauth import HevyOAuth, HevyTokens, RefreshedTokens

logger = logging.getLogger(__name__)

# A token is not used closer than this to its end, so that reading many pages finishes with it.
EXPIRY_MARGIN = timedelta(minutes=5)
# An access token with more than this left is in the first 5 minutes of its documented hour. If
# Hevy refuses it, that is not for its age, and a new one would not help.
JUST_ISSUED = timedelta(minutes=55)
# How long to wait for another caller's refresh, which gives up after `DEADLINE_SECONDS`.
PATIENCE = timedelta(seconds=30)
# Between two looks at whether that refresh is over.
LOOK_AGAIN_AFTER_SECONDS = 0.2
# Before each new attempt to store what Hevy gave.
STORE_AGAIN_AFTER_SECONDS = (0.2, 1, 3)
# How long a refresh can keep the others out when its machine is gone and nobody closed its
# connection. Longer than any refresh takes.
ABANDONED_AFTER = timedelta(minutes=2)
TRY_LOCK = text("SELECT pg_try_advisory_lock(hashtextextended(:name, 0))")
UNLOCK = text("SELECT pg_advisory_unlock(hashtextextended(:name, 0))")
# The connection that asks takes no other advisory lock.
STILL_LOCKED = text(
    "SELECT EXISTS (SELECT FROM pg_locks"
    " WHERE locktype = 'advisory' AND granted AND pid = pg_backend_pid())"
)


class NotConnected(Exception):
    """There are no tokens to ask Hevy with: access was lost, or the account is gone."""


@dataclass(frozen=True)
class StoredTokens:
    # Differs for every seal, so it also says whether the row still has what was read from it.
    ciphertext: bytes
    hevy_user_id: str
    tokens: HevyTokens
    expires_at: datetime

    def are_fresh(self, now: datetime) -> bool:
        return self.expires_at - now > EXPIRY_MARGIN


def usable_access_token(
    sessions: sessionmaker[Session],
    hevy: HevyOAuth,
    sealer: TokenSealer,
    account_id: int,
    now: datetime,
    *,
    refused: SecretStr | None = None,
) -> SecretStr:
    """Return the stored access token, refreshed first when it is about to expire, or when it is the
    one that Hevy has `refused`. Not when Hevy gave it moments ago: that is a `HevyError`.

    Raises `NotConnected` when the user has to sign in again, what the sealer raises when the tokens
    do not open, what Hevy raises, and the errors of the database and its pool. Only the first says
    anything about the account.

    Like signing in, it commits by itself: no transaction is open while Hevy answers."""
    with sessions.begin() as session:
        seen = read_tokens(session, sealer, account_id)
    if seen.are_fresh(now) and seen.tokens.access != refused:
        return seen.tokens.access
    if seen.tokens.access == refused and seen.expires_at - now > JUST_ISSUED:
        # Whatever the reason is, each read would spend a refresh token on it.
        raise HevyError("Hevy refused an access token that it gave moments ago")
    with refreshing_alone(sessions, account_id) as turn:
        with sessions.begin() as session:
            # Again, because another caller may have refreshed them. With a lock, because a sign-in
            # that is about to commit is about to replace them.
            stored = read_tokens(session, sealer, account_id, for_update=True)
        if stored.are_fresh(now) and stored.tokens.access != refused:
            return stored.tokens.access
        if turn.had_to_wait and stored.ciphertext == seen.ciphertext:
            # That refresh failed, and Hevy may have spent the token all the same.
            raise HevyUnavailable("The refresh this one waited for brought no tokens")
        try:
            refreshed = hevy.refresh(stored.tokens.refresh)
        except HevyAccessRefused as refusal:
            if not turn.is_still_ours():
                # Another caller may have sent the same token, and got the good answer.
                raise HevyUnavailable("The lock was lost before Hevy refused the token") from None
            mark_lost(sessions, account_id, stored, refusal, now)
        except (HevyError, HevyUnavailable) as failure:
            logger.warning("Refreshing a Hevy token: %s", failure)
            raise
        else:
            store_refreshed(sessions, sealer, account_id, stored, refreshed, now)
        # What is stored now: the new tokens, or those of a sign-in that came in between.
        with sessions.begin() as session:
            return read_tokens(session, sealer, account_id).tokens.access


@dataclass(frozen=True)
class Turn:
    had_to_wait: bool
    lock: Connection

    def is_still_ours(self) -> bool:
        """False once the connection is gone. Postgres let go of the lock with it."""
        try:
            return self.lock.scalar(STILL_LOCKED) is True
        except OperationalError:
            return False


@contextmanager
def refreshing_alone(sessions: sessionmaker[Session], account_id: int) -> Iterator[Turn]:
    """Keep every other refresh of the account out, in every process.

    An advisory lock and not the row's: a sign-in or the removal of the account does not wait for
    Hevy. Postgres lets go of it when the connection ends, so also when this process dies.
    Whoever waits holds no connection: while Hevy is asked for an account, that takes one connection
    outside the pool, however many callers want its token."""
    engine: Engine = sessions.kw["bind"]
    key = {"name": f"hevy refresh {account_id}"}
    until = monotonic() + PATIENCE.total_seconds()
    had_to_wait = False
    while (lock := try_lock(engine, key)) is None:
        if monotonic() >= until:
            raise HevyUnavailable("Another refresh of these tokens is still waiting")
        had_to_wait = True
        sleep(LOOK_AGAIN_AFTER_SECONDS)
    with lock:
        lock.execute(
            text("SELECT set_config('idle_session_timeout', :milliseconds, false)"),
            {"milliseconds": str(ABANDONED_AFTER // timedelta(milliseconds=1))},
        )
        try:
            yield Turn(had_to_wait, lock)
        finally:
            # Closing would do, but only a moment later, and the next caller would seem to have
            # waited. The connection can be gone already, and the lock with it.
            if not lock.invalidated:
                with suppress(OperationalError):
                    lock.execute(UNLOCK, key)


def try_lock(engine: Engine, key: dict[str, str]) -> Connection | None:
    """Return the connection that holds the lock, or None when another one does."""
    connection = engine.connect()
    locked = False
    try:
        # Outside a transaction, because inside one `idle_session_timeout` does not count.
        connection.execution_options(isolation_level="AUTOCOMMIT")
        locked = connection.scalar(TRY_LOCK, key) is True
        if locked:
            # Its place in the pool is given back: a slow Hevy must not use up the connections that
            # every other request needs. Closing it then ends the connection.
            connection.detach()
    finally:
        if not locked:
            connection.close()
    return connection if locked else None


def read_tokens(
    session: Session, sealer: TokenSealer, account_id: int, *, for_update: bool = False
) -> StoredTokens:
    query = (
        select(HevyConnection, Account.hevy_user_id)
        .join(Account, Account.id == HevyConnection.account_id)
        .where(HevyConnection.account_id == account_id)
    )
    if for_update:
        query = query.with_for_update(of=HevyConnection)
    row = session.execute(query).one_or_none()
    if row is None:
        raise NotConnected
    connection, hevy_user_id = row
    if connection.sealed_tokens is None:
        raise NotConnected
    # For the type checker: the constraint `tokens_until_lost` keeps the three together.
    assert connection.key_id is not None and connection.access_expires_at is not None
    sealed = SealedTokens(connection.key_id, connection.sealed_tokens)
    return StoredTokens(
        ciphertext=sealed.ciphertext,
        hevy_user_id=hevy_user_id,
        tokens=sealer.open(sealed, hevy_user_id),
        expires_at=connection.access_expires_at,
    )


def store_refreshed(
    sessions: sessionmaker[Session],
    sealer: TokenSealer,
    account_id: int,
    spent: StoredTokens,
    refreshed: RefreshedTokens,
    now: datetime,
) -> None:
    """Tried several times: Hevy has spent the old token, and nobody else has the new one."""
    sealed = sealer.seal(refreshed.tokens, spent.hevy_user_id)
    values = {
        "sealed_tokens": sealed.ciphertext,
        "key_id": sealed.key_id,
        "access_expires_at": now + refreshed.expires_in,
    }
    for pause in STORE_AGAIN_AFTER_SECONDS:
        try:
            replace(sessions, account_id, spent, **values)
            return
        except SQLAlchemyError as error:
            logger.warning("Storing refreshed Hevy tokens failed: %s", type(error).__name__)
        sleep(pause)
    replace(sessions, account_id, spent, **values)


def mark_lost(
    sessions: sessionmaker[Session],
    account_id: int,
    refused: StoredTokens,
    refusal: HevyAccessRefused,
    now: datetime,
) -> None:
    """Start the wait for a new sign-in, unless there was one while Hevy answered."""
    # The table keeps no tokens beside `lost_at`, and these are the ones Hevy does not accept.
    nothing = {"sealed_tokens": None, "key_id": None, "access_expires_at": None}
    if replace(sessions, account_id, refused, **nothing, lost_at=now):
        logger.warning("Hevy access was lost: %s", refusal)


def replace(
    sessions: sessionmaker[Session], account_id: int, read: StoredTokens, **values: object
) -> bool:
    """The one way tokens are written after Hevy answered: only over those that were read before.
    A sign-in can have replaced them since, or a removal deleted them."""
    with sessions.begin() as session:
        written = session.scalar(
            update(HevyConnection)
            .where(
                HevyConnection.account_id == account_id,
                HevyConnection.sealed_tokens == read.ciphertext,
            )
            .values(**values)
            .returning(HevyConnection.account_id)
        )
    return written is not None
