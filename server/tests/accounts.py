"""Accounts, sessions and programs for the tests that do not go through Hevy to get one."""

import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, delete, select, text
from sqlalchemy.orm import Session

from server.domain.accounts.models import Account, AccountSession, SessionKind
from server.domain.accounts.removing import remove_account
from server.domain.accounts.secret_values import digest
from server.domain.changes.accepting import apply
from server.domain.changes.listing import changes_of
from server.domain.proposals.models import Proposal

NOW = datetime(2026, 3, 2, 18, tzinfo=UTC)


def add_account(session: Session, user: str = "user-1") -> int:
    account = Account(hevy_user_id=user)
    session.add(account)
    session.flush()
    return account.id


def remove_user(session: Session, user: str) -> None:
    remove_account(session, session.scalars(select(Account.id).filter_by(hevy_user_id=user)).one())


def remove_while_it_writes(session: Session, user: str) -> None:
    """In the middle of a write to Hevy, for which `remove_account` waits. This is what is left when
    the lock was lost with its connection, and a test can do it in the thread that writes."""
    session.execute(delete(Account).filter_by(hevy_user_id=user))


def add_token(session: Session, account_id: int, kind: SessionKind = "user") -> str:
    token = f"token-{account_id}-{kind}"
    expires_at = datetime.now(UTC) + timedelta(days=1)
    session.add(
        AccountSession(
            account_id=account_id, token_digest=digest(token), kind=kind, expires_at=expires_at
        )
    )
    return token


def adopt(session: Session, proposal: Proposal, now: datetime = NOW) -> bool:
    """Accept it as far as the program goes, and leave its routines to be written. False, and
    nothing written, when it cannot be applied any more."""
    return isinstance(apply(session, proposal.account_id, proposal.id, "user", now), int)


def change_of(session: Session, proposal: Proposal) -> int:
    return changes_of(session, [proposal.id])[proposal.id]


def wait_for_a_blocked_query(engine: Engine) -> None:
    blocked = text(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    )
    for _ in range(500):
        with engine.connect() as connection:
            if connection.scalar(blocked):
                return
        time.sleep(0.01)
    raise AssertionError("nothing waited")
