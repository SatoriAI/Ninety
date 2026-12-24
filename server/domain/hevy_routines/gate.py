"""The one way anything is changed in Hevy. Each request is checked here before it is sent."""

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from server.domain.hevy_routines.connected import HevyAccount
from server.domain.hevy_routines.copying import (
    folder_was_there_before,
    has_copy,
    routine_was_there_before,
)
from server.domain.hevy_routines.models import HevyFolder, HevyRoutine
from server.hevy.contents import RoutineContent
from server.hevy.writing import HevyWrites, HevyWritesClient


class WriteRefused(Exception):
    """A write that Ninety must not make. A mistake of ours, so it is no answer to anybody."""


class WriteGate:
    def __init__(self, account: HevyAccount, writes: HevyWrites) -> None:
        self.account = account
        self._writes = writes

    def new_folder(self, title: str, now: datetime) -> str:
        with self.account.sessions.begin() as session:
            self._require_copy(session)
            folder = session.get(HevyFolder, self.account.account_id)
            if folder is None or folder.attempted_at is None:
                raise WriteRefused("The attempt to create a folder is not recorded")
        return self.account.ask(now, lambda access: self._writes.create_folder(access, title))

    def new_routine(self, routine: str, content: RoutineContent, now: datetime) -> str:
        """`routine` is the session of the program that it will be."""
        with self.account.sessions.begin() as session:
            self._require_copy(session)
            self._require_folder(session, content.folder_id)
            row = session.get(HevyRoutine, (self.account.account_id, routine))
            if row is None or row.attempted_at is None or row.code not in content.title:
                raise WriteRefused("The attempt to create this routine is not recorded")
        return self.account.ask(now, lambda access: self._writes.create_routine(access, content))

    def rewrite_routine(self, routine_id: str, content: RoutineContent, now: datetime) -> None:
        with self.account.sessions.begin() as session:
            self._require_copy(session)
            self._require_folder(session, content.folder_id)
            self._require_routine(session, routine_id)
        self.account.ask(
            now, lambda access: self._writes.update_routine(access, routine_id, content)
        )

    def _require_copy(self, session: Session) -> None:
        if not has_copy(session, self.account.account_id):
            raise WriteRefused("There is no copy of what the user had before")

    def _require_folder(self, session: Session, folder_id: str) -> None:
        account_id = self.account.account_id
        ours = select(HevyFolder.hevy_id).where(
            HevyFolder.account_id == account_id, HevyFolder.hevy_id == folder_id
        )
        if session.scalar(ours) is None or folder_was_there_before(session, account_id, folder_id):
            raise WriteRefused("This folder is not one that Ninety created for this account")

    def _require_routine(self, session: Session, routine_id: str) -> None:
        account_id = self.account.account_id
        ours = select(HevyRoutine.hevy_id).where(
            HevyRoutine.account_id == account_id, HevyRoutine.hevy_id == routine_id
        )
        # The second holds even if a row should ever name a routine of the user's own.
        recorded = session.scalar(ours) is not None
        if not recorded or routine_was_there_before(session, account_id, routine_id):
            raise WriteRefused("This routine is not one that Ninety created for this account")


def gate_to_hevy(account: HevyAccount) -> WriteGate:
    return WriteGate(account, HevyWritesClient())
