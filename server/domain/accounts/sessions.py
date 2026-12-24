from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from server.domain.accounts.models import AccountSession
from server.domain.accounts.secret_values import digest

# From its creation. Using a session does not extend it.
SESSION_LIFETIME = timedelta(days=30)


def find_session(session: Session, token: str, now: datetime) -> AccountSession | None:
    return session.scalar(
        select(AccountSession).where(
            AccountSession.token_digest == digest(token), AccountSession.expires_at > now
        )
    )


def end_session(session: Session, session_id: int) -> None:
    session.execute(delete(AccountSession).where(AccountSession.id == session_id))


def end_all_sessions(session: Session, account_id: int) -> None:
    session.execute(delete(AccountSession).where(AccountSession.account_id == account_id))


def delete_expired_sessions(session: Session, now: datetime) -> None:
    session.execute(delete(AccountSession).where(AccountSession.expires_at <= now))
