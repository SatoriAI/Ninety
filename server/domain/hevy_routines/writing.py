"""Bringing one routine of a program into Hevy."""

import logging
from dataclasses import dataclass
from datetime import datetime

from ninety_engine.plans import RoutinePlan
from ninety_engine.program import ProgramDefinition

from server.domain.accounts.hevy_access import NotConnected
from server.domain.accounts.locking import AccountGone
from server.domain.hevy_routines.copying import copy_once
from server.domain.hevy_routines.creating import (
    change,
    create_routine,
    forget,
    new_code,
    own_folder,
    read_or_add,
)
from server.domain.hevy_routines.describing import describe, name_of
from server.domain.hevy_routines.exercises import find_exercises
from server.domain.hevy_routines.gate import WriteGate
from server.domain.hevy_routines.models import HevyRoutine
from server.domain.programs.models import HevyWrite, RoutineFailure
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


def write_routine(
    gate: WriteGate, definition: ProgramDefinition, plan: RoutinePlan, now: datetime
) -> RoutineResult:
    """Write the routine that Ninety owns for this session of the program, or create it first. Safe
    to call again after any end, and after none: it goes on where the last call stopped.

    Like signing in, it commits by itself: no transaction is open while Hevy answers."""
    try:
        return RoutineResult("written", created=bring_to_hevy(gate, definition, plan, now))
    except HevyUnavailable as failure:
        logger.warning("Writing the routine %s stays pending: %s", plan.session, failure)
        return RoutineResult("pending")
    except (NotConnected, AccountGone):
        return RoutineResult("failed", "hevy_not_connected")
    except HevyRoutineLimit:
        return RoutineResult("failed", "hevy_routine_limit")
    except HevyError as failure:
        logger.warning("Writing the routine %s failed: %s", plan.session, failure)
        return RoutineResult("failed", "hevy_refused")


def bring_to_hevy(
    gate: WriteGate, definition: ProgramDefinition, plan: RoutinePlan, now: datetime
) -> bool:
    account = gate.account
    # Before anything is created, so that a lift Hevy does not have leaves nothing behind.
    templates = find_exercises(account, [exercise.lift for exercise in plan.exercises], now)
    copy_once(account, now)
    folder_id = own_folder(gate, now)
    content = describe(plan, name_of(definition, plan), folder_id, templates)
    row = read_or_add(
        account, HevyRoutine(account_id=account.account_id, session=plan.session, code=new_code())
    )
    if row.hevy_id is not None:
        try:
            return give_content(gate, row, row.hevy_id, content, now)
        except HevyGone:
            forget(account, row)
            row = read_or_add(account, row)
    created_id = create_routine(gate, row, content, now)
    return give_content(gate, row, created_id, content, now)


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
    first = HevyRoutine.named_at.is_(None) & (HevyRoutine.hevy_id == routine_id)
    return change(gate.account, row, first, named_at=now)
