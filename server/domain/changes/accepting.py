"""Accepting a proposal: the program moves in one transaction, and then Hevy is written to."""

import logging
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from enum import Enum

from ninety_engine.codec import from_json, to_json
from ninety_engine.plans import Advance
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from server.domain.accounts.hevy_access import NotConnected
from server.domain.changes.allowing import ninety_may_accept, the_user_wrote_first
from server.domain.changes.finishing import finish_change
from server.domain.changes.following import follow
from server.domain.changes.models import Actor, Change, ChangeRoutine
from server.domain.changes.opening_anew import open_anew, tracks_planned
from server.domain.hevy_routines.gate import WriteGate
from server.domain.programs.models import Program, ProgramRoutine
from server.domain.programs.reading import CurrentProgram, read_current_program
from server.domain.proposals.deciding import decide
from server.domain.proposals.models import Proposal
from server.domain.proposals.proposing import mark_stale, written_plans
from server.domain.settings.switches import read_switches
from server.domain.workouts.draining import judge_waiting
from server.hevy.errors import HevyError, HevyUnavailable

logger = logging.getLogger(__name__)

type Clock = Callable[[], datetime]


class NotAccepted(Enum):
    NOT_FOUND = "not_found"
    MCP_WRITES_OFF = "mcp_writes_off"
    FOR_THE_USER = "assistant_not_allowed"
    NOT_BY_NINETY = "not_by_ninety"
    REJECTED = "rejected"
    STALE = "stale"
    HEVY_NOT_CONNECTED = "hevy_not_connected"
    HEVY_UNAVAILABLE = "hevy_unavailable"
    WORKOUTS_UNJUDGED = "workouts_unjudged"


def accept(
    gate: WriteGate, proposal_id: int, applied_by: Actor, clock: Clock
) -> NotAccepted | None:
    """`None` when the change stands, whatever became of its routines, and also when it did before:
    then the routines it still owes are tried again.

    It commits by itself, one transaction at a time, and none is open while Hevy answers."""
    account_id, sessions = gate.account.account_id, gate.account.sessions
    with sessions.begin() as session:
        found = look_up(session, account_id, proposal_id, applied_by, clock())
        if isinstance(found, NotAccepted):
            return found
        waits_for_hevy = found.status == "pending" and bool(found.result["plans"])
        # A workout's own proposal has judged it. The rest of the queue waits its turn.
        not_a_workouts = found.status == "pending" and found.origin != "workout"
    if waits_for_hevy and (unreachable := cannot_reach_hevy(gate, clock())):
        return unreachable
    if not_a_workouts and (unjudged := judge_waiting(gate.account, clock())):
        return NotAccepted(unjudged.value)
    with sessions.begin() as session:
        change_id = apply(session, account_id, proposal_id, applied_by, clock())
        if isinstance(change_id, NotAccepted):
            return change_id
    finish_change(gate, change_id, clock)
    return None


def look_up(
    session: Session, account_id: int, proposal_id: int, applied_by: Actor, now: datetime
) -> Proposal | NotAccepted:
    """Everything that decides whether this may be accepted. Asked twice, because what is true
    before Hevy was reached need not be true after."""
    mark_stale(session, account_id, now)
    proposal = session.scalar(
        select(Proposal)
        .where(Proposal.id == proposal_id, Proposal.account_id == account_id)
        .execution_options(populate_existing=True)
    )
    if proposal is None:
        return NotAccepted.NOT_FOUND
    if applied_by == "assistant" and not read_switches(session, account_id).mcp_writes:
        return NotAccepted.MCP_WRITES_OFF
    if applied_by == "assistant" and (
        # Also not to finish it: what is left of it creates routines.
        proposal.first_change or not the_user_wrote_first(session, account_id)
    ):
        return NotAccepted.FOR_THE_USER
    if proposal.status == "rejected":
        return NotAccepted.REJECTED
    if proposal.status == "stale":
        return NotAccepted.STALE
    if applied_by == "ninety" and not ninety_may_accept(session, proposal):
        return NotAccepted.NOT_BY_NINETY
    return proposal


def cannot_reach_hevy(gate: WriteGate, now: datetime) -> NotAccepted | None:
    """Ask Hevy something before anything is changed, because from then on the change stands."""
    try:
        gate.account.ask(now, gate.account.reads.routines)
    except NotConnected:
        return NotAccepted.HEVY_NOT_CONNECTED
    except (HevyUnavailable, HevyError) as failure:
        logger.warning("Accepting a proposal: Hevy cannot be read: %s", failure)
        return NotAccepted.HEVY_UNAVAILABLE
    return None


def apply(
    session: Session, account_id: int, proposal_id: int, applied_by: Actor, now: datetime
) -> int | NotAccepted:
    """Decide the proposal, move the program and record the change, all or nothing. Return the ID of
    the change, also when somebody else made it a moment ago."""
    proposal = look_up(session, account_id, proposal_id, applied_by, now)
    if isinstance(proposal, NotAccepted):
        return proposal
    if not decide(session, proposal, "applied", now):
        return session.scalars(select(Change.id).where(Change.proposal_id == proposal_id)).one()
    before = read_current_program(session, account_id)
    result = opened_by_accepting(proposal, now)
    after = move_program(session, proposal, result, now)
    sessions = [str(routine.session) for routine in result.plans]
    change = Change(
        account_id=account_id,
        kind=proposal.kind,
        applied_by=applied_by,
        created_at=now,
        proposal_id=proposal.id,
        workout_id=proposal.workout_id,
        state_before=proposal.state_before,
        preferences_before=proposal.preferences_before,
        demo_before=before and before.demo,
        # Read again: a write that was still going on when it was proposed can have ended since.
        routines_before=written_plans(session, account_id, set(sessions)),
        result=to_json(result),
        preferences_after=proposal.preferences_after,
        demo_after=proposal.demo_after,
    )
    session.add(change)
    session.flush()
    owe_routines(session, change, sessions, now)
    if before is not None:
        moved_from, counted = before.version, proposal.workout_id
        follow(session, account_id, after, from_version=moved_from, counted=counted)
    return change.id


def opened_by_accepting(proposal: Proposal, now: datetime) -> Advance:
    """`decide` holds the workouts that waited for these tracks as `stale`. This is what makes them
    stale to the engine as well."""
    result = from_json(Advance, proposal.result)
    return replace(result, state=open_anew(result.state, tracks_planned(result.plans), now))


def move_program(
    session: Session, proposal: Proposal, result: Advance, now: datetime
) -> CurrentProgram:
    values = {
        "state": to_json(result.state),
        "preferences": proposal.preferences_after,
        "demo": proposal.demo_after,
    }
    if proposal.kind == "program":
        # A new program, and workouts from before it are never asked for.
        values["created_at"] = now
    session.execute(
        insert(Program)
        .values(account_id=proposal.account_id, version=1, **({"created_at": now} | values))
        .on_conflict_do_update(
            index_elements=[Program.account_id],
            set_=values | {"version": Program.version + 1},
        )
    )
    moved = read_current_program(session, proposal.account_id)
    assert moved is not None
    return moved


def owe_routines(session: Session, change: Change, sessions: list[str], now: datetime) -> None:
    """From here on the change is the one that owes these routines, whichever did before."""
    for slug in sessions:
        session.add(
            ChangeRoutine(
                change_id=change.id,
                session=slug,
                account_id=change.account_id,
                hevy="pending",
                pending_since=now,
                may_have_written=False,
            )
        )
        owed = {"change_id": change.id, "hevy": "pending", "failure": None}
        session.execute(
            insert(ProgramRoutine)
            .values(account_id=change.account_id, session=slug, **owed)
            .on_conflict_do_update(
                index_elements=[ProgramRoutine.account_id, ProgramRoutine.session], set_=owed
            )
        )
    session.flush()
