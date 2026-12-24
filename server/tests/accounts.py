"""Accounts, sessions and programs for the tests that do not go through Hevy to get one."""

import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from server.domain.accounts.models import Account, AccountSession, SessionKind
from server.domain.accounts.secret_values import digest
from server.domain.programs.models import Program
from server.domain.proposals.deciding import decide
from server.domain.proposals.models import Proposal

NOW = datetime(2026, 3, 2, 18, tzinfo=UTC)


def add_account(session: Session, user: str = "user-1") -> int:
    account = Account(hevy_user_id=user)
    session.add(account)
    session.flush()
    return account.id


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
    """What accepting does to the program, as `docs/ARCHITECTURE.md` says: false, and nothing
    written, when the proposal cannot be applied any more."""
    if not decide(session, proposal, "applied", now):
        return False
    values = {
        "state": proposal.result["state"],
        "preferences": proposal.preferences_after,
        "demo": proposal.demo_after,
    }
    session.execute(
        insert(Program)
        .values(account_id=proposal.account_id, version=1, created_at=now, **values)
        .on_conflict_do_update(
            index_elements=[Program.account_id],
            set_=values | {"version": Program.version + 1},
        )
    )
    return True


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
