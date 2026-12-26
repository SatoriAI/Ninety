from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.accounts.models import Account


class AccountGone(Exception):
    """The account, or the session that is asking, was removed after it had been read."""


def lock_account(session: Session, account_id: int) -> None:
    """Let one transaction at a time go on for an account, until it ends. Its removal waits too."""
    # Not the stronger lock, which would hold up a sign-in that adds a session to the account.
    lock = select(Account.id).where(Account.id == account_id).with_for_update(key_share=True)
    if session.scalar(lock) is None:
        raise AccountGone
