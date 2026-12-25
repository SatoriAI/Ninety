"""Calculating, holding, superseding and rejecting proposals, and the tables under them."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta
from threading import Barrier
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from ninety_engine.codec import from_json, to_json
from ninety_engine.core import direct_training_max, initial_state, plan
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.plans import Advance
from ninety_engine.prefs import Plate, UserPrefs, default_prefs
from ninety_engine.program import TrackSlug
from ninety_engine.state import Outcome, ProgramState
from ninety_engine.weights import Unit, Weight
from sqlalchemy import URL, Engine, create_engine, delete, func, inspect, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.domain.accounts.locking import AccountGone
from server.domain.accounts.models import Account, SessionKind
from server.domain.accounts.removing import remove_account
from server.domain.base import Base
from server.domain.changes.models import Change
from server.domain.programs.catalogue import PROGRAMS
from server.domain.programs.models import Program, ProgramRoutine
from server.domain.programs.previewing import UNPLANNABLE, Entered, OneRepMax, Refused
from server.domain.programs.reading import BrokenProgram, CurrentProgram
from server.domain.proposals.calculating import (
    Asked,
    Calculated,
    Missing,
    NewPreferences,
    NewProgram,
    NewTrainingMax,
    Skip,
    calculate,
)
from server.domain.proposals.deciding import NotRejected, reject
from server.domain.proposals.models import Proposal, ProposalTrack
from server.domain.proposals.proposing import PROPOSAL_LIFETIME, Conflict, mark_stale, propose
from server.domain.settings.switches import Switches, replace_switches
from server.tests.accounts import NOW, add_account, add_token, adopt, wait_for_a_blocked_query
from server.tests.conftest import ALEMBIC_INI, empty_database
from server.tests.test_program_routes import direct, estimated, lifted, preferences

KG = default_prefs(FIVE_THREE_ONE, Unit.KG)
LB = default_prefs(FIVE_THREE_ONE, Unit.LB)
LIFTS = [track.slug for track in FIVE_THREE_ONE.tracks]
SQUAT, BENCH = TrackSlug("squat"), TrackSlug("bench_press")
PRESS = TrackSlug("overhead_press")
LATER = NOW + timedelta(hours=1)
DEMO = NewProgram("531", KG, None)


@pytest.fixture
def engine(database: Engine) -> Iterator[Engine]:
    """Not the shared one, whose pool would keep a connection for every thread of a test here."""
    engine = create_engine(database.url)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with Session(engine) as session:
        yield session
        session.rollback()
        session.execute(delete(Account))
        session.commit()


@pytest.fixture
def account(session: Session) -> int:
    return add_account(session)


@pytest.fixture
def program(session: Session, account: int) -> Program:
    """A demo program at version 1, with nothing proposed."""
    assert adopt(session, proposed(session, account, DEMO))
    return session.get_one(Program, account)


def proposed(
    session: Session, account: int, asked: Asked, by: SessionKind = "user", at: datetime = NOW
) -> Proposal:
    proposal = propose(session, account, by, asked, at)
    assert isinstance(proposal, Proposal)
    return proposal


def refused(session: Session, account: int, asked: Asked) -> dict[str, list[str]]:
    answer = propose(session, account, "user", asked, LATER)
    assert isinstance(answer, Refused)
    return answer.fields


def status(session: Session, proposal: Proposal) -> str:
    session.refresh(proposal)
    return proposal.status


def result_of(proposal: Proposal) -> Advance:
    return from_json(Advance, proposal.result)


# What a proposal holds


def test_a_proposed_program_is_calculated_and_nothing_else_is_made(
    session: Session, account: int
) -> None:
    entered: dict[str, Entered] = {lift: Weight(100, Unit.KG) for lift in LIFTS}
    entered[SQUAT] = OneRepMax(Weight(200, Unit.KG))
    proposal = proposed(session, account, NewProgram("531", KG, entered))
    result = result_of(proposal)
    assert result.state.track(SQUAT).training_max.explanation == "1RM 200 kg x 90% = TM 180 kg"
    assert {(track.cycle, track.week, track.opened_at) for track in result.state.tracks} == {
        (1, 1, NOW)
    }
    assert result.plans == plan(FIVE_THREE_ONE, result.state, KG)
    assert (proposal.kind, proposal.origin, proposal.status) == ("program", "user", "pending")
    assert (proposal.program_version, proposal.state_before, proposal.demo_after) == (
        0,
        None,
        False,
    )
    assert proposal.asked["training_maxes"][SQUAT] == {
        "method": "tested_1rm",
        "weight": {"amount": "200", "unit": "kg"},
    }
    assert session.scalar(select(func.count()).select_from(Program)) == 0


def test_a_program_without_training_maxes_is_a_demo_until_it_is_replaced(
    session: Session, account: int, program: Program
) -> None:
    assert program.demo
    own: dict[str, Entered] = {lift: Weight(90, Unit.KG) for lift in LIFTS}
    replacing = proposed(session, account, NewProgram("531", KG, own))
    assert not replacing.demo_after
    assert replacing.state_before == program.state
    assert replacing.program_version == 1


def test_a_skip_moves_one_lift_and_writes_its_routine_only(
    session: Session, account: int, program: Program
) -> None:
    proposal = proposed(session, account, Skip(SQUAT), at=LATER)
    result, before = result_of(proposal), from_json(ProgramState, program.state)
    assert [(track.track, track.week) for track in result.state.tracks if track.week != 1] == [
        (SQUAT, 2)
    ]
    assert result.state.track(BENCH) == before.track(BENCH)
    assert [exercise.track for routine in result.plans for exercise in routine.exercises] == [SQUAT]
    assert [(verdict.track, verdict.outcome) for verdict in result.verdicts] == [
        (SQUAT, Outcome.SKIPPED)
    ]
    assert session.scalars(
        select(ProposalTrack.track).where(ProposalTrack.status == "pending")
    ).all() == [SQUAT]


def test_new_preferences_plan_every_routine_again_and_move_nothing(
    session: Session, account: int, program: Program
) -> None:
    prefs = replace(KG, supplemental="bbb_50")
    proposal = proposed(session, account, NewPreferences(prefs))
    assert proposal.result["state"] == program.state
    assert len(result_of(proposal).plans) == 4
    assert proposal.preferences_before == to_json(KG)
    assert from_json(UserPrefs, proposal.preferences_after) == prefs
    assert proposal.demo_after


@pytest.mark.usefixtures("program")
def test_a_preference_that_alters_no_routine_is_still_a_proposal(
    session: Session, account: int
) -> None:
    proposal = proposed(session, account, NewPreferences(replace(KG, tm_ratio=85)))
    assert result_of(proposal).plans == ()


@pytest.mark.usefixtures("program")
def test_a_bar_in_another_unit_converts_every_training_max(session: Session, account: int) -> None:
    result = result_of(proposed(session, account, NewPreferences(LB)))
    assert {track.training_max.weight.unit for track in result.state.tracks} == {Unit.LB}
    assert len(result.plans) == 4


@pytest.mark.usefixtures("program")
@pytest.mark.parametrize(
    ("entered", "training_max"),
    [
        (Weight("102.5", Unit.KG), "102.5"),
        (OneRepMax(Weight(150, Unit.KG)), "135"),
        (OneRepMax(Weight(150, Unit.KG), 1), "135"),
    ],
)
def test_a_new_training_max_keeps_the_position_of_its_lift(
    session: Session, account: int, entered: Weight | OneRepMax, training_max: str
) -> None:
    result = result_of(proposed(session, account, NewTrainingMax(SQUAT, entered)))
    squat = result.state.track(SQUAT)
    assert (squat.training_max.weight.digits, squat.cycle, squat.week) == (training_max, 1, 1)
    assert [exercise.track for routine in result.plans for exercise in routine.exercises] == [SQUAT]
    assert result.verdicts == ()


LB_REQUEST = preferences("lb", supplemental="fsl")


@pytest.mark.usefixtures("program")
@pytest.mark.parametrize(
    ("asked", "stored"),
    [
        (Skip(SQUAT), {"track": "squat"}),
        (NewPreferences(replace(LB, supplemental="fsl")), LB_REQUEST),
        (DEMO, {"program": "531", "preferences": preferences(), "training_maxes": None}),
        (
            NewProgram(
                "531",
                LB,
                {
                    "overhead_press": Weight("100.5", Unit.LB),
                    "deadlift": OneRepMax(Weight(300, Unit.LB)),
                    "bench_press": OneRepMax(Weight(200, Unit.LB), 1),
                    "squat": OneRepMax(Weight(250, Unit.LB), 7),
                },
            ),
            {
                "program": "531",
                "preferences": preferences("lb"),
                "training_maxes": {
                    "overhead_press": direct("100.5", "lb"),
                    "deadlift": lifted("300", "lb"),
                    "bench_press": estimated("200", 1, "lb"),
                    "squat": estimated("250", 7, "lb"),
                },
            },
        ),
        (
            NewTrainingMax(SQUAT, Weight(100, Unit.KG)),
            {"track": "squat", "training_max": direct("100")},
        ),
        (
            NewTrainingMax(BENCH, OneRepMax(Weight(80, Unit.KG))),
            {"track": "bench_press", "training_max": lifted("80")},
        ),
        (
            NewTrainingMax(SQUAT, OneRepMax(Weight("100.5", Unit.KG), 5)),
            {"track": "squat", "training_max": estimated("100.5", 5)},
        ),
    ],
)
def test_what_was_asked_is_kept_whole_in_the_form_of_the_contract(
    session: Session, account: int, asked: Asked, stored: object
) -> None:
    proposal = proposed(session, account, asked)
    session.refresh(proposal)
    assert proposal.asked == stored


def test_what_hevy_held_before_is_the_plan_it_last_took(
    session: Session, account: int, program: Program
) -> None:
    routines = plan(FIVE_THREE_ONE, from_json(ProgramState, program.state), KG)
    written = {routine.session: to_json(routine) for routine in routines[1:]}
    owed_by = session.scalars(select(Change.id)).one()
    for routine in routines:
        held = ProgramRoutine(
            account_id=account,
            session=routine.session,
            change_id=owed_by,
            hevy="written" if routine.session in written else "failed",
            failure=None if routine.session in written else "hevy_routine_limit",
            written_plan=written.get(routine.session),
            written_at=NOW if routine.session in written else None,
        )
        session.merge(held)
    everything = proposed(session, account, NewPreferences(replace(KG, warmup=False)), "assistant")
    assert everything.routines_before == written
    one = proposed(session, account, Skip(SQUAT))
    [touched] = result_of(one).plans
    assert one.routines_before == {touched.session: written[touched.session]}


def test_what_hevy_holds_for_somebody_else_is_not_shown(session: Session, account: int) -> None:
    other = add_account(session, "user-2")
    adopt(session, proposed(session, other, DEMO))
    adopt(session, proposed(session, account, DEMO))
    theirs = update(ProgramRoutine).where(ProgramRoutine.account_id == other)
    session.execute(theirs.values(hevy="written", written_plan={}, written_at=NOW))
    assert proposed(session, account, Skip(SQUAT)).routines_before == {}


# What is refused


def test_without_a_program_only_a_program_can_be_proposed(session: Session, account: int) -> None:
    for asked in (Skip(SQUAT), NewPreferences(KG), NewTrainingMax(SQUAT, Weight(1, Unit.KG))):
        assert propose(session, account, "user", asked, NOW) is Missing.PROGRAM


@pytest.mark.usefixtures("program")
def test_a_track_the_program_does_not_have_is_missing(session: Session, account: int) -> None:
    curl = TrackSlug("curl")
    for asked in (Skip(curl), NewTrainingMax(curl, Weight(1, Unit.KG))):
        assert propose(session, account, "user", asked, NOW) is Missing.TRACK


@pytest.mark.usefixtures("program")
@pytest.mark.parametrize(
    ("changes", "fields"),
    [
        ({"bar": Weight(0, Unit.KG)}, ["bar"]),
        ({"tm_ratio": 91, "supplemental": "more"}, ["supplemental", "tm_ratio"]),
        ({"plates": (Plate(Weight(20, Unit.KG), 2),)}, ["plates"]),
        ({"bar": Weight("9" * 60, Unit.KG)}, ["bar"]),
    ],
)
def test_preferences_that_cannot_be_planned_with_name_the_field(
    session: Session, account: int, changes: dict[str, object], fields: list[str]
) -> None:
    prefs = replace(KG, **changes)  # type: ignore[arg-type]
    assert sorted(refused(session, account, NewPreferences(prefs))) == fields
    assert session.scalars(select(Proposal.status)).all() == ["applied"]


@pytest.mark.usefixtures("program")
@pytest.mark.parametrize(
    ("entered", "field"),
    [
        (Weight(0, Unit.KG), "weight"),
        (Weight(200, Unit.LB), "weight"),
        (OneRepMax(Weight("100.005", Unit.KG)), "weight"),
        (OneRepMax(Weight(100, Unit.KG), 100), "reps"),
        (OneRepMax(Weight(100, Unit.LB), 100), "weight"),
    ],
)
def test_a_training_max_the_engine_refuses_names_the_field(
    session: Session, account: int, entered: Weight | OneRepMax, field: str
) -> None:
    assert list(refused(session, account, NewTrainingMax(SQUAT, entered))) == [field]


def with_training_max(session: Session, account: int, amount: str, prefs: UserPrefs = KG) -> None:
    """A program at the edge of what a line of 80 characters holds."""
    maxes: dict[str, Entered] = {lift: Weight(amount, Unit.KG) for lift in LIFTS}
    assert adopt(session, proposed(session, account, NewProgram("531", prefs, maxes)))


HUNDREDTH = (Plate(Weight("0.01", Unit.KG)),)


@pytest.mark.parametrize(
    ("amount", "changes", "fields"),
    [
        # Each is fine alone.
        ("9" * 12 + ".37", {"plates": HUNDREDTH, "supplemental": "bbb_70"}, True),
        ("9" * 16 + ".5", {"supplemental": "fsl", "warmup": False}, {"supplemental": True}),
        (
            "100",
            {"bar": Weight("9" * 60, Unit.KG), "plates": (Plate(Weight(20, Unit.KG), 2),)},
            {"bar": False, "plates": True},
        ),
    ],
)
def test_a_preference_is_blamed_with_the_engines_sentence_only_when_it_is_its_own(
    session: Session, account: int, amount: str, changes: dict[str, Any], fields: Any
) -> None:
    with_training_max(session, account, amount)
    blamed = refused(session, account, NewPreferences(replace(KG, **changes)))
    if fields is True:
        fields = dict.fromkeys(changes, True)
    assert {name: messages != [UNPLANNABLE] for name, messages in blamed.items()} == fields


def test_a_program_too_light_for_the_new_unit_is_blamed_on_the_bar(
    session: Session, account: int
) -> None:
    with_training_max(session, account, "0.01")
    fields = refused(session, account, NewPreferences(replace(LB, warmup=False)))
    assert list(fields) == ["bar"]
    assert "too light to convert" in fields["bar"][0]


def test_a_skip_into_a_week_that_cannot_be_planned_is_refused(
    session: Session, account: int
) -> None:
    with_training_max(session, account, "1" * 18, replace(KG, plates=HUNDREDTH))
    assert adopt(session, proposed(session, account, Skip(SQUAT)))
    assert list(refused(session, account, Skip(SQUAT))) == ["track"]


@pytest.mark.usefixtures("program")
@pytest.mark.parametrize(
    "damage",
    [
        "state = jsonb_set(state, '{revision}', '2')",
        "state = state - 'tracks'",
        "preferences = jsonb_set(preferences, '{tm_ratio}', '91')",
    ],
)
@pytest.mark.parametrize("asked", [Skip(SQUAT), NewPreferences(LB)])
def test_a_stored_program_that_is_broken_is_never_blamed_on_the_request(
    session: Session, account: int, damage: str, asked: Asked
) -> None:
    session.execute(text(f"UPDATE programs SET {damage}"))
    with pytest.raises(BrokenProgram):
        propose(session, account, "user", asked, NOW)


# Holding tracks, and giving way


@pytest.mark.usefixtures("program")
def test_a_users_proposal_holds_its_track_against_everybody(session: Session, account: int) -> None:
    first = proposed(session, account, Skip(SQUAT))
    everything = NewPreferences(replace(KG, warmup=False))
    askers: tuple[SessionKind, ...] = ("user", "assistant")
    for by in askers:
        for asked in (Skip(SQUAT), everything, DEMO):
            assert propose(session, account, by, asked, NOW) == Conflict(first.id)
    assert status(session, first) == "pending"
    assert status(session, proposed(session, account, Skip(BENCH))) == "pending"


@pytest.mark.usefixtures("program")
@pytest.mark.parametrize("by", ["user", "assistant"])
def test_an_assistants_proposal_gives_way_to_the_next_for_its_track(
    session: Session, account: int, by: SessionKind
) -> None:
    squat, bench = (proposed(session, account, Skip(lift), "assistant") for lift in (SQUAT, BENCH))
    newer = proposed(session, account, Skip(SQUAT), by)
    assert (status(session, squat), squat.decided_at) == ("stale", None)
    assert (status(session, bench), status(session, newer)) == ("pending", "pending")


@pytest.mark.usefixtures("program")
def test_a_refused_request_displaces_nothing(session: Session, account: int) -> None:
    waiting = proposed(session, account, Skip(SQUAT), "assistant")
    holder = proposed(session, account, Skip(BENCH))
    proposed(session, account, Skip(PRESS))
    everything = NewPreferences(replace(KG, warmup=False))
    # Of the two that hold a lift, the older one.
    assert propose(session, account, "user", everything, NOW) == Conflict(holder.id)
    assert status(session, waiting) == "pending"


def test_a_first_program_is_held_like_any_other(session: Session, account: int) -> None:
    first = proposed(session, account, DEMO)
    assert propose(session, account, "user", DEMO, NOW) == Conflict(first.id)


def test_replacing_a_program_touches_the_tracks_of_both() -> None:
    front_squat = TrackSlug("front_squat")
    [*others, squat], [*days, last] = FIVE_THREE_ONE.tracks, FIVE_THREE_ONE.sessions
    other = replace(
        FIVE_THREE_ONE,
        slug="other",
        tracks=(*others, replace(squat, slug=front_squat)),
        sessions=(*days, replace(last, tracks=(front_squat,))),
    )
    maxes = {track.slug: direct_training_max(Weight(100, Unit.KG)) for track in other.tracks}
    current = CurrentProgram(other, initial_state(other, maxes, NOW), KG, demo=False, version=1)
    calculated = calculate(current, DEMO, NOW)
    assert isinstance(calculated, Calculated)
    assert calculated.tracks == {*LIFTS, front_squat}


# Superseding and expiry


@pytest.mark.usefixtures("program")
def test_a_proposal_is_stale_once_the_program_has_moved(session: Session, account: int) -> None:
    bench = proposed(session, account, Skip(BENCH))
    # Not by a proposal that is accepted, which the others follow.
    session.execute(update(Program).values(version=Program.version + 1))
    assert not adopt(session, bench)
    assert status(session, bench) == "stale"
    assert adopt(session, proposed(session, account, Skip(SQUAT)))
    again = proposed(session, account, Skip(BENCH))
    assert again.program_version == 3
    assert result_of(again).state.track(SQUAT).week == 2
    assert adopt(session, again)


@pytest.mark.parametrize("ended", ["rejected", "displaced", "expired"])
def test_a_proposal_that_ended_cannot_be_applied_although_the_version_is_still_its_own(
    session: Session, account: int, program: Program, ended: str
) -> None:
    proposal = proposed(session, account, Skip(SQUAT), "assistant")
    now = NOW
    if ended == "rejected":
        assert reject(session, proposal, "user", now) is None
    elif ended == "displaced":
        proposed(session, account, Skip(SQUAT))
    else:
        now += PROPOSAL_LIFETIME
    before = program.state
    assert not adopt(session, proposal, now)
    session.refresh(program)
    assert (program.version, program.state) == (1, before)
    assert status(session, proposal) == ("rejected" if ended == "rejected" else "stale")


@pytest.mark.usefixtures("program")
def test_of_an_accept_and_a_rejection_at_once_one_wins(
    session: Session, account: int, engine: Engine
) -> None:
    session.commit()

    def accept(proposal_id: int) -> bool:
        with Session(engine) as own, own.begin():
            proposal = own.get_one(Proposal, proposal_id)
            together.wait()
            return adopt(own, proposal)

    def refuse(proposal_id: int) -> bool:
        with Session(engine) as own, own.begin():
            proposal = own.get_one(Proposal, proposal_id)
            together.wait()
            return reject(own, proposal, "user", NOW) is None

    version = 1
    with ThreadPoolExecutor(2) as pool:
        for _ in range(40):
            proposal = proposed(session, account, Skip(SQUAT))
            session.commit()
            together = Barrier(2, timeout=10)
            applied, rejected = pool.submit(accept, proposal.id), pool.submit(refuse, proposal.id)
            assert applied.result() != rejected.result()
            version += applied.result()
            assert status(session, proposal) == ("applied" if applied.result() else "rejected")
            assert session.scalars(select(Program.version)).one() == version
            session.commit()


@pytest.mark.usefixtures("program")
def test_a_proposal_expires_and_lets_go_of_its_track(session: Session, account: int) -> None:
    proposal = proposed(session, account, Skip(SQUAT))
    end = NOW + PROPOSAL_LIFETIME
    mark_stale(session, account, end - timedelta(seconds=1))
    assert status(session, proposal) == "pending"
    proposed(session, account, Skip(SQUAT), at=end)
    assert (status(session, proposal), proposal.decided_at) == ("stale", None)


def test_the_proposals_of_another_account_are_left_alone(session: Session, account: int) -> None:
    other = add_account(session, "user-2")
    theirs = proposed(session, other, DEMO)
    mine = proposed(session, account, DEMO)
    assert adopt(session, mine)
    mark_stale(session, account, NOW + 2 * PROPOSAL_LIFETIME)
    assert status(session, theirs) == "pending"


@pytest.mark.usefixtures("program")
@pytest.mark.parametrize("first_by", ["user", "assistant"])
def test_of_two_proposals_made_at_once_the_second_sees_the_first(
    session: Session, account: int, engine: Engine, first_by: SessionKind
) -> None:
    session.commit()

    def second() -> str:
        with Session(engine) as other, other.begin():
            answer = propose(other, account, "assistant", Skip(SQUAT), NOW)
            return answer.status if isinstance(answer, Proposal) else str(answer)

    first = proposed(session, account, Skip(SQUAT), first_by)
    with ThreadPoolExecutor(1) as pool:
        waiting = pool.submit(second)
        try:
            wait_for_a_blocked_query(engine)
        finally:
            session.commit()
        answer = waiting.result(timeout=10)
    held = first_by == "user"
    assert answer == (str(Conflict(first.id)) if held else "pending")
    assert status(session, first) == ("pending" if held else "stale")


@pytest.mark.usefixtures("program")
def test_a_crowd_of_proposals_for_one_lift_leaves_one(
    session: Session, account: int, engine: Engine
) -> None:
    session.commit()

    def ask(_: int) -> bool:
        with Session(engine) as other, other.begin():
            return isinstance(propose(other, account, "user", Skip(SQUAT), NOW), Proposal)

    with ThreadPoolExecutor(8) as pool:
        assert sorted(pool.map(ask, range(16))) == [False] * 15 + [True]


def test_a_sign_in_does_not_wait_for_a_proposal(
    session: Session, account: int, engine: Engine
) -> None:
    session.commit()
    mark_stale(session, account, NOW)
    with Session(engine) as other, other.begin():
        other.execute(text("SET LOCAL lock_timeout = '1s'"))
        add_token(other, account)


def test_nothing_is_proposed_for_an_account_that_was_removed(
    session: Session, account: int
) -> None:
    remove_account(session, "user-1")
    with pytest.raises(AccountGone):
        propose(session, account, "user", DEMO, NOW)


# Rejecting


@pytest.mark.usefixtures("program")
def test_rejecting_frees_the_track_and_a_second_time_changes_nothing(
    session: Session, account: int
) -> None:
    proposal = proposed(session, account, Skip(SQUAT))
    for now in (LATER, LATER + timedelta(hours=1)):
        assert reject(session, proposal, "user", now) is None
        assert (status(session, proposal), proposal.decided_at) == ("rejected", LATER)
    assert session.get_one(Program, account).version == 1
    proposed(session, account, Skip(SQUAT))


@pytest.mark.usefixtures("program")
def test_rejecting_a_stale_proposal_leaves_it_stale(session: Session, account: int) -> None:
    proposal = proposed(session, account, Skip(SQUAT))
    assert reject(session, proposal, "user", NOW + PROPOSAL_LIFETIME) is None
    assert (status(session, proposal), proposal.decided_at) == ("stale", None)


def test_an_applied_proposal_cannot_be_rejected(session: Session, account: int) -> None:
    proposal = proposed(session, account, DEMO)
    adopt(session, proposal)
    assert reject(session, proposal, "user", LATER) is NotRejected.APPLIED
    assert status(session, proposal) == "applied"


@pytest.mark.usefixtures("program")
def test_a_rejection_sees_what_was_decided_after_the_proposal_was_read(
    session: Session, account: int, engine: Engine
) -> None:
    proposal = proposed(session, account, Skip(SQUAT))
    session.commit()
    assert proposal.status == "pending"
    with Session(engine) as other, other.begin():
        assert adopt(other, other.get_one(Proposal, proposal.id))
    assert reject(session, proposal, "user", NOW) is NotRejected.APPLIED


def test_an_assistant_is_refused_before_it_learns_what_became_of_a_users_proposal(
    session: Session, account: int
) -> None:
    proposal = proposed(session, account, DEMO)
    adopt(session, proposal)
    assert reject(session, proposal, "assistant", NOW) is NotRejected.NOT_THE_ASSISTANTS


@pytest.mark.usefixtures("program")
def test_an_assistant_rejects_its_own_proposals_and_no_other(
    session: Session, account: int
) -> None:
    own = proposed(session, account, Skip(SQUAT), "assistant")
    users = proposed(session, account, Skip(BENCH))
    assert reject(session, own, "assistant", LATER) is None
    assert reject(session, users, "assistant", LATER) is NotRejected.NOT_THE_ASSISTANTS
    assert (status(session, own), status(session, users)) == ("rejected", "pending")


# The tables


NEW_TABLES = {
    *("account_settings", "programs", "program_routines", "proposals", "proposal_tracks"),
    *("changes", "change_routines"),
}


def fill(session: Session, user: str) -> int:
    """A row in every table of an account's program."""
    account = add_account(session, user)
    replace_switches(session, account, Switches(automatic=True))
    adopt(session, proposed(session, account, DEMO))
    proposed(session, account, Skip(SQUAT))
    session.flush()
    return account


def test_removing_an_account_empties_every_table_that_names_it(session: Session) -> None:
    fill(session, "user-1")
    left = fill(session, "user-2")
    tables = [table for table in Base.metadata.sorted_tables if table.name in NEW_TABLES]
    assert len(tables) == len(NEW_TABLES)
    remove_account(session, "user-1")
    for table in tables:
        assert set(session.scalars(select(table.c.account_id))) == {left}, table.name


@pytest.mark.parametrize(
    ("constraint", "statement"),
    [
        (
            "programs_pkey",
            "INSERT INTO programs (account_id, version, state, preferences, demo,"
            " created_at) SELECT account_id, version, state, preferences, demo, created_at"
            " FROM programs",
        ),
        ("known_program", 'UPDATE programs SET state = state || \'{"program": "532"}\''),
        ("version_from_1", "UPDATE programs SET version = 0"),
        ("known_hevy_write", "UPDATE program_routines SET hevy = 'lost'"),
        ("known_failure", "UPDATE program_routines SET hevy = 'failed', failure = 'other'"),
        ("failure_when_failed", "UPDATE program_routines SET hevy = 'failed'"),
        ("plan_with_time", "UPDATE program_routines SET written_at = now()"),
        ("written_has_time", "UPDATE program_routines SET hevy = 'written'"),
        ("known_proposal_kind", "UPDATE proposals SET kind = 'undo'"),
        ("known_origin", "UPDATE proposals SET origin = 'webhook'"),
        ("known_status", "UPDATE proposals SET status = 'expired'"),
        ("workout_origin", "UPDATE proposals SET origin = 'workout'"),
        ("workout_when_judged", "UPDATE proposals SET workout_id = 1"),
        ("time_when_decided", "UPDATE proposals SET status = 'rejected', decided_at = NULL"),
        ("before_when_program", "UPDATE proposals SET program_version = 1"),
        (
            "program_comes_first",
            "UPDATE proposals SET program_version = 0, state_before = NULL,"
            " preferences_before = NULL",
        ),
        ("program_comes_first", "UPDATE proposals SET program_version = -1 WHERE kind = 'skip'"),
        (
            "one_pending_proposal_per_track",
            "WITH twin AS (INSERT INTO proposals (account_id, kind,"
            " origin, status, created_at, expires_at, program_version, asked, state_before,"
            " preferences_before, routines_before, result, preferences_after, demo_after)"
            " SELECT account_id, kind, origin, status, created_at, expires_at, program_version,"
            " asked, state_before, preferences_before, routines_before, result,"
            " preferences_after, demo_after"
            " FROM proposals WHERE status = 'pending' RETURNING *)"
            " INSERT INTO proposal_tracks SELECT id, 'squat', account_id, status FROM twin",
        ),
        (
            "proposal_tracks_proposal_id_account_id_status_fkey",
            "UPDATE proposal_tracks SET status = 'stale' WHERE status = 'pending'",
        ),
    ],
)
def test_the_database_refuses_what_no_code_path_should_write(
    session: Session, constraint: str, statement: str
) -> None:
    fill(session, "user-1")
    with pytest.raises(IntegrityError) as refusal:
        session.execute(text(statement))
    assert refusal.value.orig.diag.constraint_name == constraint  # type: ignore[union-attr]


def test_the_database_knows_every_program_on_offer(session: Session) -> None:
    for slug in PROGRAMS:
        account = add_account(session, slug)
        assert adopt(session, proposed(session, account, NewProgram(slug, KG, None)))
        stored = session.get_one(Program, account)
        assert (stored.program, stored.revision) == (slug, PROGRAMS[slug].revision)


def test_the_tables_can_be_taken_away_from_under_their_rows_and_come_back(
    database: Engine, development_url: URL, monkeypatch: pytest.MonkeyPatch
) -> None:
    with empty_database(development_url, f"{database.url.database}_filled") as url:
        monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        engine = create_engine(url)
        command.upgrade(Config(ALEMBIC_INI), "head")
        for user in ("user-1", "user-2"):
            with Session(engine) as session, session.begin():
                fill(session, user)
            command.downgrade(Config(ALEMBIC_INI), "0003")
            assert not NEW_TABLES & set(inspect(engine).get_table_names())
            command.upgrade(Config(ALEMBIC_INI), "head")
        with Session(engine) as session:
            assert session.scalar(select(func.count()).select_from(Account)) == 2
            assert session.scalar(select(func.count()).select_from(Proposal)) == 0
        engine.dispose()
