"""What Ninety decides about a workout that Hevy announced, and in whatever order they arrive."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta
from threading import Barrier

import pytest
from alembic import command
from alembic.config import Config
from ninety_engine.codec import from_json, to_json
from ninety_engine.core import count_anyway, plan
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.plans import Advance
from ninety_engine.prefs import default_prefs
from ninety_engine.program import TrackSlug
from ninety_engine.state import Outcome
from ninety_engine.weights import Unit
from sqlalchemy import (
    URL,
    Engine,
    create_engine,
    delete,
    func,
    inspect,
    select,
    text,
    update,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from server.config.settings import REPOSITORY_ROOT
from server.domain.accounts.locking import lock_account
from server.domain.accounts.models import SessionKind
from server.domain.accounts.removing import remove_account
from server.domain.base import Base
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.hevy_routines.models import HevyExercise, HevyRoutine
from server.domain.programs.standing import standing
from server.domain.proposals import proposing
from server.domain.proposals.calculating import Asked, NewPreferences, Skip
from server.domain.proposals.deciding import reject
from server.domain.proposals.models import Proposal, ProposalOrigin, ProposalTrack
from server.domain.proposals.proposing import (
    PROPOSAL_LIFETIME,
    mark_all_stale,
    mark_stale,
    propose,
)
from server.domain.settings.switches import Switches, replace_switches
from server.domain.webhooks.models import WebhookRecording
from server.domain.workouts.judging import judge_workout
from server.domain.workouts.models import Workout
from server.domain.workouts.queueing import queue_deliveries
from server.hevy.api_stub import HevyApiStub
from server.tests.accounts import NOW, wait_for_a_blocked_query
from server.tests.conftest import ALEMBIC_INI, empty_database
from server.tests.workouts import (
    KG,
    LIFTS,
    accept,
    announce,
    connect,
    day,
    deliver,
    drain_for,
    hevy_workout,
    main_sets,
    program_state,
    proposals_of,
    record,
    sets_as_planned,
    start_program,
)

RULES = (REPOSITORY_ROOT / "docs/RULES-531.md").read_text()
BENCH, SQUAT = TrackSlug("bench_press"), TrackSlug("squat")
AS_PLANNED = "62.5x5, 70x5, 80x8"
HOUR = timedelta(hours=1)
STAYS = "2 of 3 main sets logged: bench press stays in week 1"


def table(section: str) -> list[list[str]]:
    """The rows of the table in a section of the rules, as they are written there."""
    lines = RULES.split(f"\n{section} ", 1)[1].split("\n#", 1)[0].splitlines()
    rows = [[cell.strip(" `") for cell in one.split("|")[1:-1]] for one in lines if one[:1] == "|"]
    return rows[2:]


@pytest.fixture
def account(sessions: sessionmaker[Session]) -> Iterator[HevyAccount]:
    """At the start of the program of section 11.2, whose bench press is that of section 12."""
    account = connect(sessions)
    start_program(account)
    yield account
    with sessions.begin() as session:
        session.execute(delete(WebhookRecording))


def held(workout: Workout) -> tuple[str, str | None]:
    return workout.status, workout.held


def proposed(
    account: HevyAccount, asked: Asked, by: SessionKind = "user", now: datetime = NOW
) -> Proposal:
    with account.sessions.begin() as session:
        proposal = propose(session, account.account_id, by, asked, now)
        assert isinstance(proposal, Proposal)
        session.expunge(proposal)
    return proposal


def turn_down(
    account: HevyAccount, proposal: Proposal, now: datetime, by: SessionKind = "user"
) -> None:
    with account.sessions.begin() as session:
        assert reject(session, session.get_one(Proposal, proposal.id), by, now) is None


def look(account: HevyAccount, now: datetime) -> None:
    """Whatever reads proposals does this first."""
    with account.sessions.begin() as session:
        mark_stale(session, account.account_id, now)


def switch(account: HevyAccount, **switches: bool) -> None:
    with account.sessions.begin() as session:
        replace_switches(session, account.account_id, Switches(**switches))


def count(account: HevyAccount) -> int:
    with account.sessions() as session:
        return session.scalar(select(func.count()).select_from(Workout)) or 0


# The tables of the rules


@pytest.mark.parametrize("row", table("## 12."), ids=lambda row: row[1])
def test_every_row_of_section_12_is_judged_as_the_rules_say(
    account: HevyAccount, row: list[str]
) -> None:
    sets, _, _, outcome, amrap, then = row
    workout = deliver(account, hevy_workout("workout-1", day(1), sets))
    assert (workout.source, workout.started_at, workout.session) == ("hevy", day(1), BENCH)
    [verdict] = workout.verdicts
    if then == "week 1":
        assert held(workout) == ("held", outcome)
        explanation = STAYS if outcome == "partial" else None
        assert verdict == {
            "track": BENCH,
            "outcome": None,
            "held": outcome,
            "explanation": explanation,
        }
        assert proposals_of(account, workout) == []
        return
    assert held(workout) == ("proposed", None)
    assert verdict == {"track": BENCH, "outcome": outcome, "held": None, "explanation": None}
    [proposal] = proposals_of(account, workout)
    assert (proposal.kind, proposal.origin, proposal.status) == ("workout", "workout", "pending")
    assert proposal.asked == {"workout_id": str(workout.id)}
    result, before = from_json(Advance, proposal.result), program_state(account)
    bench = result.state.track(BENCH)
    assert f"week {bench.week}" == then
    quoted = bench.results[0].amrap
    assert quoted is not None and f"{quoted.weight.digits}x{quoted.reps}" == amrap
    assert [one for one in result.state.tracks if one.track != BENCH] == [
        one for one in before.tracks if one.track != BENCH
    ]
    assert [str(routine.session) for routine in result.plans] == [BENCH]


def test_the_ten_events_of_section_11_2_give_its_proposals(account: HevyAccount) -> None:
    lifts = {"Press": "overhead_press", "Deadlift": "deadlift", "Bench": BENCH, "Squat": SQUAT}
    rows = table("### 11.2")
    assert len(rows) == 10
    delivered = ""
    for number, (on, name, event, outcome, *positions, following, rewritten) in enumerate(rows):
        lift, now = lifts[name], day(int(on)) + HOUR
        if event == "user skips the week":
            waiting = [proposed(account, Skip(TrackSlug(lift)), now=now)]
        elif event == "same workout delivered again":
            before = record(account, delivered)
            announce(account.sessions, delivered)
            drain_for(account, now)
            again = record(account, delivered)
            assert held(again) == held(before) == ("counted", None)
            assert len(proposals_of(account, again)) == 1
            # And read once more, the engine calls it what the table does.
            with account.sessions.begin() as session:
                stored = session.get_one(Workout, again.id)
                stored.status, stored.queued_at = "queued", now
                session.flush()
                assert isinstance(account.reads, HevyApiStub)
                judge_workout(session, stored, account.reads.workouts[-1], now)
                assert held(stored) == ("held", outcome)
            waiting = []
        else:
            sets = sets_as_planned(account, lift)
            if event == "first two sets only":
                sets = sets[:2]
            elif event == "80 x 3 on the last set":
                sets[2] = "80x3"
            else:
                assert event in ("all sets", "deload done")
            delivered = f"workout-{number}"
            read = hevy_workout(delivered, day(int(on)), ", ".join(sets), lift, f"user-1-{lift}")
            workout = deliver(account, read)
            [verdict] = workout.verdicts
            assert outcome in (verdict["outcome"], verdict["held"])
            assert workout.status == ("held" if rewritten == "none" else "proposed")
            waiting = proposals_of(account, workout)
        if rewritten == "none":
            assert waiting == []
        else:
            [proposal] = waiting
            [routine] = from_json(Advance, proposal.result).plans
            weights = " / ".join(weight for weight, _ in main_sets(routine))
            assert rewritten == f"{name}: {weights}"
            assert accept(account, proposal, now)
        state = program_state(account)
        assert [f"{one.cycle}.{one.week}" for one in map(state.track, LIFTS)] == positions
        assert standing(FIVE_THREE_ONE, state).next_session == lifts[following]
    assert program_state(account).track(LIFTS[0]).training_max.weight.digits == "62.5"


def test_a_workout_in_pounds_is_judged_in_the_kilograms_hevy_has(
    sessions: sessionmaker[Session],
) -> None:
    account = connect(sessions)
    start_program(account, default_prefs(FIVE_THREE_ONE, Unit.LB), dict.fromkeys(LIFTS, 285))
    # What Ninety sent for week 1 of section 10.3.
    sets = "83.915x5, 97.522x5, 108.862x9"
    workout = deliver(account, hevy_workout("w", day(1), sets, "squat", "user-1-squat"))
    assert held(workout) == ("proposed", None)


# What is not judged, and why


@pytest.mark.parametrize("routine", [None, "users-own", "user-2-bench_press"])
def test_a_workout_from_no_routine_of_ninety_is_held_as_such(
    account: HevyAccount, routine: str | None
) -> None:
    connect(account.sessions, user="user-2")
    workout = deliver(account, hevy_workout("w", day(1), AS_PLANNED, routine=routine))
    assert held(workout) == ("held", "not_ninety")
    assert (workout.session, workout.verdicts) == (None, [])


def test_what_is_a_lift_for_somebody_else_is_not_one_for_the_account(account: HevyAccount) -> None:
    connect(account.sessions, user="user-2")
    with account.sessions.begin() as session:
        session.execute(delete(HevyExercise).where(HevyExercise.account_id == account.account_id))
    assert deliver(account, hevy_workout("w", day(1), AS_PLANNED)).held == "partial"


def test_without_a_program_a_workout_is_recorded_and_held(sessions: sessionmaker[Session]) -> None:
    account = connect(sessions)
    workout = deliver(account, hevy_workout("w", day(1), AS_PLANNED))
    assert (held(workout), workout.started_at) == (("held", "no_program"), day(1))


def test_while_the_account_is_paused_a_workout_is_held_and_not_judged(account: HevyAccount) -> None:
    switch(account, paused=True)
    workout = deliver(account, hevy_workout("w", day(1), AS_PLANNED))
    assert (held(workout), workout.verdicts) == (("held", "paused"), [])
    switch(account, paused=False)
    drain_for(account, day(2))
    assert held(record(account, "w")) == ("held", "paused")


def test_a_workout_from_before_the_program_is_stale(account: HevyAccount) -> None:
    assert held(deliver(account, hevy_workout("w", NOW, AS_PLANNED))) == ("held", "stale")


@pytest.mark.parametrize("sets", [AS_PLANNED, "62.5x5"])
def test_a_workout_for_a_track_that_waits_for_the_user_is_held_whatever_is_in_it(
    account: HevyAccount, sets: str
) -> None:
    waiting = proposed(account, Skip(BENCH))
    workout = deliver(account, hevy_workout("w", day(1), sets))
    assert held(workout) == ("held", "awaiting_decision")
    assert (workout.session, workout.verdicts) == (BENCH, [])
    turn_down(account, waiting, day(2))
    drain_for(account, day(2))
    now_judged = ("proposed", None) if sets == AS_PLANNED else ("held", "partial")
    assert held(record(account, "w")) == now_judged


def test_a_proposal_for_another_track_holds_no_workout(account: HevyAccount) -> None:
    proposed(account, Skip(SQUAT))
    assert deliver(account, hevy_workout("w", day(1), AS_PLANNED)).status == "proposed"


def test_an_assistants_proposal_gives_way_to_a_workout_that_moves_the_track(
    account: HevyAccount,
) -> None:
    waiting = proposed(account, Skip(BENCH), "assistant")
    assert deliver(account, hevy_workout("w1", day(1), "62.5x5")).held == "partial"
    with account.sessions() as session:
        assert session.get_one(Proposal, waiting.id).status == "pending"
    assert deliver(account, hevy_workout("w2", day(1), AS_PLANNED)).status == "proposed"
    with account.sessions() as session:
        assert session.get_one(Proposal, waiting.id).status == "stale"


# Every order of delivery


def test_a_workout_announced_many_times_is_one_record_and_one_proposal(
    account: HevyAccount,
) -> None:
    for _ in range(3):
        announce(account.sessions, "w")
    first = deliver(account, hevy_workout("w", day(1), AS_PLANNED))
    for _ in range(2):
        announce(account.sessions, "w")
        drain_for(account, day(2))
    assert count(account) == 1
    assert len(proposals_of(account, record(account, "w"))) == 1
    assert (first.id, first.status) == (record(account, "w").id, "proposed")


@pytest.mark.parametrize("decision", ["counted", "rejected"])
def test_a_workout_announced_again_after_the_users_decision_stays_as_decided(
    account: HevyAccount, decision: str
) -> None:
    workout = deliver(account, hevy_workout("w", day(1), AS_PLANNED))
    [proposal] = proposals_of(account, workout)
    if decision == "counted":
        assert accept(account, proposal, day(2))
    else:
        turn_down(account, proposal, day(2))
    assert held(record(account, "w")) == (decision, None)
    announce(account.sessions, "w")
    drain_for(account, day(3))
    assert held(record(account, "w")) == (decision, None)
    assert len(proposals_of(account, workout)) == 1
    assert program_state(account).track(BENCH).week == (2 if decision == "counted" else 1)


def test_of_two_workouts_that_arrive_together_the_older_moves_the_track(
    account: HevyAccount,
) -> None:
    assert isinstance(account.reads, HevyApiStub)
    account.reads.workouts.append(hevy_workout("later", day(3), AS_PLANNED))
    announce(account.sessions, "later")
    deliver(account, hevy_workout("earlier", day(1), AS_PLANNED), day(4))
    assert held(record(account, "earlier")) == ("proposed", None)
    assert held(record(account, "later")) == ("held", "awaiting_decision")


def test_an_earlier_workout_that_arrives_later_waits_and_is_stale_once_the_later_one_counted(
    account: HevyAccount,
) -> None:
    later = deliver(account, hevy_workout("later", day(5), AS_PLANNED))
    waits = deliver(account, hevy_workout("earlier", day(1), AS_PLANNED), day(5) + HOUR)
    assert held(waits) == ("held", "awaiting_decision")
    [proposal] = proposals_of(account, later)
    assert accept(account, proposal, day(6))
    assert held(record(account, "earlier")) == ("held", "stale")
    late = deliver(account, hevy_workout("earliest", day(2), AS_PLANNED), day(7))
    assert held(late) == ("held", "stale")
    assert program_state(account).track(BENCH).week == 2


def test_a_routine_that_is_recorded_while_a_workout_waits_to_be_judged_is_known(
    account: HevyAccount, database: Engine
) -> None:
    """As when accepting a change made it again, under another ID."""
    assert isinstance(account.reads, HevyApiStub)
    account.reads.workouts.append(hevy_workout("w", day(1), AS_PLANNED, routine="made-again"))
    announce(account.sessions, "w")
    queue_deliveries(account.sessions, day(1))
    with ThreadPoolExecutor(1) as pool:
        with account.sessions.begin() as session:
            lock_account(session, account.account_id)
            session.execute(
                update(HevyRoutine)
                .where(HevyRoutine.account_id == account.account_id, HevyRoutine.session == BENCH)
                .values(hevy_id="made-again")
            )
            judged = pool.submit(drain_for, account, day(2))
            wait_for_a_blocked_query(database)
        judged.result(timeout=10)
    assert held(record(account, "w")) == ("proposed", None)


def test_two_workers_that_read_the_same_workout_make_one_proposal(account: HevyAccount) -> None:
    read = hevy_workout("w", day(1), AS_PLANNED)
    with account.sessions.begin() as session:
        values = {"hevy_id": "w", "status": "queued", "queued_at": NOW, "attempts": 0}
        workout = Workout(account_id=account.account_id, source="hevy", verdicts=[], **values)
        session.add(workout)
        session.flush()
        workout_id = workout.id
    together = Barrier(2, timeout=10)

    def judge() -> None:
        with account.sessions.begin() as session:
            stored = session.get_one(Workout, workout_id)
            together.wait()
            judge_workout(session, stored, read, day(2))

    with ThreadPoolExecutor(2) as pool:
        for judged in [pool.submit(judge) for _ in range(2)]:
            judged.result()
    assert record(account, "w").status == "proposed"
    assert len(proposals_of(account, record(account, "w"))) == 1


# What a proposal that decided nothing leaves behind


def test_what_a_workout_moves_goes_on_when_a_change_to_another_lift_is_accepted(
    account: HevyAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    workout = deliver(account, hevy_workout("w", day(1), AS_PLANNED))
    waiting = deliver(account, hevy_workout("w2", day(2), AS_PLANNED))
    [old] = proposals_of(account, workout)
    another = proposed(account, Skip(SQUAT), now=day(2))
    assert accept(account, another, day(2))
    monkeypatch.setattr(HevyApiStub, "workout", lambda *_, **__: pytest.fail("Hevy was read"))
    for _ in range(3):
        drain_for(account, day(2))
    [new] = proposals_of(account, workout)
    assert (new.id, new.origin, new.status) == (old.id, "workout", "pending")
    assert held(record(account, "w")) == ("proposed", None)
    assert held(record(account, "w2")) == held(waiting) == ("held", "awaiting_decision")
    before, after = from_json(Advance, old.result), from_json(Advance, new.result)
    assert (after.plans, after.verdicts) == (before.plans, before.verdicts)
    assert after.state.track(SQUAT) == program_state(account).track(SQUAT)
    assert accept(account, new, day(3))
    assert [program_state(account).track(lift).week for lift in (BENCH, SQUAT)] == [2, 2]


def test_a_workout_is_judged_again_against_what_the_program_has_become(
    account: HevyAccount,
) -> None:
    deliver(account, hevy_workout("w", day(1), AS_PLANNED))
    with account.sessions.begin() as session:
        # What an undo or a later change can do: the bench is lighter than the sets were.
        session.execute(
            text(
                "UPDATE programs SET version = version + 1,"
                " state = jsonb_set(state, '{tracks,2,training_max,weight,amount}', '\"150\"')"
            )
        )
        session.execute(
            text(
                "UPDATE programs SET"
                " state = jsonb_set(state, '{tracks,2,first_stage_tm,amount}', '\"150\"')"
            )
        )
    look(account, day(2))
    drain_for(account, day(2))
    assert held(record(account, "w")) == ("held", "off_plan")


def test_a_workout_whose_proposal_expired_is_judged_again(account: HevyAccount) -> None:
    workout = deliver(account, hevy_workout("w", day(1), AS_PLANNED))
    end = day(1) + HOUR + PROPOSAL_LIFETIME
    look(account, end)
    assert record(account, "w").status == "queued"
    drain_for(account, end)
    assert [one.status for one in proposals_of(account, workout)] == ["stale", "pending"]


def end(account: HevyAccount, proposal: Proposal, ending: str, now: datetime) -> datetime:
    """Return when it had ended, and nothing has looked at it since but what ended it."""
    if ending == "rejected":
        turn_down(account, proposal, now)
    elif ending == "applied":
        assert accept(account, proposal, now)
    elif ending == "moved":
        assert accept(account, proposed(account, Skip(SQUAT), now=now), now)
    else:
        now = proposal.expires_at
    return now


@pytest.mark.parametrize(
    ("ending", "first", "second", "proposals"),
    [
        ("rejected", ("rejected", None), ("proposed", None), (1, 1)),
        ("applied", ("counted", None), ("held", "stale"), (1, 0)),
        ("expired", ("proposed", None), ("held", "awaiting_decision"), (2, 0)),
        ("moved", ("proposed", None), ("held", "awaiting_decision"), (1, 0)),
    ],
)
def test_a_workout_that_waited_follows_the_proposal_it_waited_for(
    account: HevyAccount,
    ending: str,
    first: tuple[str, str | None],
    second: tuple[str, str | None],
    proposals: tuple[int, int],
) -> None:
    one = deliver(account, hevy_workout("w1", day(1), AS_PLANNED))
    two = deliver(account, hevy_workout("w2", day(2), AS_PLANNED))
    assert held(two) == ("held", "awaiting_decision")
    now = end(account, proposals_of(account, one)[0], ending, day(3))
    for _ in range(3):
        # Nobody opens the app: the worker finds what expired.
        drain_for(account, now)
        assert (held(record(account, "w1")), held(record(account, "w2"))) == (first, second)
        made = len(proposals_of(account, one)), len(proposals_of(account, two))
        assert made == proposals


@pytest.mark.parametrize(
    ("asked", "planned", "waited"),
    [
        (Skip(BENCH), 1, ("held", "stale")),
        (NewPreferences(replace(KG, warmup=False)), 4, ("held", "stale")),
        # It holds every track, and none of its routines becomes another.
        (NewPreferences(replace(KG, tm_ratio=85)), 0, ("proposed", None)),
    ],
)
def test_a_workout_is_stale_only_when_the_accepted_change_plans_its_routine_anew(
    account: HevyAccount, asked: Asked, planned: int, waited: tuple[str, str | None]
) -> None:
    change = proposed(account, asked)
    assert len(change.result["plans"]) == planned
    workout = deliver(account, hevy_workout("w", day(1), AS_PLANNED))
    assert held(workout) == ("held", "awaiting_decision")
    assert accept(account, change, day(2))
    for _ in range(3):
        drain_for(account, day(2))
    assert held(record(account, "w")) == waited
    # The record and the engine say the same.
    [bench] = [one for one in program_state(account).tracks if one.track == BENCH]
    assert (day(1) <= bench.opened_at) == (waited[1] == "stale")
    assert len(proposals_of(account, workout)) == (waited[0] == "proposed")


def test_a_backlog_is_worked_off_one_decision_at_a_time_and_nothing_is_left_behind(
    account: HevyAccount,
) -> None:
    other = connect(account.sessions, account.reads, "user-2")
    start_program(other)
    assert isinstance(account.reads, HevyApiStub)
    # Announced the newest first.
    for on in (4, 3, 2, 1):
        squat = ", ".join(sets_as_planned(account, SQUAT))
        for user in ("user-1", "user-2"):
            for lift, sets in ((BENCH, AS_PLANNED), (SQUAT, squat)):
                name = f"{user}-{lift}-{on}"
                read = hevy_workout(name, day(on), sets, lift, f"{user}-{lift}")
                account.reads.workouts.append(read)
                announce(account.sessions, name, user)

    def all_of(owner: HevyAccount, user: str, lift: str) -> list[str]:
        for _ in range(3):
            drain_for(account, day(5))
        rows = [record(owner, f"{user}-{lift}-{on}") for on in (1, 2, 3, 4)]
        return [row.held or row.status for row in rows]

    def decide_on(on: int, ending: str) -> None:
        workout = record(account, f"user-1-{BENCH}-{on}")
        end(account, proposals_of(account, workout)[-1], ending, day(5))

    waits = "awaiting_decision"
    untouched = ["proposed", waits, waits, waits]
    assert all_of(account, "user-1", BENCH) == untouched
    decide_on(1, "rejected")
    assert all_of(account, "user-1", BENCH) == ["rejected", "proposed", waits, waits]
    decide_on(2, "rejected")
    assert all_of(account, "user-1", BENCH) == ["rejected", "rejected", "proposed", waits]
    # Neither another lift nor another account had anything decided about it.
    assert all_of(account, "user-1", SQUAT) == untouched
    [first_squat] = proposals_of(account, record(account, f"user-1-{SQUAT}-1"))
    decide_on(3, "applied")
    assert all_of(account, "user-1", BENCH) == ["rejected", "rejected", "counted", "stale"]
    assert all_of(account, "user-1", SQUAT) == untouched
    [still] = proposals_of(account, record(account, f"user-1-{SQUAT}-1"))
    assert (still.id, still.status) == (first_squat.id, "pending")
    for lift in (BENCH, SQUAT):
        assert all_of(other, "user-2", lift) == untouched
    with account.sessions() as session:
        per_workout = select(func.count()).group_by(Proposal.workout_id)
        named = per_workout.where(Proposal.account_id == other.account_id, Proposal.workout_id > 0)
        assert session.scalars(named).all() == [1, 1]


@pytest.mark.parametrize("ending", ["expired", "rejected"])
def test_a_simulated_workout_is_not_judged_again_but_stale_so_that_another_can_be_simulated(
    account: HevyAccount, ending: str
) -> None:
    deliver(account, hevy_workout("w1", day(1), AS_PLANNED))
    waits = deliver(account, hevy_workout("w2", day(2), AS_PLANNED))
    [proposal] = proposals_of(account, record(account, "w1"))
    with account.sessions.begin() as session:
        session.execute(delete(WebhookRecording))
        session.execute(update(Workout).values(source="demo", hevy_id=None))
    now = end(account, proposal, ending, day(3))
    drain_for(account, now)
    with account.sessions() as session:
        ended = session.scalars(select(Workout).order_by(Workout.id)).all()
        first = ("held", "stale") if ending == "expired" else ("rejected", None)
        assert [held(one) for one in ended] == [first, ("held", "stale")]
        assert ended[1].id == waits.id and ended[1].verdicts == []
    # Nothing holds the track.
    again = deliver(account, hevy_workout("w3", now, AS_PLANNED), now)
    assert held(again) == ("proposed", None)


def test_an_account_removed_while_its_proposals_are_ended_stops_nothing(
    account: HevyAccount, monkeypatch: pytest.MonkeyPatch
) -> None:
    deliver(account, hevy_workout("w", day(1), AS_PLANNED))

    def remove_first(session: Session, account_id: int) -> None:
        remove_account(session, "user-1")
        lock_account(session, account_id)

    monkeypatch.setattr(proposing, "lock_account", remove_first)
    mark_all_stale(account.sessions, day(100))


def count_by_hand(
    account: HevyAccount, workout: Workout, origin: ProposalOrigin, track: TrackSlug = BENCH
) -> Proposal:
    """What `propose_count_anyway` stores, which does not exist yet."""
    before = program_state(account)
    assert workout.started_at is not None
    result = count_anyway(FIVE_THREE_ONE, before, KG, track, Outcome.COMPLETE, workout.started_at)
    with account.sessions.begin() as session:
        proposal = Proposal(
            account_id=account.account_id,
            kind="count_anyway",
            origin=origin,
            status="pending",
            created_at=day(2),
            expires_at=day(2) + PROPOSAL_LIFETIME,
            workout_id=workout.id,
            program_version=1,
            asked={"track": track, "outcome": "complete"},
            state_before=to_json(before),
            preferences_before=to_json(KG),
            routines_before={},
            result=to_json(result),
            preferences_after=to_json(KG),
            demo_after=False,
        )
        session.add(proposal)
        session.flush()
        names = {"proposal_id": proposal.id, "account_id": account.account_id}
        session.add(ProposalTrack(track=track, status="pending", **names))
        if origin == "user":
            session.get_one(Workout, workout.id).status = "proposed"
        session.flush()
        session.expunge(proposal)
    return proposal


@pytest.mark.parametrize("origin", ["user", "assistant"])
@pytest.mark.parametrize("ended", ["stale", "rejected", "applied"])
def test_a_workout_counted_by_hand_follows_its_proposal(
    account: HevyAccount, origin: ProposalOrigin, ended: str
) -> None:
    partial = deliver(account, hevy_workout("w", day(1), "62.5x5, 70x5"))
    proposal = count_by_hand(account, partial, origin)
    if ended == "stale":
        look(account, day(2) + PROPOSAL_LIFETIME)
    elif ended == "rejected":
        turn_down(account, proposal, day(3))
    else:
        assert accept(account, proposal, day(3))
    after = record(account, "w")
    if ended == "applied":
        assert held(after) == ("counted", None)
    elif ended == "rejected" and origin == "user":
        assert held(after) == ("rejected", None)
    else:
        assert held(after) == ("held", "partial")
        assert after.verdicts == partial.verdicts


def test_an_assistants_proposal_to_count_a_workout_waits_beside_the_users(
    account: HevyAccount,
) -> None:
    """For another lift, which only a workout from no routine of Ninety can be counted for. It ends
    with the user's, because a workout moves one lift."""
    workout = deliver(account, hevy_workout("w", day(1), AS_PLANNED, routine=None))
    count_by_hand(account, workout, "assistant", SQUAT)
    users = count_by_hand(account, workout, "user", BENCH)
    assert [one.status for one in proposals_of(account, workout)] == ["pending", "pending"]
    assert accept(account, users, day(3))
    drain_for(account, day(3))
    assert held(record(account, "w")) == ("counted", None)
    assert [one.status for one in proposals_of(account, workout)] == ["stale", "applied"]


def test_an_assistants_proposal_that_expires_leaves_a_workout_that_moved_on_alone(
    account: HevyAccount,
) -> None:
    workout = deliver(account, hevy_workout("w", day(1), "62.5x5, 70x5"))
    count_by_hand(account, workout, "assistant")
    with account.sessions.begin() as session:
        # Asked for again, and Hevy did not have it any more.
        session.execute(update(Workout).values(status="failed", held=None))
    look(account, day(2) + PROPOSAL_LIFETIME)
    assert held(record(account, "w")) == ("failed", None)


def test_rejecting_a_proposal_that_is_stale_leaves_its_workout_in_the_queue(
    account: HevyAccount,
) -> None:
    workout = deliver(account, hevy_workout("w", day(1), AS_PLANNED))
    [proposal] = proposals_of(account, workout)
    look(account, day(40))
    turn_down(account, proposal, day(40))
    assert record(account, "w").status == "queued"


def test_a_change_that_no_workout_is_behind_touches_no_workout(account: HevyAccount) -> None:
    deliver(account, hevy_workout("w", day(1), "62.5x5"))
    accept(account, proposed(account, NewPreferences(replace(KG, warmup=False))), day(2))
    turn_down(account, proposed(account, Skip(SQUAT), now=day(2)), day(2))
    assert held(record(account, "w")) == ("held", "partial")


# The table


def test_the_workouts_of_two_accounts_are_apart(account: HevyAccount) -> None:
    """Even when Hevy gave them the same ID, and each is judged by its own program."""
    other = connect(account.sessions, account.reads, "user-2")
    deliver(account, hevy_workout("w", day(1), AS_PLANNED))
    announce(account.sessions, "w", "user-2")
    drain_for(other, day(2))
    mine, theirs = record(account, "w"), record(other, "w")
    assert mine.id != theirs.id
    assert (held(mine), held(theirs)) == (("proposed", None), ("held", "no_program"))
    named = Proposal.workout_id == mine.id
    with account.sessions() as session, pytest.raises(IntegrityError) as refusal:
        session.execute(update(Proposal).where(named).values(workout_id=theirs.id))
    assert "workout_of_the_account" in str(refusal.value)


def test_no_logged_set_is_stored_but_the_one_the_program_quotes(account: HevyAccount) -> None:
    deliver(account, hevy_workout("w1", day(1), "63.17x5, 71.23x5, 81.39x8, 47.91x11"))
    squat = hevy_workout("w2", day(1), "33.33x9, 44.44x9", "squat", "user-1-squat")
    deliver(account, squat)
    found: dict[str, set[str]] = {}
    with account.sessions() as session:
        for name in Base.metadata.tables:
            rows = " ".join(session.scalars(text(f'SELECT "{name}"::text FROM "{name}"')))
            for weight in ("63.17", "71.23", "81.39", "47.91", "33.33", "44.44"):
                if weight in rows:
                    found.setdefault(weight, set()).add(name)
    assert found == {"81.39": {"proposals"}}


def test_the_table_has_no_column_for_a_set(sessions: sessionmaker[Session]) -> None:
    columns = {
        one["name"]: str(one["type"])
        for one in inspect(sessions.kw["bind"]).get_columns("workouts")
    }
    assert columns == {
        **dict.fromkeys(("id", "account_id"), "BIGINT"),
        **dict.fromkeys(("source", "hevy_id", "status", "held", "session"), "VARCHAR"),
        **dict.fromkeys(("started_at", "recorded_at", "queued_at", "not_before"), "TIMESTAMP"),
        "verdicts": "JSONB",
        "attempts": "INTEGER",
    }


@pytest.mark.parametrize(
    ("constraint", "change"),
    [
        *(
            ("only_verdicts", f"verdicts = '{verdicts}'")
            for verdicts in (
                '{"track": "squat"}',
                '[["80x5"]]',
                '["80x5"]',
                '[{"track": "squat", "sets": "80x5"}]',
                '[{"track": "squat", "held": {"reps": 5}}]',
                '[{"track": ["80x5"]}]',
                '[{"track": 62.5}]',
                '[{"track": null}]',
                '[{"track": "80x5"}]',
                '[{"outcome": 5}]',
                '[{"outcome": "80x5"}]',
                '[{"held": 70}]',
                '[{"held": "80x5"}]',
                '[{"held": true}]',
                '[{"explanation": 5}]',
                '[{"track": "squat"}, {"track": 80}]',
            )
        ),
        ("known_source", "source = 'strava', hevy_id = NULL"),
        ("hevy_id_when_from_hevy", "hevy_id = NULL"),
        ("hevy_id_when_from_hevy", "source = 'demo'"),
        ("workout_id_fits_a_path", "hevy_id = 'a/b'"),
        ("known_workout_status", "status = 'lost', held = NULL"),
        ("known_held", "held = 'lazy'"),
        ("known_session", "session = '80x5'"),
        ("reason_when_held", "held = NULL"),
        ("reason_when_held", "status = 'counted'"),
        ("start_once_read", "started_at = NULL"),
        ("time_when_queued", "queued_at = now()"),
        ("waits_when_queued", "attempts = 1"),
        ("waits_when_queued", "not_before = now()"),
        ("one_record_per_workout", "hevy_id = 'same'"),
    ],
)
def test_the_table_refuses_what_no_code_path_should_write(
    account: HevyAccount, constraint: str, change: str
) -> None:
    for name in ("w1", "w2"):
        deliver(account, hevy_workout(name, day(1), "62.5x5"))
    with account.sessions() as session, pytest.raises(IntegrityError) as refusal:
        session.execute(text(f"UPDATE workouts SET {change}"))
    assert f"constraint {constraint};" in str(refusal.value)


def test_a_workout_has_one_pending_proposal_and_any_number_of_ended_ones(
    account: HevyAccount,
) -> None:
    workout = deliver(account, hevy_workout("w", day(1), AS_PLANNED))
    proposed(account, Skip(SQUAT))
    judged = {"kind": "workout", "origin": "workout", "workout_id": workout.id}
    change = update(Proposal).where(Proposal.kind == "skip").values(**judged)
    with account.sessions() as session:
        with pytest.raises(IntegrityError) as refusal:
            session.execute(change)
        session.rollback()
        session.execute(change.values(status="stale"))
    assert "one_pending_proposal_per_workout" in str(refusal.value)


def test_removing_an_account_removes_its_workouts_and_nobody_elses(account: HevyAccount) -> None:
    other = connect(account.sessions, account.reads, "user-2")
    deliver(account, hevy_workout("w", day(1), AS_PLANNED))
    announce(account.sessions, "w", "user-2")
    drain_for(other, day(2))
    with account.sessions.begin() as session:
        remove_account(session, "user-1")
    with account.sessions() as session:
        assert session.scalars(select(Workout.account_id)).all() == [other.account_id]


def test_the_table_can_be_taken_away_from_under_its_rows_and_come_back(
    database: Engine, development_url: URL, monkeypatch: pytest.MonkeyPatch
) -> None:
    with empty_database(development_url, f"{database.url.database}_workouts") as url:
        monkeypatch.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
        command.upgrade(Config(ALEMBIC_INI), "head")
        engine = create_engine(url)
        account = connect(sessionmaker(engine))
        start_program(account)
        deliver(account, hevy_workout("w", day(1), AS_PLANNED))
        proposed(account, Skip(SQUAT))
        command.downgrade(Config(ALEMBIC_INI), "0005")
        command.upgrade(Config(ALEMBIC_INI), "head")
        with account.sessions() as session:
            assert session.scalars(select(Proposal.kind).order_by(Proposal.id)).all() == [
                "program",
                "skip",
            ]
        engine.dispose()


def test_plans_are_judged_as_the_program_has_them(account: HevyAccount) -> None:
    """The figures the tests above use are those of the plan."""
    [bench] = [
        one for one in plan(FIVE_THREE_ONE, program_state(account), KG) if str(one.session) == BENCH
    ]
    assert main_sets(bench) == [("62.5", 5), ("70", 5), ("80", 5)]
