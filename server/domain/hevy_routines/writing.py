"""Bringing one routine of a program into Hevy."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from ninety_engine.plans import RoutinePlan
from ninety_engine.program import ProgramDefinition

from server.domain.accounts.hevy_access import NotConnected
from server.domain.accounts.locking import AccountGone
from server.domain.hevy_routines.comparing import holds
from server.domain.hevy_routines.copying import copy_once
from server.domain.hevy_routines.creating import (
    change,
    create_routine,
    forget,
    new_code,
    own_folder,
    read_or_add,
)
from server.domain.hevy_routines.declining import Declined
from server.domain.hevy_routines.describing import describe, exercises_of, name_of
from server.domain.hevy_routines.exercises import find_exercises
from server.domain.hevy_routines.gate import WriteGate
from server.domain.hevy_routines.models import HevyRoutine
from server.domain.programs.models import HevyWrite, RoutineFailure
from server.hevy.api import Routine
from server.hevy.contents import RoutineContent
from server.hevy.errors import HevyError, HevyGone, HevyRoutineLimit, HevyUnavailable

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RoutineResult:
    """`RoutineWrite` of the contract, as far as one write knows it."""

    hevy: HevyWrite
    failure: RoutineFailure | None = None
    # Whether the routine is new in Hevy, also when an earlier attempt created it. Known once it is
    # written.
    created: bool | None = None


class LeftAlone(Enum):
    LEFT_ALONE = "left_alone"


# To put back what no write has changed: whatever Hevy holds is right.
LEFT_ALONE = LeftAlone.LEFT_ALONE


def write_routine(
    gate: WriteGate,
    definition: ProgramDefinition,
    plan: RoutinePlan,
    now: datetime,
    keep: Callable[[Routine | None], None],
    put_back: Routine | LeftAlone | None = None,
) -> RoutineResult:
    """Write the routine that Ninety owns for this session of the program, or create it first. Safe
    to call again after any end, and after none: it goes on where the last call stopped.

    A write replaces the whole routine. `keep` is given what Hevy holds immediately before, or None
    when that is nothing, and has to have stored it when it returns.

    With `put_back`, the content of that routine is written instead of the plan's.

    Like signing in, it commits by itself: no transaction is open while Hevy answers."""
    try:
        created = bring_to_hevy(gate, definition, plan, now, keep, put_back)
        return RoutineResult("written", created=created)
    except HevyUnavailable as failure:
        logger.warning("Writing the routine %s stays pending: %s", plan.session, failure)
        return RoutineResult("pending")
    except (NotConnected, AccountGone):
        return RoutineResult("failed", "hevy_not_connected")
    except HevyRoutineLimit:
        return RoutineResult("failed", "hevy_routine_limit")
    except Declined as failure:
        logger.warning("The routine %s is not written: %s", plan.session, failure)
        return RoutineResult("failed", "not_written_by_ninety")
    except HevyError as failure:
        logger.warning("Writing the routine %s failed: %s", plan.session, failure)
        return RoutineResult("failed", "hevy_refused")


def bring_to_hevy(
    gate: WriteGate,
    definition: ProgramDefinition,
    plan: RoutinePlan,
    now: datetime,
    keep: Callable[[Routine | None], None],
    put_back: Routine | LeftAlone | None,
) -> bool:
    account = gate.account
    # Before anything is created, so that a lift Hevy does not have leaves nothing behind.
    templates = find_exercises(account, [exercise.lift for exercise in plan.exercises], now)
    copy_once(account, now)
    folder_id = own_folder(gate, now)
    content = describe(plan, name_of(definition, plan), folder_id, templates)
    if isinstance(put_back, Routine):
        content = RoutineContent(put_back.title, folder_id, exercises_of(put_back))
    row = read_or_add(
        account, HevyRoutine(account_id=account.account_id, session=plan.session, code=new_code())
    )
    held = None if row.hevy_id is None else read_routine(gate, row.hevy_id, now)
    keep(held)
    if held is not None and (put_back is LEFT_ALONE or holds(held, content)):
        # An earlier write got there, and its answer or our record of it was lost.
        return mark_named(gate, row, held.id, now)
    if row.hevy_id is not None:
        try:
            return give_content(gate, row, row.hevy_id, content, now)
        except HevyGone:
            forget(account, row)
            row = read_or_add(account, row)
    created_id = create_routine(gate, row, content, now)
    return give_content(gate, row, created_id, content, now)


def read_routine(gate: WriteGate, routine_id: str, now: datetime) -> Routine | None:
    """From the list, because Hevy does not document what it answers for one that is gone."""
    routines = gate.account.ask(now, gate.account.reads.routines)
    return next((routine for routine in routines if routine.id == routine_id), None)


def give_content(
    gate: WriteGate,
    row: HevyRoutine,
    routine_id: str,
    content: RoutineContent,
    now: datetime,
) -> bool:
    """The content with the clean title, so this also takes the code out of it. Return whether it is
    the first time."""
    gate.rewrite_routine(routine_id, content, now)
    return mark_named(gate, row, routine_id, now)


def mark_named(gate: WriteGate, row: HevyRoutine, routine_id: str, now: datetime) -> bool:
    first = HevyRoutine.named_at.is_(None) & (HevyRoutine.hevy_id == routine_id)
    return change(gate.account, row, first, named_at=now)
