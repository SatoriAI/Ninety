"""Finding the exercises of Hevy that a program's lifts are."""

from collections.abc import Collection, Mapping
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from server.domain.accounts.locking import lock_account
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.hevy_routines.declining import Declined
from server.domain.hevy_routines.models import HevyExercise
from server.hevy.lifts import TITLES


def find_exercises(
    account: HevyAccount, lifts: Collection[str], now: datetime
) -> Mapping[str, str]:
    """Return the template ID of each lift. `Declined` when Hevy has not exactly one exercise of
    its own with the title of a lift: nothing is written with a guess."""
    known = read_known(account)
    if not known.keys() >= set(lifts):
        store_found(account, now)
        known = read_known(account)
    for lift in lifts:
        if lift not in known:
            raise Declined(f"Hevy does not have exactly one exercise for the lift {lift}")
    return known


def read_known(account: HevyAccount) -> dict[str, str]:
    with account.sessions.begin() as session:
        rows = session.scalars(
            select(HevyExercise).where(HevyExercise.account_id == account.account_id)
        )
        return {row.lift: row.template_id for row in rows}


def store_found(account: HevyAccount, now: datetime) -> None:
    templates = account.ask(now, account.reads.exercise_templates)
    found = []
    for lift, title in TITLES.items():
        matches = [one.id for one in templates if one.title == title and not one.is_custom]
        if len(matches) == 1:
            found.append(
                {"account_id": account.account_id, "lift": lift, "template_id": matches[0]}
            )
    if found:
        with account.sessions.begin() as session:
            lock_account(session, account.account_id)
            session.execute(insert(HevyExercise).values(found).on_conflict_do_nothing())
