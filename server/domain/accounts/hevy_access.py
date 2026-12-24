"""The access token of an account, refreshed by one caller at a time."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from datetime import datetime, timedelta

from pydantic import SecretStr
from sqlalchemy import Engine, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.models import Account, HevyConnection
from server.domain.accounts.sealing import SealedTokens, TokenSealer
from server.hevy.errors import HevyAccessRefused, HevyUnavailable
from server.hevy.oauth import HevyOAuth, HevyTokens, RefreshedTokens

logger = logging.getLogger(__name__)

# A token is not used closer than this to its end, so that reading many pages finishes with it.
EXPIRY_MARGIN = timedelta(minutes=5)
# How long to wait for another caller's refresh, which gives up after `DEADLINE_SECONDS`.
PATIENCE = timedelta(seconds=30)
# How long a refresh can keep the others out when its machine is gone and nobody closed its
# connection. Longer than any refresh takes.
ABANDONED_AFTER = timedelta(minutes=2)
TRY_LOCK = text("SELECT pg_try_advisory_lock(hashtextextended(:name, 0))")
LOCK = text("SELECT pg_advisory_lock(hashtextextended(:name, 0))")
UNLOCK = text("SELECT pg_advisory_unlock(hashtextextended(:name, 0))")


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
) -> SecretStr:
    """Return the stored access token, refreshed first when it is about to expire.

    Raises `NotConnected` when the user has to sign in again, what the sealer raises when the tokens
    do not open, and what Hevy raises otherwise. Only the first says anything about the account.
    Like signing in, it commits by itself: no transaction is open while Hevy answers."""
    with sessions.begin() as session:
        seen = read_tokens(session, sealer, account_id)
    if seen.are_fresh(now):
        return seen.tokens.access
    with refreshing_alone(sessions, account_id) as had_to_wait:
        with sessions.begin() as session:
            # Again, because another caller may have refreshed them. With a lock, because a sign-in
            # that is about to commit is about to replace them.
            stored = read_tokens(session, sealer, account_id, for_update=True)
        if stored.are_fresh(now):
            return stored.tokens.access
        if had_to_wait and stored.ciphertext == seen.ciphertext:
            # The caller before this one got no answer. Hevy may have spent the token all the same.
            raise HevyUnavailable("The refresh this one waited for got no answer")
        try:
            refreshed = hevy.refresh(stored.tokens.refresh)
        except HevyAccessRefused as refusal:
            mark_lost(sessions, account_id, stored, refusal, now)
        else:
            store_refreshed(sessions, sealer, account_id, stored, refreshed, now)
        # What is stored now: the new tokens, or those of a sign-in that came in between.
        with sessions.begin() as session:
            return read_tokens(session, sealer, account_id).tokens.access


@contextmanager
def refreshing_alone(sessions: sessionmaker[Session], account_id: int) -> Iterator[bool]:
    """Keep every other refresh of the account out, in every process. Gives whether it had to wait
    for one.

    An advisory lock and not the row's: a sign-in or the removal of the account does not wait for
    Hevy. Postgres lets go of it when the connection ends, so also when this process dies."""
    engine: Engine = sessions.kw["bind"]
    limits = {"patience": milliseconds(PATIENCE), "abandoned": milliseconds(ABANDONED_AFTER)}
    with engine.connect() as connection:
        # Outside a transaction, because inside one `idle_session_timeout` does not count.
        connection.execution_options(isolation_level="AUTOCOMMIT")
        # Its place in the pool is given back: a slow Hevy must not use up the connections that
        # every other request needs. Closing it then ends the connection, and with it the lock.
        connection.detach()
        connection.execute(
            text(
                "SELECT set_config('lock_timeout', :patience, false),"
                " set_config('idle_session_timeout', :abandoned, false)"
            ),
            limits,
        )
        key = {"name": f"hevy refresh {account_id}"}
        had_to_wait = not connection.scalar(TRY_LOCK, key)
        try:
            if had_to_wait:
                connection.execute(LOCK, key)
        except OperationalError as error:
            if getattr(error.orig, "sqlstate", None) != "55P03":
                raise
            raise HevyUnavailable("Another refresh of these tokens is still waiting") from None
        try:
            yield had_to_wait
        finally:
            # Closing would do, but only a moment later, and the next caller would seem to have
            # waited. The connection can be gone already, and the lock with it.
            with suppress(OperationalError):
                connection.execute(UNLOCK, key)


def milliseconds(time: timedelta) -> str:
    return str(time // timedelta(milliseconds=1))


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
    if (
        connection.sealed_tokens is None
        or connection.key_id is None
        or connection.access_expires_at is None
    ):
        raise NotConnected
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
    sealed = sealer.seal(refreshed.tokens, spent.hevy_user_id)
    replace(
        sessions,
        account_id,
        spent,
        sealed_tokens=sealed.ciphertext,
        key_id=sealed.key_id,
        access_expires_at=now + refreshed.expires_in,
    )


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
