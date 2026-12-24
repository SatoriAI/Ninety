import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from ninety_engine.core import direct_training_max, initial_state, plan
from ninety_engine.five_three_one import FIVE_THREE_ONE
from ninety_engine.plans import RoutinePlan
from ninety_engine.prefs import default_prefs
from ninety_engine.weights import Unit, Weight
from pydantic import SecretStr
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from server.domain.accounts.removing import remove_account
from server.domain.hevy_routines.connected import HevyAccount
from server.domain.hevy_routines.copying import copy_once
from server.domain.hevy_routines.creating import CODE_ALPHABET, new_code, title_with_code
from server.domain.hevy_routines.gate import WriteGate, WriteRefused
from server.domain.hevy_routines.models import HevyCopy, HevyExercise, HevyFolder, HevyRoutine
from server.domain.hevy_routines.writing import RoutineResult, write_routine
from server.hevy.api import ExerciseTemplate, Routine, RoutineFolder
from server.hevy.api_stub import HevyApiStub
from server.hevy.contents import RoutineContent
from server.hevy.errors import HevyError, HevyUnavailable
from server.hevy.lifts import TITLES
from server.hevy.writing_stub import HevyWritesStub
from server.tests.test_hevy_access import REFUSED, SEALER, ScriptedHevy, attach

NOW = datetime.now(UTC)
MINUTE = timedelta(minutes=1)
LATER = NOW + 11 * MINUTE
LONG_AGO = NOW - timedelta(days=100)
USERS_FOLDER = RoutineFolder(id=7, index=0, title="Mine", created_at=LONG_AGO, updated_at=LONG_AGO)
USERS_ROUTINE = Routine(
    id="users-routine",
    title="Bench press",
    folder_id=7,
    created_at=LONG_AGO,
    updated_at=LONG_AGO,
    exercises=(),
)
PENDING = RoutineResult("pending")
WRITTEN, CREATED = RoutineResult("written", created=False), RoutineResult("written", created=True)


class Died(BaseException):
    """The process ended here."""


class ScriptedWrites(HevyWritesStub):
    """The stub, that can fail a call before Hevy did anything or after it did everything."""

    def __init__(self, account: HevyApiStub, most_routines: int = 40) -> None:
        super().__init__(account, most_routines)
        self.calls: list[str] = []
        self.fail_at: dict[int, tuple[str, BaseException]] = {}
        self.meanwhile: Callable[[str], object] = lambda _: None

    def create_folder(self, access: SecretStr, title: str) -> int:
        return self._play(
            "folder", lambda: super(ScriptedWrites, self).create_folder(access, title)
        )

    def create_routine(self, access: SecretStr, content: RoutineContent) -> str:
        return self._play(
            "create", lambda: super(ScriptedWrites, self).create_routine(access, content)
        )

    def update_routine(self, access: SecretStr, routine_id: str, content: RoutineContent) -> None:
        self._play(
            "update",
            lambda: super(ScriptedWrites, self).update_routine(access, routine_id, content),
        )

    def _play[Answer](self, name: str, do: Callable[[], Answer]) -> Answer:
        when, failure = self.fail_at.pop(len(self.calls), ("", None))
        self.calls.append(name)
        self.meanwhile(name)
        if failure is not None and when == "before":
            raise failure
        answer = do()
        if failure is not None:
            raise failure
        return answer


def template(title: str, number: int, custom: bool = False) -> ExerciseTemplate:
    return ExerciseTemplate(
        id=f"template-{number}", title=title, type="weight_reps", is_custom=custom
    )


@pytest.fixture
def hevy() -> HevyApiStub:
    titles = [*TITLES.values(), "Bench Press (Dumbbell)", "Squat (Smith Machine)"]
    return HevyApiStub(
        templates=[
            template("Bench Press (Barbell)", 99, custom=True),
            *(template(title, number) for number, title in enumerate(titles)),
        ],
        folders=[USERS_FOLDER],
        stored_routines=[USERS_ROUTINE],
    )


@pytest.fixture
def writes(hevy: HevyApiStub) -> ScriptedWrites:
    return ScriptedWrites(hevy)


def connect(sessions: sessionmaker[Session], hevy: HevyApiStub, user: str) -> HevyAccount:
    with sessions.begin() as session:
        account_id = attach(session, "old", NOW + timedelta(hours=1), user)
    return HevyAccount(account_id, sessions, ScriptedHevy(), SEALER, hevy)


@pytest.fixture
def account(sessions: sessionmaker[Session], hevy: HevyApiStub) -> HevyAccount:
    return connect(sessions, hevy, "user-1")


@pytest.fixture
def gate(account: HevyAccount, writes: ScriptedWrites) -> WriteGate:
    return WriteGate(account, writes)


def plans(unit: Unit = Unit.KG, amount: int = 95) -> list[RoutinePlan]:
    maxes = {
        track.slug: direct_training_max(Weight(amount, unit)) for track in FIVE_THREE_ONE.tracks
    }
    state = initial_state(FIVE_THREE_ONE, maxes, NOW)
    return list(plan(FIVE_THREE_ONE, state, default_prefs(FIVE_THREE_ONE, unit)))


PRESS, DEADLIFT, BENCH, SQUAT = plans()


def write(gate: WriteGate, routine: RoutinePlan = BENCH, now: datetime = NOW) -> RoutineResult:
    return write_routine(gate, FIVE_THREE_ONE, routine, now)


def ours(hevy: HevyApiStub) -> list[Routine]:
    return [one for one in hevy.stored_routines if one.id != "users-routine"]


def row(gate: WriteGate, session_slug: str = "bench_press") -> HevyRoutine:
    with gate.account.sessions() as session:
        return session.get_one(HevyRoutine, (gate.account.account_id, session_slug))


def test_the_first_write_creates_the_folder_and_the_routine_with_a_clean_title(
    gate: WriteGate, hevy: HevyApiStub, writes: ScriptedWrites
) -> None:
    seen: list[str] = []
    writes.meanwhile = lambda _: seen.extend(one.title for one in ours(hevy))
    assert write(gate) == CREATED
    assert writes.calls == ["folder", "create", "update"]
    # Until its ID was known, the title had a code that is plainly Ninety's.
    assert seen == [f"Bench press (Ninety {row(gate).code})"]
    [routine] = ours(hevy)
    [folder, _] = hevy.folders
    assert (folder.title, routine.title) == ("Ninety", "Bench press")
    assert (routine.folder_id, routine.id) == (folder.id, row(gate).hevy_id)


def test_the_four_routines_have_the_names_of_the_sessions_and_share_the_folder(
    gate: WriteGate, hevy: HevyApiStub, writes: ScriptedWrites
) -> None:
    assert [write(gate, one) for one in plans()] == [CREATED] * 4
    names = [one.title for one in ours(hevy)]
    assert names == [session.name for session in FIVE_THREE_ONE.sessions]
    assert names == ["Overhead press", "Deadlift", "Bench press", "Squat"]
    assert len({one.folder_id for one in ours(hevy)}) == 1
    assert writes.calls.count("folder") == 1


def test_the_next_write_updates_the_same_routine_and_nothing_of_the_users(
    gate: WriteGate, hevy: HevyApiStub, writes: ScriptedWrites
) -> None:
    write(gate)
    [before] = ours(hevy)
    heavier = plans(amount=100)[2]
    assert write(gate, heavier, NOW + MINUTE) == WRITTEN
    [after] = ours(hevy)
    assert after.id == before.id
    assert after.exercises != before.exercises
    assert writes.calls[3:] == ["update"]
    assert USERS_ROUTINE in hevy.stored_routines and USERS_FOLDER in hevy.folders


BENCH_NOTE = """Cycle 1, week 1
TM 95 kg, entered directly
TM 95 kg x 65% = 61.75 -> 62.5 kg
TM 95 kg x 75% = 71.25 -> 70 kg
TM 95 kg x 85% = 80.75 -> 80 kg
Last main set 5+ (AMRAP)"""


def test_a_routine_holds_the_sets_and_the_note_of_the_rules(
    gate: WriteGate, hevy: HevyApiStub
) -> None:
    write(gate)
    [exercise] = ours(hevy)[0].exercises
    assert exercise.exercise_template_id == "template-2"
    assert [one.content for one in exercise.pinned_notes] == [BENCH_NOTE]
    # Sections 10.2 and 2 of docs/RULES-531.md.
    assert [(one.type, str(one.weight_kg), one.reps) for one in exercise.sets] == [
        ("warmup", "37.5", 5),
        ("warmup", "47.5", 5),
        ("warmup", "57.5", 3),
        ("normal", "62.5", 5),
        ("normal", "70", 5),
        ("normal", "80", 5),
    ]


def test_pounds_are_sent_as_the_kilograms_of_the_rules(gate: WriteGate, hevy: HevyApiStub) -> None:
    write(gate, plans(Unit.LB, 285)[3])
    [exercise] = ours(hevy)[0].exercises
    # Section 10.3: 115, 140, 170, 185, 215 and 240 lb.
    sent = ["52.163", "63.503", "77.111", "83.915", "97.522", "108.862"]
    assert [str(one.weight_kg) for one in exercise.sets] == sent


# The calls of a first write: 0 creates the folder, 1 the routine, 2 gives it its own name.
@pytest.mark.parametrize("call", [0, 1, 2])
@pytest.mark.parametrize("when", ["before", "after"])
@pytest.mark.parametrize("failure", [Died(), HevyUnavailable("no answer")], ids=["died", "silent"])
def test_whatever_is_lost_during_a_first_write_there_is_one_folder_and_one_routine_in_the_end(
    gate: WriteGate,
    hevy: HevyApiStub,
    writes: ScriptedWrites,
    call: int,
    when: str,
    failure: BaseException,
) -> None:
    writes.fail_at[call] = (when, failure)
    if isinstance(failure, Died):
        with pytest.raises(Died):
            write(gate)
    else:
        assert write(gate) == PENDING
    assert write(gate, now=LATER) == CREATED
    assert [folder.title for folder in hevy.folders] == ["Ninety", "Mine"]
    [routine] = ours(hevy)
    assert (routine.title, routine.id) == ("Bench press", row(gate).hevy_id)
    # And it stays so.
    assert write(gate, now=LATER) == WRITTEN
    assert len(ours(hevy)) == 1


@pytest.mark.parametrize("call", [0, 1])
def test_nothing_is_created_again_within_10_minutes_of_a_lost_answer(
    gate: WriteGate, writes: ScriptedWrites, call: int
) -> None:
    writes.fail_at[call] = ("before", HevyUnavailable("no answer"))
    assert write(gate) == PENDING
    sent = len(writes.calls)
    assert write(gate, now=NOW + 10 * MINUTE - timedelta(seconds=1)) == PENDING
    assert len(writes.calls) == sent
    assert write(gate, now=NOW + 10 * MINUTE) == CREATED


@pytest.mark.parametrize("call", [0, 1])
def test_what_a_lost_answer_left_is_found_at_once(
    gate: WriteGate, writes: ScriptedWrites, call: int
) -> None:
    writes.fail_at[call] = ("after", HevyUnavailable("no answer"))
    assert write(gate) == PENDING
    assert write(gate, now=NOW + MINUTE) == CREATED
    assert (writes.calls.count("folder"), writes.calls.count("create")) == (1, 1)


def retitle(hevy: HevyApiStub, title: Callable[[str], str], copy: bool) -> None:
    [routine] = ours(hevy)
    changed = routine.model_copy(update={"title": title(routine.title), "id": "changed"})
    if not copy:
        hevy.stored_routines.remove(routine)
    hevy.stored_routines.append(changed)


@pytest.mark.parametrize(
    ("title", "copy"),
    [
        (lambda title: title, True),
        (lambda title: f"{title} (copy)", True),
        (lambda title: f"My {title}", False),
    ],
    ids=["copied", "copied under another name", "renamed"],
)
def test_an_ambiguous_code_ends_the_routine_as_failed_and_picks_nothing(
    gate: WriteGate,
    hevy: HevyApiStub,
    writes: ScriptedWrites,
    title: Callable[[str], str],
    copy: bool,
) -> None:
    writes.fail_at[1] = ("after", HevyUnavailable("no answer"))
    write(gate)
    retitle(hevy, title, copy)
    before = list(hevy.stored_routines)
    for now in (NOW + MINUTE, LATER):
        assert write(gate, now=now) == RoutineResult("failed", "hevy_refused")
    assert hevy.stored_routines == before
    assert writes.calls == ["folder", "create"]


def test_a_routine_that_only_looks_like_ours_is_never_taken_over(
    gate: WriteGate, hevy: HevyApiStub, writes: ScriptedWrites
) -> None:
    writes.fail_at[1] = ("before", HevyUnavailable("no answer"))
    write(gate)
    [folder, _] = hevy.folders
    lookalikes = [
        USERS_ROUTINE.model_copy(update={"id": f"look-{n}", "title": title, "folder_id": folder.id})
        for n, title in enumerate(["Bench press", "Bench press (Ninety)", "Bench press (Ninety x)"])
    ]
    hevy.stored_routines.extend(lookalikes)
    assert write(gate, now=LATER) == CREATED
    assert all(one in hevy.stored_routines for one in lookalikes)


def namesake(folder_id: int, created_at: datetime) -> RoutineFolder:
    return RoutineFolder(
        id=folder_id, index=0, title="Ninety", created_at=created_at, updated_at=created_at
    )


@pytest.mark.parametrize(
    "created",
    [[NOW - MINUTE], [NOW + MINUTE, NOW + MINUTE]],
    ids=["before the attempt", "two of them"],
)
def test_an_ambiguous_folder_is_not_taken_over(
    gate: WriteGate, hevy: HevyApiStub, writes: ScriptedWrites, created: list[datetime]
) -> None:
    writes.fail_at[0] = ("before", HevyUnavailable("no answer"))
    write(gate)
    hevy.folders.extend(namesake(50 + n, at) for n, at in enumerate(created))
    assert write(gate, now=LATER) == RoutineResult("failed", "hevy_refused")
    assert writes.calls == ["folder"]
    assert ours(hevy) == []


def test_a_folder_the_user_already_had_under_our_name_is_not_ours(
    gate: WriteGate, hevy: HevyApiStub, writes: ScriptedWrites
) -> None:
    hevy.folders.append(namesake(50, LONG_AGO))
    writes.fail_at[0] = ("after", HevyUnavailable("no answer"))
    write(gate)
    assert write(gate, now=LATER) == CREATED
    assert ours(hevy)[0].folder_id == 9000


def test_a_routine_and_a_folder_that_are_gone_are_created_again(
    gate: WriteGate, hevy: HevyApiStub
) -> None:
    write(gate)
    first = row(gate)
    hevy.stored_routines.remove(ours(hevy)[0])
    assert write(gate, now=LATER) == CREATED
    second = row(gate)
    assert second.hevy_id not in (None, first.hevy_id)
    assert second.code != first.code
    hevy.folders.pop(0)
    assert write(gate, now=LATER) == WRITTEN
    [routine] = ours(hevy)
    assert (routine.id, routine.folder_id) == (second.hevy_id, 9001)


def test_a_full_account_is_told_and_works_at_once_after_the_user_made_room(
    account: HevyAccount, hevy: HevyApiStub
) -> None:
    writes = ScriptedWrites(hevy, most_routines=1)
    gate = WriteGate(account, writes)
    assert write(gate) == RoutineResult("failed", "hevy_routine_limit")
    writes.most_routines = 2
    assert write(gate, now=NOW + MINUTE) == CREATED
    assert len(ours(hevy)) == 1


def test_a_refused_write_is_failed_and_logged_without_values(
    gate: WriteGate, writes: ScriptedWrites, caplog: pytest.LogCaptureFixture
) -> None:
    write(gate)
    caplog.set_level(logging.DEBUG)
    writes.fail_at[3] = ("before", HevyError("Hevy refused a write with 400"))
    assert write(gate, now=LATER) == RoutineResult("failed", "hevy_refused")
    assert "bench_press failed: Hevy refused a write with 400" in caplog.text
    assert "marker" not in caplog.text


def test_an_account_without_access_to_hevy_is_told_apart(
    sessions: sessionmaker[Session], hevy: HevyApiStub, writes: ScriptedWrites
) -> None:
    with sessions.begin() as session:
        account_id = attach(session, "old", NOW)
    account = HevyAccount(account_id, sessions, ScriptedHevy(REFUSED), SEALER, hevy)
    assert write(WriteGate(account, writes)) == RoutineResult("failed", "hevy_not_connected")
    assert writes.calls == []


@pytest.mark.parametrize("matches", [0, 2])
def test_a_lift_without_exactly_one_exercise_is_not_written_and_named_in_the_log(
    gate: WriteGate,
    hevy: HevyApiStub,
    writes: ScriptedWrites,
    caplog: pytest.LogCaptureFixture,
    matches: int,
) -> None:
    hevy.templates = [one for one in hevy.templates if one.title != "Squat (Barbell)"]
    hevy.templates += [template("Squat (Barbell)", 50 + n) for n in range(matches)]
    hevy.templates.append(template("squat (barbell)", 60))
    assert write(gate, SQUAT) == RoutineResult("failed", "hevy_refused")
    assert "exactly one exercise for the lift squat" in caplog.text
    assert writes.calls == []
    # The other lifts are not held up by it.
    assert write(gate, BENCH) == CREATED


def test_the_exercises_are_looked_up_once(gate: WriteGate, hevy: HevyApiStub) -> None:
    write(gate)
    hevy.templates = []
    assert write(gate, SQUAT) == CREATED


def test_every_lift_of_the_program_has_a_title() -> None:
    assert set(TITLES) == {track.lift for track in FIVE_THREE_ONE.tracks}


def test_the_copy_holds_everything_as_it_was_and_is_taken_once(
    gate: WriteGate, hevy: HevyApiStub
) -> None:
    write(gate)
    write(gate, SQUAT, LATER)
    copy_once(gate.account, LATER)
    with gate.account.sessions() as session:
        copy = session.scalars(select(HevyCopy)).one()
    assert copy.taken_at == NOW
    assert [Routine.model_validate(one | {"exercises": ()}) for one in copy.routines] == [
        USERS_ROUTINE
    ]
    assert copy.routines == [USERS_ROUTINE.model_dump(mode="json")]
    assert copy.folders == [USERS_FOLDER.model_dump(mode="json")]


def test_the_users_routines_are_not_read_again_once_there_is_a_copy(
    gate: WriteGate, hevy: HevyApiStub, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(gate)
    monkeypatch.setattr(hevy, "routines", lambda _: pytest.fail("Hevy must not be asked"))
    assert write(gate, now=LATER) == WRITTEN


def test_a_copy_that_somebody_else_took_meanwhile_stays(
    gate: WriteGate, hevy: HevyApiStub, monkeypatch: pytest.MonkeyPatch
) -> None:
    read = hevy.routines

    def read_after_the_other(access: SecretStr) -> list[Routine]:
        monkeypatch.setattr(hevy, "routines", read)
        write(gate)
        return read(access)

    monkeypatch.setattr(hevy, "routines", read_after_the_other)
    copy_once(gate.account, LATER)
    with gate.account.sessions() as session:
        copy = session.scalars(select(HevyCopy)).one()
    assert (copy.taken_at, len(copy.routines)) == (NOW, 1)


def test_nothing_is_written_when_the_copy_cannot_be_taken(
    gate: WriteGate, hevy: HevyApiStub, writes: ScriptedWrites, monkeypatch: pytest.MonkeyPatch
) -> None:
    def silent(_: SecretStr) -> list[Routine]:
        raise HevyUnavailable("no answer")

    monkeypatch.setattr(hevy, "routines", silent)
    assert write(gate) == PENDING
    assert writes.calls == []


def content(gate: WriteGate, folder_id: int = 9000, title: str = "Bench press") -> RoutineContent:
    return RoutineContent(title, folder_id, ())


def refused(gate: WriteGate, writes: ScriptedWrites, *calls: Callable[[], object]) -> None:
    sent = len(writes.calls)
    for call in calls:
        with pytest.raises(WriteRefused):
            call()
    assert len(writes.calls) == sent


def test_the_gate_refuses_every_write_before_there_is_a_copy(
    gate: WriteGate, writes: ScriptedWrites
) -> None:
    write(gate)
    routine_id = str(row(gate).hevy_id)
    with gate.account.sessions.begin() as session:
        session.execute(text("DELETE FROM hevy_copies"))
        session.execute(update(HevyRoutine).values(hevy_id=None, named_at=None, attempted_at=NOW))
        session.execute(update(HevyFolder).values(hevy_id=None, attempted_at=NOW))
    code = row(gate).code
    refused(
        gate,
        writes,
        lambda: gate.new_folder("Ninety", NOW),
        lambda: gate.new_routine("bench_press", content(gate, title=f"x {code}"), NOW),
        lambda: gate.rewrite_routine(routine_id, content(gate), NOW),
    )


def test_the_gate_refuses_to_update_a_routine_that_ninety_did_not_create(
    gate: WriteGate, sessions: sessionmaker[Session], hevy: HevyApiStub, writes: ScriptedWrites
) -> None:
    write(gate)
    other = WriteGate(connect(sessions, hevy, "user-2"), writes)
    write(other)
    theirs = str(row(other).hevy_id)
    with sessions() as session:
        their_folder = session.get_one(HevyFolder, other.account.account_id).hevy_id
    assert their_folder is not None
    mine = str(row(gate).hevy_id)
    refused(
        gate,
        writes,
        lambda: gate.rewrite_routine("users-routine", content(gate), NOW),
        lambda: gate.rewrite_routine("made-up", content(gate), NOW),
        # Ninety's, but for another account.
        lambda: gate.rewrite_routine(theirs, content(gate), NOW),
        lambda: gate.rewrite_routine(mine, content(gate, their_folder), NOW),
        lambda: gate.rewrite_routine(mine, content(gate, 7), NOW),
    )
    gate.rewrite_routine(mine, content(gate), NOW)


def test_the_gate_refuses_what_the_user_had_before_even_if_a_row_names_it(
    gate: WriteGate, writes: ScriptedWrites
) -> None:
    write(gate)
    mine = str(row(gate).hevy_id)
    with gate.account.sessions.begin() as session:
        session.execute(update(HevyRoutine).values(hevy_id="users-routine"))
    refused(gate, writes, lambda: gate.rewrite_routine("users-routine", content(gate), NOW))
    with gate.account.sessions.begin() as session:
        session.execute(update(HevyRoutine).values(hevy_id=mine))
        session.execute(update(HevyFolder).values(hevy_id=7))
    refused(gate, writes, lambda: gate.rewrite_routine(mine, content(gate, 7), NOW))


def test_the_gate_refuses_to_create_what_is_not_recorded_as_an_attempt(
    gate: WriteGate, writes: ScriptedWrites
) -> None:
    copy_once(gate.account, NOW)
    refused(gate, writes, lambda: gate.new_folder("Ninety", NOW))
    write(gate)
    code = row(gate).code
    refused(
        gate,
        writes,
        lambda: gate.new_folder("Ninety", NOW),
        lambda: gate.new_routine("squat", content(gate), NOW),
        lambda: gate.new_routine("bench_press", content(gate, title=f"x {code}"), NOW),
    )
    with gate.account.sessions.begin() as session:
        session.execute(update(HevyRoutine).values(hevy_id=None, named_at=None, attempted_at=NOW))
    # Without the code nobody could find it again.
    refused(
        gate,
        writes,
        lambda: gate.new_routine("bench_press", content(gate), NOW),
        lambda: gate.new_routine("bench_press", content(gate, 7, f"x {code}"), NOW),
    )


def test_an_id_the_user_had_before_is_never_recorded_as_ours(
    gate: WriteGate, hevy: HevyApiStub, writes: ScriptedWrites, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(writes, "create_routine", lambda *_: "users-routine")
    assert write(gate) == RoutineResult("failed", "hevy_refused")
    assert row(gate).hevy_id is None
    assert USERS_ROUTINE in hevy.stored_routines


def test_of_two_first_writes_at_once_one_creates(
    gate: WriteGate, hevy: HevyApiStub, writes: ScriptedWrites
) -> None:
    copy_once(gate.account, NOW)
    start = Barrier(2)

    def go() -> RoutineResult:
        start.wait(10)
        return write(gate)

    with ThreadPoolExecutor(2) as threads:
        results = [one.result(20) for one in [threads.submit(go) for _ in range(2)]]
    assert CREATED in results
    assert write(gate, now=LATER) == WRITTEN
    assert (writes.calls.count("folder"), writes.calls.count("create")) == (1, 1)
    assert len(ours(hevy)) == 1


def test_an_account_removed_during_a_write_leaves_nothing_stored(
    gate: WriteGate, sessions: sessionmaker[Session], writes: ScriptedWrites
) -> None:
    def remove(call: str) -> None:
        if call == "create":
            with sessions.begin() as session:
                remove_account(session, "user-1")

    writes.meanwhile = remove
    assert write(gate) == RoutineResult("failed", "hevy_not_connected")
    with sessions() as session:
        for model in (HevyFolder, HevyRoutine, HevyCopy, HevyExercise):
            assert session.scalar(select(func.count()).select_from(model)) == 0


def test_no_connection_is_held_while_hevy_answers(
    gate: WriteGate, sessions: sessionmaker[Session], writes: ScriptedWrites
) -> None:
    held: list[int] = []
    writes.meanwhile = lambda _: held.append(sessions.kw["bind"].pool.checkedout())
    write(gate)
    assert held == [0, 0, 0]


def test_a_code_is_short_plain_and_never_part_of_a_clean_title() -> None:
    codes = {new_code() for _ in range(1000)}
    assert len(codes) == 1000
    assert all(len(code) == 8 and set(code) <= set(CODE_ALPHABET) for code in codes)
    assert title_with_code("Squat", "2345abcd") == "Squat (Ninety 2345abcd)"
    names = [session.name for session in FIVE_THREE_ONE.sessions]
    assert not any(code in name for code in codes for name in names)


@pytest.mark.parametrize(
    ("constraint", "statement"),
    [
        ("attempt_until_known", "UPDATE hevy_folders SET attempted_at = now()"),
        ("attempt_until_known", "UPDATE hevy_routines SET attempted_at = now()"),
        ("named_when_known", "UPDATE hevy_routines SET hevy_id = NULL"),
        (
            "one_session_per_routine",
            "INSERT INTO hevy_routines (account_id, session, hevy_id, code)"
            " SELECT account_id, 'squat', hevy_id, 'x' FROM hevy_routines",
        ),
        ("hevy_copies_pkey", "INSERT INTO hevy_copies SELECT * FROM hevy_copies"),
    ],
)
def test_the_database_refuses_what_no_code_path_should_write(
    gate: WriteGate, constraint: str, statement: str
) -> None:
    write(gate)
    with gate.account.sessions() as session, pytest.raises(IntegrityError, match=constraint):
        session.execute(text(statement))
