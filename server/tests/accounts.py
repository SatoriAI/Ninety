"""Accounts, sessions and programs for the tests that do not go through Hevy to get one."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from server.domain.accounts.models import Account, AccountSession, SessionKind
from server.domain.accounts.secret_values import digest
from server.domain.programs.models import Program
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


def adopt(session: Session, proposal: Proposal) -> bool:
    """What accepting does to the program, in the one statement the tables are made for: nothing
    when the program is not at the version the proposal was calculated from."""
    values = {
        "state": proposal.result["state"],
        "preferences": proposal.preferences_after,
        "demo": proposal.demo_after,
    }
    moved = session.scalar(
        insert(Program)
        .values(account_id=proposal.account_id, version=1, created_at=NOW, **values)
        .on_conflict_do_update(
            index_elements=[Program.account_id],
            set_=values | {"version": Program.version + 1},
            where=Program.version == proposal.program_version,
        )
        .returning(Program.version)
    )
    if moved is None:
        return False
    session.execute(
        update(Proposal)
        .where(Proposal.id == proposal.id)
        .values(status="applied", decided_at=proposal.created_at)
    )
    return True
