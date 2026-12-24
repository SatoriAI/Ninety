"""The one-time copy of what a user had in Hevy before Ninety first wrote there."""

from datetime import datetime

from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from server.domain.accounts.locking import lock_account
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.hevy_routines.models import HevyCopy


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
        session.execute(
            insert(HevyCopy)
            .values(
                account_id=account.account_id,
                taken_at=now,
                routines=[routine.model_dump(mode="json") for routine in routines],
                folders=[folder.model_dump(mode="json") for folder in folders],
            )
            .on_conflict_do_nothing()
        )


def has_copy(session: Session, account_id: int) -> bool:
    return session.scalar(select(exists().where(HevyCopy.account_id == account_id))) or False


def was_there_before(session: Session, account_id: int, *, routine_id: str) -> bool:
    """Whether the user had this routine before Ninety wrote anything, so that it is not ours."""
    held = HevyCopy.routines.contains([{"id": routine_id}])
    return session.scalar(select(exists().where(HevyCopy.account_id == account_id, held))) or False


def folder_was_there_before(session: Session, account_id: int, folder_id: int) -> bool:
    held = HevyCopy.folders.contains([{"id": folder_id}])
    return session.scalar(select(exists().where(HevyCopy.account_id == account_id, held))) or False
