"""Automatic mode: Ninety accepts what a workout moves, where the user has switched that on."""

import logging
from collections.abc import Callable
from functools import partial

from sqlalchemy.orm import Session, sessionmaker

from server.domain.changes.accepting import Clock, accept
from server.domain.hevy_routines.gate import WriteGate

logger = logging.getLogger(__name__)


def ninety_accepts(
    gate_for: Callable[[sessionmaker[Session], int], WriteGate],
    clock: Clock,
    sessions: sessionmaker[Session],
    account_id: int,
) -> Callable[[int], None]:
    """The way to accept a proposal of this account, for whoever has just judged the workout that
    led to it. `accept` decides whether Ninety may."""
    return partial(accept_by_itself, gate_for(sessions, account_id), clock)


def accept_by_itself(gate: WriteGate, clock: Clock, proposal_id: int) -> None:
    """Once, and never again: what is not accepted now is the user's to decide. Nothing leaves here,
    because the workout is judged whatever becomes of its proposal."""
    account_id = gate.account.account_id
    try:
        refusal = accept(gate, proposal_id, "ninety", clock)
        outcome = "accepted" if refusal is None else refusal.value
    except Exception as error:
        # Its message can quote the routine.
        logger.error(
            "Automatic mode, proposal %s of account %s: %s",
            proposal_id,
            account_id,
            type(error).__name__,
        )
    else:
        said = "Automatic mode, proposal %s of account %s: %s"
        logger.info(said, proposal_id, account_id, outcome)
