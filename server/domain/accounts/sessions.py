from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from server.domain.accounts.locking import lock_account
from server.domain.accounts.models import AccountSession, AssistantGrant, AssistantRequest
from server.domain.accounts.secret_values import digest

# From its creation. Using a session does not extend it.
SESSION_LIFETIME = timedelta(days=30)


def find_session(session: Session, token: str, now: datetime) -> AccountSession | None:
    """For the REST API. A token that is bound to a grant was issued for `/mcp` and is nobody's
    here: see `find_access` for the other direction."""
    return session.scalar(
        select(AccountSession).where(
            AccountSession.token_digest == digest(token),
            AccountSession.expires_at > now,
            AccountSession.grant_id.is_(None),
        )
    )


def end_session(session: Session, session_id: int) -> None:
    session.execute(delete(AccountSession).where(AccountSession.id == session_id))


def end_all_sessions(session: Session, account_id: int) -> None:
    """Every token there is for the account, and every approval that could still become one.

    The account's lock first, which a decision takes too, so that an approval made meanwhile is
    either seen here or finds its session gone. Then the approvals: one whose code is being
    exchanged right now makes this wait, and the statements after it see the grant it became."""
    lock_account(session, account_id)
    session.execute(delete(AssistantRequest).where(AssistantRequest.account_id == account_id))
    session.execute(delete(AssistantGrant).where(AssistantGrant.account_id == account_id))
    session.execute(delete(AccountSession).where(AccountSession.account_id == account_id))


def delete_expired_sessions(session: Session, now: datetime) -> None:
    session.execute(delete(AccountSession).where(AccountSession.expires_at <= now))
