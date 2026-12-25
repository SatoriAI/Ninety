"""Creating a folder or a routine so that nothing is created twice and nothing goes unrecorded.

The attempt is recorded before Hevy is asked, and the ID as soon as Hevy says it. Where the
answer is lost, the attempt stays, and the next caller looks for what it may have left before it
tries again."""

import secrets
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, update

from server.domain.accounts.hevy_access import NotConnected
from server.domain.accounts.locking import lock_account
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.hevy_routines.copying import folder_was_there_before, routine_was_there_before
from server.domain.hevy_routines.declining import Declined
from server.domain.hevy_routines.gate import WriteGate
from server.domain.hevy_routines.models import HevyFolder, HevyRoutine
from server.hevy.api import PATH_ID
from server.hevy.contents import RoutineContent
from server.hevy.errors import HevyError, HevyUnavailable

FOLDER_TITLE = "Ninety"
# After an attempt nobody knows the end of, and that left nothing to be found. Hevy may still be at
# it, and its lists may be late.
WAIT_AFTER_A_LOST_ANSWER = timedelta(minutes=10)
# Without the letters and digits that look alike. The table holds codes to it.
CODE_ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"
CODE_LENGTH = 8

type Row = HevyFolder | HevyRoutine


def new_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def title_with_code(name: str, code: str) -> str:
    return f"{name} (Ninety {code})"


def own_folder(gate: WriteGate, now: datetime) -> str:
    """Return the ID of Ninety's folder. It is created when there is none, also when it is gone."""
    account = gate.account
    row = read_or_add(account, HevyFolder(account_id=account.account_id))
    folder_id = row.hevy_id
    if folder_id is not None:
        if account.ask(now, lambda access: account.reads.routine_folder(access, folder_id)):
            return folder_id
        forget(account, row)
        row.hevy_id = None
    return create(
        account,
        row,
        now,
        look=lambda began: lost_folder(account, began, now),
        send=lambda: gate.new_folder(FOLDER_TITLE, now),
    )


def create_routine(
    gate: WriteGate, row: HevyRoutine, content: RoutineContent, now: datetime
) -> str:
    """Return the ID of the routine, which has the code in its title until it is updated."""
    account = gate.account
    coded = title_with_code(content.title, row.code)
    return create(
        account,
        row,
        now,
        look=lambda _: lost_routine(account, coded, row.code, now),
        send=lambda: gate.new_routine(
            row.session, RoutineContent(coded, content.folder_id, content.exercises), now
        ),
    )


def lost_routine(account: HevyAccount, title: str, code: str, now: datetime) -> str | None:
    routines = account.ask(now, account.reads.routines)
    carriers = [routine for routine in routines if code in routine.title]
    if not carriers:
        return None
    if len(carriers) > 1 or carriers[0].title != title:
        # A copy the user made, or a name the user gave. Which one is ours cannot be told.
        raise Declined("What the lost creation of a routine left is ambiguous")
    if PATH_ID.fullmatch(carriers[0].id) is None:
        raise Declined("The ID of the lost routine cannot be asked for")
    return carriers[0].id


def lost_folder(account: HevyAccount, began: datetime, now: datetime) -> str | None:
    """A folder cannot carry a code, because Hevy documents no way to rename one."""
    folders = account.ask(now, account.reads.routine_folders)
    with account.sessions.begin() as session:
        namesakes = [
            folder
            for folder in folders
            if folder.title == FOLDER_TITLE
            and not folder_was_there_before(session, account.account_id, folder.id)
        ]
    if not namesakes:
        return None
    if len(namesakes) > 1 or namesakes[0].created_at < began:
        raise Declined("What the lost creation of the folder left is ambiguous")
    return namesakes[0].id


def create(
    account: HevyAccount,
    row: Row,
    now: datetime,
    *,
    look: Callable[[datetime], str | None],
    send: Callable[[], str],
) -> str:
    began = row.attempted_at
    if began is not None:
        found = look(began)
        if found is not None:
            record(account, row, found)
            return found
        if now - began < WAIT_AFTER_A_LOST_ANSWER:
            raise HevyUnavailable("Hevy may still be creating this")
    begin_attempt(account, row, now)
    try:
        created = send()
    except HevyError:
        # An answer: Hevy did not create it.
        change(account, row, type(row).attempted_at == now, attempted_at=None)
        raise
    record(account, row, created)
    return created


def begin_attempt(account: HevyAccount, row: Row, now: datetime) -> None:
    """Of two callers at once, one."""
    model = type(row)
    unchanged = model.attempted_at.is_not_distinct_from(row.attempted_at)
    if not change(account, row, model.hevy_id.is_(None) & unchanged, attempted_at=now):
        raise HevyUnavailable("Somebody else is creating this")


def record(account: HevyAccount, row: Row, hevy_id: str) -> None:
    with account.sessions.begin() as session:
        was_there_before = (
            folder_was_there_before if isinstance(row, HevyFolder) else routine_was_there_before
        )
        before = was_there_before(session, account.account_id, hevy_id)
    if before:
        read(account, row)  # Raises for an account that was removed, about which nobody knows.
        raise Declined("Hevy says it created something that the user had before")
    model = type(row)
    if change(account, row, model.hevy_id.is_(None), hevy_id=hevy_id, attempted_at=None):
        return
    # Somebody else found it first, or the account was removed.
    if read(account, row).hevy_id != hevy_id:
        raise Declined("Another one was recorded meanwhile")


def forget(account: HevyAccount, row: Row) -> None:
    """What is gone from Hevy is Ninety's no more. The next one needs a code of its own."""
    fresh = {"code": new_code(), "named_at": None} if isinstance(row, HevyRoutine) else {}
    change(account, row, type(row).hevy_id == row.hevy_id, hevy_id=None, **fresh)


def key_of(row: Row) -> tuple[object, ...]:
    return (row.account_id, row.session) if isinstance(row, HevyRoutine) else (row.account_id,)


def change(
    account: HevyAccount, row: Row, condition: ColumnElement[bool], **values: object
) -> bool:
    model = type(row)
    same: list[ColumnElement[bool]] = [model.account_id == row.account_id, condition]
    if isinstance(row, HevyRoutine):
        same.append(HevyRoutine.session == row.session)
    with account.sessions.begin() as session:
        changed = session.scalar(
            update(model).where(*same).values(**values).returning(model.account_id)
        )
    return changed is not None


def read_or_add[Stored: Row](account: HevyAccount, row: Stored) -> Stored:
    with account.sessions.begin() as session:
        lock_account(session, account.account_id)
        stored = session.get(type(row), key_of(row))
        if stored is None:
            session.add(row)
            session.flush()
            stored = row
        session.expunge(stored)
        return stored


def read[Stored: Row](account: HevyAccount, row: Stored) -> Stored:
    with account.sessions.begin() as session:
        stored = session.get(type(row), key_of(row))
        if stored is None:
            raise NotConnected
        session.expunge(stored)
        return stored
