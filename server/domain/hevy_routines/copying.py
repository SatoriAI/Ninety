"""What a user had in Hevy before Ninety first wrote there: the IDs, for as long as the account is
there, and a copy of everything, for 30 days."""

from datetime import datetime, timedelta

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from server.domain.accounts.locking import lock_account
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.hevy_routines.models import HevyBefore, HevyCopy

COPY_KEPT_FOR = timedelta(days=30)


def copy_once(account: HevyAccount, now: datetime) -> None:
    """Read and keep all routines and folders, unless that was done before. Never again after: a
    later copy would hold what Ninety wrote."""
    with account.sessions.begin() as session:
        if has_copy(session, account.account_id):
            return
    folders = account.ask(now, account.reads.routine_folders)
    routines = account.ask(now, account.reads.routines)
    with account.sessions.begin() as session:
        lock_account(session, account.account_id)
        if has_copy(session, account.account_id):
            return
        session.add(
            HevyBefore(
                account_id=account.account_id,
                routine_ids=[routine.id for routine in routines],
                folder_ids=[folder.id for folder in folders],
            )
        )
        session.add(
            HevyCopy(
                account_id=account.account_id,
                taken_at=now,
                routines=[routine.model_dump(mode="json") for routine in routines],
                folders=[folder.model_dump(mode="json") for folder in folders],
            )
        )


def has_copy(session: Session, account_id: int) -> bool:
    """Whether it was taken. The IDs say so also when the 30 days are over."""
    return session.scalar(select(exists().where(HevyBefore.account_id == account_id))) or False


def routine_was_there_before(session: Session, account_id: int, routine_id: str) -> bool:
    """Whether it is the user's own. Yes, too, when nobody knows what the user had."""
    before = session.get(HevyBefore, account_id)
    return before is None or routine_id in before.routine_ids


def folder_was_there_before(session: Session, account_id: int, folder_id: str) -> bool:
    before = session.get(HevyBefore, account_id)
    return before is None or folder_id in before.folder_ids


def delete_old_copies(session: Session, now: datetime) -> None:
    session.execute(delete(HevyCopy).where(HevyCopy.taken_at <= now - COPY_KEPT_FOR))
